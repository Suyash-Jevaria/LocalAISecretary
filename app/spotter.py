"""Autopilot, stage 2: the spotter. Looks at the new screen text the watcher saved and finds:
- scheduling questions ("free Thursday?")  -> 3 good times from the calendar + a reply to copy (popup + Telegram)
- events and deadlines ("Quiz Fri 3pm")    -> an Approve card to add it to the calendar
- tasks and promises ("I'll send it tonight", "can you send me...") -> an Approve card to add a to-do

Step 1 is cheap rules (no AI). Only text that matches goes to Qwen4 (step 2), in the background: chat always goes first,
and it waits while the Image maker is on. Nothing is added to the calendar or to-dos without the user's Approve."""
import hashlib
import json
import os
import queue
import re
import subprocess
import threading
import time
from datetime import datetime, timedelta

from . import config, db, tz

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
RULES = {
    "schedule": re.compile(
        r"\b(are|r) (you|u) (free|around|available|busy)\b|\bwhen (are|r) (you|u) (free|around|available)\b"
        r"|\bwhat time (works|is good|is best)\b|\bwhen works\b|\bwhen'?s good\b|\blet'?s (meet|hang|call|grab|get|talk|catch up)\b"
        r"|\b(can|could|should) we (meet|talk|call|hop on|catch up|grab)\b|\bwanna (meet|hang|call|grab)\b"
        r"|\bfree (this|next|tomorrow|tonight|on|at|mon|tue|wed|thu|fri|sat|sun)|\b(re)?schedule\b|\bavailability\b"
        r"|\bdoes .{1,20} work for (you|u)\b|\bwhat day works\b"
        r"|\bworks? (best )?for (me|you|u)\b|\bworks on my end\b|\b(i'?m|i am) (free|available|around)\b"
        r"|\bwould .{1,40} work\b|\bcould we (do|have|set up|chat|connect|talk|meet)\b|\bany ?time (next|this|between|after|before)\b"
        r"|\b(love|like|happy|keen) to (connect|chat|grab|meet|catch up|hop on)\b|\bsometime (next|this)\b", re.I),
    "when": re.compile(
        r"\b(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)(day)?\b|\btomorrow\b|\btonight\b|\bnext week\b|\bthis (week|weekend)\b"
        r"|\b\d{1,2}(:\d{2})?\s?(am|pm)\b|\b\d{1,2}/\d{1,2}\b"
        r"|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.? \d{1,2}\b", re.I),
    "thing": re.compile(
        r"\b(due|deadline|exam|quiz|midterm|final|test|submit|submission|interview|appointment|meeting|reservation|flight"
        r"|rsvp|class|lecture|shift|party|event|webinar|coffee|chat|call|intro|catch up|video)\b|\b\d+[- ]?min\b|zoom\.us/|meet\.google\.com/|teams\.microsoft\.com/", re.I),
    "promise": re.compile(
        r"\bi'?ll (send|do|get|bring|call|text|email|finish|check|look|pay|book|submit)\b|\bi will\b"
        r"|\b(can|could) (you|u) (send|bring|get|do|check|look|review|call|text|email|book)\b"
        r"|\bplease (send|submit|review|reply|bring|sign|pay|confirm)\b|\bremind me\b|\bdon'?t forget\b", re.I),
    "person": re.compile(                       # meeting someone new (People: Autopilot only ASKS before saving)
        r"\b(nice|great|good|lovely) (to meet|meeting|chatting with|talking with) (you|u)\b|\bmy (number|email|linkedin|insta\w*) is\b"
        r"|\bhere'?s my (number|email|linkedin|card|contact)\b|\b(let me|i'?d like to|want to) introduce\b|\bmeet my (friend|colleague|coworker)\b",
        re.I),
}
_q = queue.PriorityQueue()       # (0 = Ctrl+Alt+W, 1 = normal, order, item)
_order = [0]
_recent = {}                     # hash of a text snippet -> time it was checked (so the same chat isn't re-checked)
STATE = {"status": "idle", "checked": 0, "found": 0, "last": "", "fast_until": 0.0}


def _lines_matching(lines):
    """Indexes of lines that hit a rule, and which rules hit."""
    hits, kinds = [], set()
    for i, ln in enumerate(lines):
        k = {name for name, rx in RULES.items() if rx.search(ln)}
        if "schedule" in k or "promise" in k or "person" in k or ("when" in k and "thing" in k):
            hits.append(i)
            kinds |= k
        elif "when" in k or "thing" in k:
            kinds |= k
    # a date on one line and "quiz" on the next counts too
    if not hits and {"when", "thing"} <= kinds:
        hits = [i for i, ln in enumerate(lines) if RULES["when"].search(ln) or RULES["thing"].search(ln)]
    return hits, kinds


def feed(text, app, title, context, force=False):
    """Called by the watcher after each screen read with the new lines (text) and all lines on screen (context).
    force (Ctrl+Alt+W): Qwen4 reads the whole window first in line, even without a rule hit."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    hits, kinds = _lines_matching(lines)
    if force:
        _order[0] += 1
        pkey = f"p{_order[0]}"
        _checking(pkey, "Reading this window…", (title or app)[:120], "schedule")
        _q.put((0, _order[0], {"snippet": "\n".join(lines)[-4000:], "app": app, "title": title, "kinds": sorted(kinds),
                               "ts": config.now().strftime("%Y-%m-%d %H:%M"), "force": True, "pkey": pkey}))
        return True
    if not hits:
        return False
    ctx = [ln for ln in context.splitlines() if ln.strip()]
    keep = set()
    for h in hits:                      # the hit lines, and the lines around them on the full screen
        try:
            j = ctx.index(lines[h])
        except ValueError:
            j = None
        rng = range(max(0, j - 12), min(len(ctx), j + 6)) if j is not None else []
        keep.update(ctx[k] for k in rng)
        keep.add(lines[h])
    snippet = "\n".join(ln for ln in ctx if ln in keep)[:3000] or "\n".join(lines[h] for h in hits)[:3000]
    key = hashlib.sha1(snippet.lower().encode("utf-8")).hexdigest()
    now = time.time()
    for k, t in list(_recent.items()):
        if now - t > 6 * 3600:
            _recent.pop(k, None)
    if key in _recent:
        return False
    _recent[key] = now
    if "schedule" in kinds:
        STATE["fast_until"] = now + 600          # someone is talking about plans: read the screen every 30 s for 10 min
    _order[0] += 1
    pkey = f"p{_order[0]}"
    hit = lines[hits[0]] if hits else ""
    # No instant "checking…" popup any more: most rule hits turn out to be nothing, and a popup that appears and
    # vanishes is a false ping. The card pops up once Qwen4 has confirmed it (Ctrl+Alt+W still shows one at once).
    _q.put((1, _order[0], {"snippet": snippet, "app": app, "title": title, "kinds": sorted(kinds),
                           "ts": config.now().strftime("%Y-%m-%d %H:%M"), "pkey": pkey}))
    return True


def _checking(pkey, title, line, kind):
    """The instant popup (within ~2 s of the text appearing); it fills in when Qwen4 is done."""
    from . import notify
    label = {"schedule": "FIND A TIME", "promise": "TO-DO", "date": "DATE"}.get(kind, "AUTOPILOT")
    notify.popup(pkey, title, [f"“{line[:150]}”"] if line else [], [], color={"schedule": "pink", "promise": "green"}.get(kind, "blue"),
                 label=label, busy=True)


def fast_mode():
    return time.time() < STATE["fast_until"]


# ---------------------------------------------------------------- step 2: Qwen4 reads the snippet
def _dates():
    today = config.now().date()
    return "; ".join((today + timedelta(days=i)).strftime("%a %b %d = %Y-%m-%d").replace(" 0", " ")
                     + (" (TODAY)" if i == 0 else " (TOMORROW)" if i == 1 else "") for i in range(14))


READ_RULES = """You help the user stay on top of plans. You get text read from the user's screen (OCR, may be messy).
Find ONLY things that matter to the user personally:
- "schedule_request": someone ELSE asks the user to find a time to meet/call/chat/have coffee, and the user must pick
  a time (not when a time is already agreed; not the user's own message offering times; "with" = that person, never
  the user)
- "event": a specific meeting, class, appointment, plan or party with a date (and time if given), including a time that
  was just agreed in a chat
- "deadline": something due / an exam or quiz / a submission with a date
- "task": something the user promised to do ("I'll send it tonight") or was asked to do ("can you send me the notes?")
- "person": the user just met someone new or got their contact details ("nice meeting you", an intro, a shared number);
  title = the person's name, quote = what was said about them
Only count things addressed to or written by the user: their messages, emails, invites, their classes and assignments.
Ignore ads, news, articles, documentation, READMEs, example or demo text, screenshots shown inside web pages, event
listings, web pages about other people, menus, code, the user's own calendar or to-do lists, and anything in the past.
When unsure whether something is really for the user, leave it out. If nothing matters, return {"items": []}.
Dates: "this Friday" = the next Friday within 7 days; "early next week" = next Mon-Tue; "next week" = next Mon-Fri.
If they give several ranges ("Tue 2-4pm or Thu 10-12"), list each one in "windows", in their own clock.
Answer compact JSON only. Leave out any field that's empty or unknown:
{"items": [{"kind": "schedule_request|event|deadline|task|person", "title": "short, e.g. Coffee with Sam", "with": "person",
 "date": "YYYY-MM-DD", "time": "HH:MM", "duration_min": 60, "earliest_date": "YYYY-MM-DD", "latest_date": "YYYY-MM-DD",
 "earliest_time": "HH:MM (after 6pm = 18:00)", "latest_time": "HH:MM (before noon = 12:00)", "tz": "time zone
 written with the time or where they say they are, e.g. EST, Central or London", "windows": [{"date": "YYYY-MM-DD",
 "from": "HH:MM", "to": "HH:MM"}], "sure": false only if guessing, "quote": "the exact words, max 80 chars"}]}"""


def read_snippet(item):
    from . import llm
    # The fixed instructions come first and never change, so Qwen4 keeps them in memory between reads and only has to
    # read the new screen text (much faster). Today's dates change once a day; the screen text goes last.
    prompt = f"""{READ_RULES}
Dates: {_dates()}. Now: {config.now().strftime('%a %b %d %I:%M %p')}.
App: {item['app']} | Window: {item['title'][:120]}
SCREEN TEXT:
{item['snippet']}"""
    r = llm.json_call(prompt, max_tokens=500, purpose="screen")
    out = []
    for it in (r.get("items") or [])[:5]:
        if isinstance(it, dict) and it.get("kind") in ("schedule_request", "event", "deadline", "task", "person") and it.get("title"):
            out.append(it)
    return out


def _words(t):
    return {w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if len(w) > 2 and w not in ("due", "the", "send", "for")}


def _merge(found):
    """One card per thing: a to-do and a deadline (or two events) about the same thing become one."""
    out = []
    for it in sorted(found, key=lambda x: {"schedule_request": 0, "event": 1, "deadline": 2, "task": 3}[x["kind"]]):
        w = _words(it["title"])
        if any(len(w & _words(o["title"])) >= max(1, min(len(w), len(_words(o["title"]))) // 2 + 1) or
               (w and w == _words(o["title"])) for o in out):
            continue
        out.append(it)
    return out


# ---------------------------------------------------------------- findings
def _key(it):
    return f"{it['kind']}|{re.sub(r'[^a-z0-9]+', ' ', it['title'].lower()).strip()}|{it.get('date') or ''}"


def _save(it, item, extra=None):
    """Store a finding once (the same thing seen again is ignored). Returns its id, or None if it was seen before."""
    key = _key(it)
    if db.q("SELECT id FROM findings WHERE key=?", (key,), one=True):
        return None
    details = {**it, "app": item["app"], "window": item["title"][:200], **(extra or {})}
    return db.run("INSERT INTO findings(ts, kind, title, details, key, status) VALUES(?,?,?,?,?,?)",
                  (config.now().strftime("%Y-%m-%d %H:%M"), it["kind"], it["title"][:200],
                   json.dumps(details, ensure_ascii=False), key, "new"))


GENERIC = re.compile(r"^\s*(a |an |the )?(meeting|call|chat|coffee( chat)?|intro( call)?|catch[- ]?up( call)?|video call|"
                     r"meet(up)?|sync|schedule request|find a time)\s*$", re.I)


def _titled(it):
    """"Call" -> "Call with Dana Okafor": cards always say who it's with."""
    t, who = str(it.get("title") or "").strip(), str(it.get("with") or "").strip()
    if not who:
        return t or "Find a time"
    if who.split()[0].lower() in t.lower():
        return t
    base = re.sub(r"\s+(with|w/)\s*$", "", t) if t and (GENERIC.match(t) or len(t.split()) <= 3) else "Chat"
    return f"{base} with {who}"


def _own(it, item):
    """True when the quoted words are the user's own message (the line above the quote is the user's name)."""
    q = str(it.get("quote") or "").strip()[:40].lower()
    lines = [ln.strip() for ln in str(item.get("snippet") or "").splitlines()]
    from . import planner
    for i, ln in enumerate(lines):
        if q and q[:25] in ln.lower():
            for back in range(i - 1, max(-1, i - 4), -1):  # nearest "Name  9:58 AM" header above it
                m = re.match(r"^(.+?)\s{1,}\d{1,2}:\d{2}\s*(am|pm)?$", lines[back], re.I)
                if m:
                    return planner.is_me(m.group(1).strip())
            return False
    return False


def _asked_before(it, days=7):
    """A schedule request from the same person in the last week, still open: don't make a second card."""
    from . import pings
    who = pings.words(it.get("with") or "")[0]
    if not who:
        return False
    since = (config.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
    for r in db.q("SELECT details FROM findings WHERE kind='schedule_request' AND ts>=? AND status IN ('new','suggested')",
                  (since,)):
        try:
            d = json.loads(r["details"] or "{}")
        except ValueError:
            continue
        old = pings.words(d.get("with") or "")[0]
        if d.get("held") is None and old and (old <= who or who <= old):   # "Priya" ~ "Priya Raman", not "Sam Lee" ~ "Lee Park"
            return True
    return False


def _when(it, item=None):
    """(start in the user's zone, all_day, other zone or None). "3pm EST" / "10am London" are converted (DST-correct)."""
    z = tz.parse_tz(it.get("tz")) if it.get("tz") else None
    if not z and it.get("time"):
        z = tz.zone_in(it.get("quote") or "") or (tz.zone_in((item or {}).get("snippet") or "")
                                                       if len(set(m.lower() for m in _ZONE_WORDS.findall((item or {}).get("snippet") or ""))) == 1 else None)
    start, other, all_day = tz.local_from(it.get("date"), it.get("time"), z)
    return start, all_day, other


_ZONE_WORDS = re.compile(r"\b(?:[ECMP][SD]?T|GMT[+-]?\d*|UTC[+-]?\d*|BST|CET|CEST|IST|JST|AEST|AEDT|London|Paris|Berlin"
                         r"|Eastern|Pacific|Central|Mountain)\b")


def _already(it, start):
    """The same-thing check: is this find already in the Inbox (last 14 days, dismissed ones too) or on the calendar,
    maybe worded differently? Cheap word + date match; only borderline cases ask Qwen4 once.
    Returns "same", "new" or "unsure"."""
    from . import google, pings, planner
    cands = pings.recent_findings(14)
    if start:
        try:
            if google.status()["connected"]:
                cands += planner.calendar_around(start)
        except Exception as e:
            config.log("autopilot: calendar check skipped:", type(e).__name__)
    verdict, match = pings.same_thing(it["title"], start or it.get("date"), cands, ask_ai=it["kind"] != "task")
    if verdict != "new":
        config.log(f"autopilot: {verdict} as an earlier {match[2] if match else 'item'}; {it['kind']} skipped"
                   if verdict == "same" else f"autopilot: maybe a repeat; {it['kind']} kept quiet")
    return verdict


def handle(it, item):
    from . import google, inbox, planner
    sure = it.get("sure", True) is not False
    tag = "" if sure else "Not sure: "
    if it.get("with") and planner.is_me(it["with"]):      # never "a meeting with yourself"
        it["title"] = re.sub(r"\s+(with|w/)\s+" + re.escape(str(it["with"])) + r".*$", "", it["title"], flags=re.I) or it["title"]
        it.pop("with", None)
    if it["kind"] == "person":                   # People: only ASK ("Save Jordan to People?")
        from . import people
        people.spot(it, item)
        return
    if it["kind"] == "schedule_request":
        if not google.status()["connected"]:
            return
        if not it.get("with") or _own(it, item):           # the user's own message offering times: no card
            return
        it["title"] = _titled(it)
        if _asked_before(it):                             # a reworded follow-up from the same person: no 2nd card
            return
        fid = _save(it, item)
        if not fid:
            return
        from . import planner
        for attempt in range(4):                 # Google can time out for a moment: try again instead of giving up
            try:
                plan = planner.suggest(it, item)
                if plan["times"]:
                    break
            except Exception as e:
                if attempt == 3:
                    db.run("DELETE FROM findings WHERE id=?", (fid,))      # so the next read can try again
                    raise
                config.log("autopilot: finding times failed, retrying:", type(e).__name__)
            time.sleep(8)
        if not plan["times"]:
            db.run("DELETE FROM findings WHERE id=?", (fid,))
            return
        db.run("UPDATE findings SET details=?, status='suggested' WHERE id=?",
               (json.dumps({**it, "app": item["app"], "window": item["title"][:200], **plan}, ensure_ascii=False), fid))
        if not sure:                                          # Qwen4 is guessing: Inbox only, no popup
            _take_pkey(item)
            STATE["found"] += 1
            return
        inbox.announce(fid, _take_pkey(item), tg=False)       # the code's picks show at once...
        try:                                                  # ...then Qwen4 chooses the best times, says why, writes the reply
            better = planner.choose(it, plan)                 # (one call, the same one that used to only polish the reply)
            cur = json.loads((db.q("SELECT details FROM findings WHERE id=?", (fid,), one=True) or {}).get("details") or "{}")
            if cur.get("held") is None and db.q("SELECT 1 FROM findings WHERE id=? AND status='suggested'", (fid,)):
                for k in ("times", "why", "why_by", "reply"):  # not if the user already picked a time or said no
                    cur[k] = better.get(k, cur.get(k))
                if cur.get("why_by") != "qwen":
                    cur["why_by"] = "code_only"               # Qwen4 had no usable answer: the quick picks stay
                db.run("UPDATE findings SET details=? WHERE id=?", (json.dumps(cur, ensure_ascii=False), fid))
                inbox.popup(fid)
        except Exception as e:
            db.run("UPDATE findings SET details=json_set(details, '$.why_by', 'code_only') WHERE id=? "
                   "AND json_extract(details, '$.why_by')='code'", (fid,))
            if type(e).__name__ == "Preempted":
                pass
            config.log("autopilot: reply polish skipped:", type(e).__name__)
        inbox.announce_telegram(fid)
        STATE["found"] += 1
        return
    start, all_day, other = _when(it, item)
    if it["kind"] in ("event", "deadline", "task") and not item.get("force_new"):
        if start and start < config.now() - timedelta(hours=1):
            return
        verdict = _already(it, start)
        if verdict == "same":
            return
        if verdict == "unsure":
            sure = False                                  # maybe a repeat: Inbox only, no ping
    if other:
        it["tz"] = tz.zone_label(other)
    if it["kind"] in ("event", "deadline") and start:
        fid = _save(it, item)
        if not fid:
            return
        dur = max(15, min(600, int(it.get("duration_min") or 60)))
        end = None if all_day else start + timedelta(minutes=dur if it["kind"] == "event" else 30)
        title = it["title"] if it["kind"] == "event" else f"Due: {it['title']}" if not it["title"].lower().startswith("due") \
            else it["title"]
        when = start.strftime("%a %b %d").replace(" 0", " ") + ("" if all_day else ", " + tz.both_times(start, other))
        desc = f"Added by Secretary Autopilot from {item['app']}: \"{(it.get('quote') or '')[:200]}\""
        if other and not all_day:
            desc += f"\nTime given as {start.astimezone(other).strftime('%I:%M %p').lstrip('0')} {tz.zone_label(other)}."
        args = {"title": title, "start": start.isoformat(), "end": end.isoformat() if end else None, "all_day": all_day,
                "location": "", "description": desc}
        row = db.add_action("calendar_add", args, f"{tag}Add event: {title}",
                            f"{when}\nSeen in {item['app'].replace('.exe', '')}: \"{(it.get('quote') or '')[:160]}\"")
        db.run("UPDATE findings SET status='asked', details=json_set(details, '$.action', ?) WHERE id=?", (row["id"], fid))
        _announce(fid, item, sure, it, start)
        STATE["found"] += 1
        return
    if it["kind"] in ("task", "deadline"):
        fid = _save(it, item)
        if not fid:
            return
        args = {"text": it["title"][:200]}
        if start:
            remind = start if not all_day else start.replace(hour=9)
            args.update(due=start.strftime("%a %b %d" if all_day else "%a %b %d, %I:%M %p").replace(" 0", " "),
                        remind_at=remind.isoformat())
        row = db.add_action("todo_add", args, f"{tag}Add to-do: {it['title'][:120]}",
                            (f"Due {args['due']}\n" if args.get("due") else "")
                            + f"Seen in {item['app'].replace('.exe', '')}: \"{(it.get('quote') or '')[:160]}\"")
        db.run("UPDATE findings SET status='asked', details=json_set(details, '$.action', ?) WHERE id=?", (row["id"], fid))
        _announce(fid, item, sure, it, start)
        STATE["found"] += 1


FAR_OFF = timedelta(days=2)


def _announce(fid, item, sure, it=None, start=None):
    """Sure, soon finds pop up (and go to Telegram). These wait quietly in the Inbox instead (no ping): "not sure" or
    maybe-a-repeat ones, things more than ~2 days away, and finds from an app whose cards the user keeps dismissing.
    Ctrl+Alt+W always shows its result."""
    from . import inbox, notify, pings
    key = _take_pkey(item)
    far = start is not None and start - config.now() > FAR_OFF
    loud = item.get("force") or (sure and not far and not pings.quiet(item.get("app")))
    if loud and it is not None and not item.get("force"):
        loud = pings.claim(it["title"], "find", start or it.get("date"))     # shared ping log: once per thing
    if loud:
        inbox.announce(fid, key)
    elif key:
        notify.close_popup(key)


def _take_pkey(item):
    """The first card found replaces the "checking…" popup; later ones get their own."""
    return item.pop("pkey", None)


def notify_plain(title, line="", key=None):
    """A short popup with no buttons (e.g. "Can't read this window")."""
    from . import notify
    notify.popup(key or f"s{time.time()}", title, [line] if line else [], [], color="grey", label="AUTOPILOT")


def worker():
    from . import imagegen, llm
    for _ in range(60):                     # pre-read the instructions once Qwen4 is up, so the first real read is quick
        try:
            if llm.STATE["status"] == "ready" and not llm.STATE["warming"]:
                read_snippet({"app": "none", "title": "warm-up", "snippet": "(empty)"})
                break
        except Exception:
            pass
        time.sleep(10)
    while True:
        item = _q.get()[2]
        while imagegen.STATE["status"] != "off" or llm.PAUSED["why"]:
            STATE["status"] = "waiting (Image maker is on)"
            time.sleep(10)
        for attempt in range(20):                        # each chat message can interrupt a read: keep trying
            try:
                STATE["status"] = "reading"
                found = _merge(read_snippet(item))
                before = STATE["found"]
                STATE.update(checked=STATE["checked"] + 1, last=config.now().strftime("%I:%M %p").lstrip("0"))
                for it in found:
                    try:
                        handle(it, item)
                    except Exception as e:
                        config.log("autopilot: handling a finding failed:", type(e).__name__, e)
                if item.get("pkey"):                     # nothing came of it: replace or remove the "checking…" popup
                    if item.get("force"):
                        notify_plain("Nothing new to add from this window",
                                     "Already in your Inbox, or no plans, deadlines or promises here.", item["pkey"])
                    else:
                        from . import notify
                        notify.close_popup(item["pkey"])
                break
            except llm.Preempted:
                STATE["status"] = "waiting (you're chatting)"
                time.sleep(2)
                while llm.chat_active():                 # go on right after the chat, not a fixed 20 s later
                    time.sleep(1)
            except Exception as e:
                config.log("autopilot spotter:", type(e).__name__, e)
                time.sleep(30)
        if item.get("pkey"):                             # gave up: don't leave a "checking…" popup behind
            from . import notify
            notify.close_popup(item["pkey"])
        STATE["status"] = "idle"


def hold(fid, i, where):
    """The user tapped "Hold <time>" (window or Telegram): add that time to the calendar. The tap is the approval, so
    it goes through the same locked path as every Approve click (telegram.decide -> tools.execute)."""
    from . import telegram
    r = db.q("SELECT * FROM findings WHERE id=?", (int(fid),), one=True)
    if not r:
        return False, "That suggestion is gone."
    d = json.loads(r["details"] or "{}")
    times = d.get("times") or []
    if not 0 <= int(i) < len(times):
        return False, "That time isn't there any more."
    if d.get("held") is not None:
        return False, "Already on your calendar: " + times[int(d["held"])]["label"]
    t = times[int(i)]
    title = r["title"] + (f" with {d['with']}" if d.get("with") and d["with"].lower() not in r["title"].lower() else "")
    args = {"title": title, "start": t["start"], "end": t["end"], "all_day": False, "location": "",
            "description": f"Held by Secretary Autopilot (suggested from {d.get('app', 'a chat')})"}
    row = db.add_action("calendar_add", args, f"Add event: {title}", t["label"])
    ok, text = telegram.decide(row["id"], "approve", where)
    if ok:
        d["held"] = int(i)
        db.run("UPDATE findings SET details=?, status='held' WHERE id=?", (json.dumps(d, ensure_ascii=False), r["id"]))
        from . import pings
        pings.learn(d.get("app"), "yes")
        from . import habits
        habits.log_feedback("hold", r["id"], {"kind": r["kind"], "title": r["title"], "took": t["label"],
                                              "offered": [x["label"] for x in times]})
    return ok, text


def on_decided(aid, decision):
    """An Approve / Cancel on a card Autopilot made: remember it for habit learning."""
    r = db.q("SELECT id, kind, title, details FROM findings WHERE json_extract(details, '$.action')=?", (int(aid),), one=True)
    if r:
        from . import habits, pings
        d = json.loads(r["details"] or "{}")
        pings.learn(d.get("app"), "yes" if decision == "approve" else "no")
        habits.log_feedback("approve" if decision == "approve" else "cancel", r["id"],
                            {"kind": r["kind"], "title": r["title"], "date": d.get("date"), "time": d.get("time"),
                             "seen_in": d.get("app")})


def dismiss(fid):
    r = db.q("SELECT kind, title, details FROM findings WHERE id=?", (int(fid),), one=True)
    if r:
        d = json.loads(r["details"] or "{}")
        if r["kind"] == "schedule_request":
            from . import habits
            habits.log_feedback("ignore", int(fid), {"kind": r["kind"], "title": r["title"],
                                                     "offered": [x["label"] for x in d.get("times") or []]})
        aid = d.get("action")
        if aid:
            a = db.action(aid)
            if a and a["status"] == "waiting":
                from . import telegram
                telegram.decide(aid, "cancel", "app")
        db.run("UPDATE findings SET status='dismissed' WHERE id=?", (int(fid),))
        if not aid:                                       # (with an action, on_decided above already counted it)
            from . import pings
            pings.learn(d.get("app"), "no")


def recent(limit=20):
    rows = db.q("SELECT * FROM findings ORDER BY id DESC LIMIT ?", (limit,))
    for r in rows:
        r["details"] = json.loads(r["details"] or "{}")
        aid = r["details"].get("action")
        if aid:
            a = db.action(aid)
            r["action_status"] = a["status"] if a else None
    return rows
