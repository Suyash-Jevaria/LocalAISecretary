"""Stage 5, Meeting reminders. Read-only (never changes the calendar or email).
ONE reminder per event (popup + Telegram), through the ping center so nothing else pings about it again:
- 15 minutes before (prep time setting); in-person events: travel time (default 20 min) + 10 min before, with
  "leave by".
- On the same card: who's coming (from People), recent emails with them or about it, related to-dos and notes, and
  Join (online) / Directions (in person) buttons.
Colour: blue (calendar)."""
import os
import re
import time
from datetime import timedelta

from . import config, db

LINK = re.compile(r"https?://[^\s<>\"]*(zoom\.us/j|meet\.google\.com|teams\.microsoft\.com|teams\.live\.com|webex\.com)[^\s<>\"]*", re.I)
ONLINE_WORDS = re.compile(r"zoom|google meet|teams|online|virtual|webex|https?://", re.I)
STOP = set("the a an and or of to for with in on at my meeting call sync chat 1:1 weekly daily catch up catchup".split())


def settings():
    s = {"on": True, "travel_min": 20, "prep_min": 15}
    s.update(db.kv_get("meet_settings") or {})
    return s


def _now():
    return config.now().replace(tzinfo=None)


def _once(key):
    if db.kv_get(key):
        return False
    db.kv_set(key, _now().strftime("%Y-%m-%d %H:%M"))
    return True


def join_link(ev):
    if ev.get("link"):
        return ev["link"]
    m = LINK.search((ev.get("where") or "") + " " + (ev.get("desc") or ""))
    return m.group(0).rstrip(").,") if m else ""


def in_person(ev):
    w = (ev.get("where") or "").strip()
    return bool(w) and not ONLINE_WORDS.search(w)


def _words(t):
    return {w for w in re.findall(r"[a-z0-9]{3,}", (t or "").lower()) if w not in STOP}


def related(ev):
    """People coming, emails with them / about it, and matching to-dos and notes (all from this PC's database)."""
    from . import people
    who = []
    try:
        coming, likely = people._who_at(ev)
        who = [people.short(p) + (" · " + "; ".join(people.brief(p, 2)) if people.brief(p, 2) else "") for p in coming[:4]]
    except Exception as e:
        config.log("meetings: people skipped:", type(e).__name__)
    addrs = [a for _, a in ev.get("who", []) if a]
    words = _words(ev.get("title"))
    mails = []
    if db.q("SELECT name FROM sqlite_master WHERE name='emails'"):
        since = (_now() - timedelta(days=21)).strftime("%Y-%m-%d")
        rows = db.q("SELECT sender, subject, summary, sender_email FROM emails WHERE ts >= ? AND subject != '' "
                    "AND category NOT IN ('promo','social','newsletter') ORDER BY ts DESC LIMIT 300", (since,))
        for r in rows:
            if r["sender_email"] in addrs or (words and len(words & _words(r["subject"])) >= max(1, min(2, len(words)))):
                mails.append(f"{r['sender']}: {r['subject'][:70]}")
            if len(mails) >= 3:
                break
    notes = []
    if words:
        for n in db.notes("todo") + db.notes("note"):
            if not n.get("done") and words & _words(n["text"]):
                notes.append(n["text"][:90])
    return who, mails, notes[:3]


def _say(key, title, lines, buttons, label, telegram=True):
    from . import notify
    notify.popup(key, title, [x for x in lines if x], buttons, color="blue", label=label)
    if telegram:
        from . import telegram as tg
        if tg.configured():
            tg.send("🗓 " + title + "\n" + "\n".join(x for x in lines if x)
                    + "".join(f"\n{b['label']}: {b['url']}" for b in buttons if b.get("url")))


def _t(d):
    return d.strftime("%I:%M %p").lstrip("0")


def lead_min(ev, s=None):
    """How long before an event its ONE reminder comes: travel time + 10 min for in-person events, else the prep
    time (15 min by default)."""
    s = s or settings()
    return max(int(s["prep_min"]), int(s["travel_min"]) + 10) if in_person(ev) else int(s["prep_min"])


def remind(ev, mins, s=None):
    """The one reminder for an event: start time, leave-by (in person), who's coming, recent emails, notes, and the
    Join / Directions buttons. Replaces the old prep + leave-by + join-now + 60/30-minute pings."""
    s = s or settings()
    who, mails, notes = related(ev)
    link = join_link(ev)
    first = f"Starts {_t(ev['start'])}"
    if in_person(ev):
        leave = ev["start"] - timedelta(minutes=int(s["travel_min"]))
        first += f" · {ev['where'][:50]} · leave by {_t(leave)} ({s['travel_min']} min travel)"
    elif ev.get("where") and not link:
        first += f" · {ev['where'][:60]}"
    lines = [first]
    if who:
        lines.append("Who: " + " | ".join(who))
    elif ev.get("who"):
        lines.append("Who: " + ", ".join(n or a for n, a in ev["who"][:5]))
    extra = ([("Recent emails: " + " | ".join(mails))] if mails else []) + ([("Your notes: " + " | ".join(notes))] if notes else [])
    if extra:
        lines.append(" · ".join(extra))
    b = []
    if link:
        b.append({"label": "Join", "action": f"meet:join:{ev['id']}", "main": True, "url": link})
    if in_person(ev):
        b.append({"label": "Directions", "action": f"meet:map:{ev['id']}", "main": not link})
    title = (f"Leave by {_t(ev['start'] - timedelta(minutes=int(s['travel_min'])))}: {ev['title']}" if in_person(ev)
             else f"In {mins} min: {ev['title']}")
    _say(f"meet-{ev['id']}", title, lines, b, "MEETING")


def prep(ev, mins):                     # old name, kept for anything that still calls it
    remind(ev, mins)


def tick():
    from . import people, pings
    s = settings()
    if not s["on"]:
        return
    now = _now()
    for ev in people._events_today():
        mins = (ev["start"] - now).total_seconds() / 60
        if mins <= 0 or mins > 120:
            continue
        if mins <= lead_min(ev, s) and _once(f"meet_one_{ev['id']}_{ev['start']:%Y%m%d%H%M}") \
                and pings.claim(ev["title"], "remind", ev["start"]):
            remind(ev, max(1, round(mins)), s)


def act(action, where="app"):
    from . import people
    m = re.fullmatch(r"meet:(join|map):(.+)", action or "")
    if not m:
        return False, "Unknown button."
    ev = next((e for e in people._events_today() if e["id"] == m.group(2)), None)
    if not ev:
        return False, "I can't find that event anymore."
    if m.group(1) == "join":
        link = join_link(ev)
        if not link.startswith("https://"):
            return False, "No join link."
        os.startfile(link)
        return True, "Opening the meeting."
    import urllib.parse
    os.startfile("https://www.google.com/maps/dir/?api=1&destination=" + urllib.parse.quote(ev.get("where") or ""))
    return True, "Opened directions."


def upcoming():
    """For the app: today's next meetings with their prep."""
    from . import people
    out, now = [], _now()
    for ev in people._events_today():
        if ev["end"] < now:
            continue
        who, mails, notes = related(ev)
        out.append({"id": ev["id"], "title": ev["title"], "time": ev["start"].strftime("%I:%M %p").lstrip("0"),
                    "where": ev.get("where") or "", "link": join_link(ev), "in_person": in_person(ev),
                    "who": who or [n or a for n, a in ev.get("who", [])][:5], "mails": mails, "notes": notes})
        if len(out) >= 4:
            break
    return {"meetings": out, "settings": settings()}


def worker():
    time.sleep(50)
    while True:
        try:
            tick()
        except Exception as e:
            config.log("meetings: worker error:", type(e).__name__, e)
        time.sleep(30)
