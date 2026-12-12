"""Email (Stage 3): checks Gmail every 15 minutes, sorts new mail, pings right away for urgent mail, saves reply DRAFTS in
the user's style (telling them each time), links deadlines / promises / people / bills to the rest of the Secretary,
suggests inbox tidy-ups, and sends an evening summary.

HARD LOCK: this file never sends, trashes or deletes email. The only Gmail writes are: saving a draft (the user reviews
and sends it in Gmail themselves) and archiving promos, which only happens after the user presses Approve on a batch.
What's stored per email: sender, subject, date, a one-line summary, category, flags. Not the email text. Kept 90 days."""
import json
import os
import re
import threading
import time
import urllib.parse
from collections import Counter
from datetime import datetime, timedelta

from . import config, db

db.run("""CREATE TABLE IF NOT EXISTS emails (id TEXT PRIMARY KEY, thread TEXT, sender TEXT, sender_email TEXT,
          subject TEXT, ts TEXT, summary TEXT DEFAULT '', category TEXT DEFAULT '', urgent INTEGER DEFAULT 0,
          why TEXT DEFAULT '', needs_reply INTEGER DEFAULT 0, status TEXT DEFAULT 'new', draft_id TEXT DEFAULT '',
          thumb TEXT DEFAULT '', created TEXT NOT NULL)""")
db.run("CREATE INDEX IF NOT EXISTS emails_ts ON emails(ts)")
db.run("""CREATE TABLE IF NOT EXISTS bills (id INTEGER PRIMARY KEY, email TEXT, service TEXT, amount TEXT, due TEXT,
          recurring INTEGER DEFAULT 0, ts TEXT NOT NULL)""")

STATE = {"status": "idle", "last": "", "checked": 0, "alerts": 0, "drafts": 0}
AUTOMATED = re.compile(r"no-?reply|do-?not-?reply|notifications?@|mailer|bounce|newsletter|updates?@|news@|info@|"
                       r"marketing|promo|alerts?@", re.I)
SCHOOL = re.compile(r"\.edu\b|instructure|canvas", re.I)
CATEGORY_LABEL = {"CATEGORY_PROMOTIONS": "promo", "CATEGORY_SOCIAL": "social", "CATEGORY_FORUMS": "newsletter"}


def settings():
    s = {"on": True, "minutes": 15, "tg_detail": "full", "summary_hour": 20, "drafts": True}
    s.update(db.kv_get("mail_settings", {}) or {})
    return s


def set_settings(ch):
    s = settings()
    for k in ("on", "drafts"):
        if k in ch:
            s[k] = bool(ch[k])
    if "minutes" in ch:
        s["minutes"] = max(5, min(120, int(ch["minutes"] or 15)))
    if ch.get("tg_detail") in ("full", "sender"):
        s["tg_detail"] = ch["tg_detail"]
    db.kv_set("mail_settings", s)
    return s


def _now():
    return config.now().replace(tzinfo=None)


def _ts():
    return _now().strftime("%Y-%m-%d %H:%M")


def gmail_link(thread=None, page="all"):
    from . import google
    who = urllib.parse.quote(google.status().get("email") or "")
    return f"https://mail.google.com/mail/?authuser={who}#" + (f"all/{thread}" if thread else page)


# ---------------------------------------------------------------- what the user does (for "urgent" + style)
def _sent_scan():
    """Once a day: who the user emails (frequent senders) and which threads they wrote in (replies to them)."""
    from . import google
    cache = db.kv_get("mail_sent_scan") or {}
    if cache.get("day") == _now().strftime("%Y-%m-%d"):
        return cache
    counts, threads, page = Counter(), [], None
    for _ in range(3):
        p = {"q": "in:sent newer_than:90d", "maxResults": 100}
        if page:
            p["pageToken"] = page
        r = google.api("GET", google.GMAIL + "/messages", p)
        for m in r.get("messages", []):
            threads.append(m["threadId"])
        page = r.get("nextPageToken")
        if not page:
            break
    for tid in list(dict.fromkeys(threads))[:60]:          # who those threads were with
        try:
            t = google.api("GET", f"{google.GMAIL}/threads/{tid}", {"format": "metadata", "metadataHeaders": ["To", "From"]})
        except Exception:
            continue
        for m in t.get("messages", []):
            h = google._headers(m)
            if "SENT" in m.get("labelIds", []):
                for _, a in __import__("email.utils", fromlist=["getaddresses"]).getaddresses([h.get("to", "")]):
                    if a:
                        counts[a.lower()] += 1
    cache = {"day": _now().strftime("%Y-%m-%d"), "frequent": [a for a, n in counts.most_common(60) if n >= 2],
             "threads": list(dict.fromkeys(threads))[:300]}
    db.kv_set("mail_sent_scan", cache)
    return cache


def learn_style(force=False):
    """A short description of how the user writes (from their Sent mail, read on this PC). Refreshed weekly."""
    from . import google, llm
    st = db.kv_get("mail_style") or {}
    if not force and st.get("day", "") > (_now() - timedelta(days=7)).strftime("%Y-%m-%d"):
        return st.get("text", "")
    ids = google.api("GET", google.GMAIL + "/messages", {"q": "in:sent newer_than:180d", "maxResults": 25}).get("messages", [])
    samples = []
    for m in ids[:25]:
        try:
            b = google.read_mail(m["id"])["body"]
        except Exception:
            continue
        b = re.split(r"\n(On .{5,80} wrote:|-----Original Message|From: )", b)[0].strip()
        if 20 < len(b) < 1500:
            samples.append(b[:600])
        if len(samples) >= 12:
            break
    if not samples:
        return ""
    r = llm.json_call("Describe how this person writes emails, so someone could write replies that sound like them: "
                      "length, greeting, sign-off and name, tone, punctuation, typical phrases. 4-6 short lines.\n\n"
                      + "\n---\n".join(samples)[:7000] + '\n\nAnswer JSON: {"style": "..."}', max_tokens=300, purpose="side")
    text = str(r.get("style") or "").strip()
    db.kv_set("mail_style", {"day": _now().strftime("%Y-%m-%d"), "text": text})
    return text


# ---------------------------------------------------------------- reading new mail
def _people_emails():
    out = {}
    for r in db.q("SELECT id, name, info FROM people WHERE archived=0"):
        e = (json.loads(r["info"] or "{}").get("email") or "").lower()
        for a in re.findall(r"[\w.+-]+@[\w.-]+", e):
            out[a] = r["name"]
    return out


def _list_new(first_run):
    from . import google
    q = "in:inbox newer_than:1d" if not first_run else "in:inbox newer_than:12h"
    r = google.api("GET", google.GMAIL + "/messages", {"q": q, "maxResults": 40})
    ids = [m for m in r.get("messages", [])]
    seen = {x["id"] for x in db.q("SELECT id FROM emails WHERE id IN (%s)" % ",".join("?" * len(ids)),
                                   [m["id"] for m in ids])} if ids else set()
    return [m for m in ids if m["id"] not in seen]


def _classify(msg, signals, labels):
    from . import llm
    fb = db.kv_get("mail_feedback") or {}
    prompt = f"""You sort the user's new email. Today is {_now().strftime('%a %b %d %Y %I:%M %p')}.
Signals the code found: {json.dumps(signals)}
Senders the user said are NOT urgent: {', '.join(fb.get('not', [])[-15:]) or 'none'}. Senders they said ARE urgent: {', '.join(fb.get('yes', [])[-15:]) or 'none'}.
Urgent = the user should see it within a few hours because a real person or institution needs something soon:
a professor/school asking or warning them, a job/interview/internship step, a security or fraud alert, a payment that fails
or is overdue, a reply to something they sent that asks something, or a personal deadline within ~48 hours.
NOT urgent: newsletters, promos, marketing, scholarship/job listing digests, routine receipts, statements, renewal notices
and shipping updates (unless something failed), and casual plans that aren't for today.
needs_reply = a real person is asking the user something or waiting on them.
items = things to put on the calendar or to-do list or people to remember:
 kind "event" (dated plan/meeting), "deadline" (something due), "task" (user promised or was asked to do something),
 "schedule_request" (asks to find a time to meet), "person" (introduces someone new to the user).
Answer compact JSON, leave out empty fields:
{{"category": "school|jobs|money|people|newsletter|promo|updates|other", "urgent": false, "why": "few words",
 "needs_reply": false, "summary": "one line, max 120 chars", "items": [{{"kind": "...", "title": "...", "date": "YYYY-MM-DD",
 "time": "HH:MM", "tz": "time zone written with the time, e.g. EST or London", "with": "",
 "quote": "exact words, max 80 chars"}}], "bill": {{"service": "", "amount": "$", "due": "YYYY-MM-DD",
 "recurring": true}}}}

EMAIL
From: {msg['from']}
To: {msg['to']}
Subject: {msg['subject']}
Labels: {', '.join(labels)}

{msg['body'][:5000]}"""
    return llm.json_call(prompt, max_tokens=500, purpose="side")


QUOTED = re.compile(r"\n(On .{5,120}wrote:|-{2,} ?Original Message|From: .{3,120}\nSent: |_{10,})", re.S)


def thread_text(thread_id, limit=6000):
    """The whole Gmail thread as plain text for the AI, oldest first, trimmed: quoted history cut off each message,
    the newest message up to 3000 characters, older ones up to 800, at most the last 8 messages.
    Returns (text, last_from_others_id, subject). One Gmail read (threads.get)."""
    from . import google, planner
    t = google.api("GET", f"{google.GMAIL}/threads/{urllib.parse.quote(str(thread_id))}", {"format": "full"})
    msgs = t.get("messages", [])[-8:]
    parts, last_other, subject = [], None, ""
    for i, m in enumerate(msgs):
        h = google._headers(m)
        subject = subject or h.get("subject", "")
        body = re.sub(r"[ \t]+", " ", google._body(m.get("payload") or {}))
        body = QUOTED.split(body)[0]
        body = re.sub(r"(?m)^>.*$", "", body)
        body = re.sub(r"\n\s*\n+", "\n\n", body).strip()
        cap = 3000 if i == len(msgs) - 1 else 800
        mine = planner.is_me(h.get("from", "")) or "SENT" in m.get("labelIds", [])
        if not mine:
            last_other = m["id"]
        parts.append(f"--- {'YOU (the user)' if mine else google._short_from(h.get('from'))}, {h.get('date', '')[:22]}:\n"
                     + (body[:cap] + (" […]" if len(body) > cap else "")))
    text = "\n".join(parts)
    if len(text) > limit:                         # keep the newest messages whole, trim from the oldest
        text = "[older messages trimmed]\n" + text[-limit:]
    return text, last_other or (msgs[-1]["id"] if msgs else None), subject


def _write_reply(thread, subject):
    """Qwen4 writes the reply from the whole thread, in the user's style. Never accepts or promises anything."""
    from . import llm
    style = learn_style()
    r = llm.json_call(f"""Write a reply to the LAST message of this email thread AS the user, in their style. Keep it
short and natural, and use the earlier messages for context (don't repeat what was already said or asked).
Never accept, decline, agree to, or promise anything on the user's behalf, and never invent facts: where the user must
decide or add information, leave a clear [bracket] like [yes/no], [your answer] or [time that works]. No subject line.
How the user writes: {style or 'short, friendly, plain'}
Today: {_now().strftime('%a %b %d')}

THREAD "{subject[:150]}" (oldest first):
{thread}

Answer JSON: {{"reply": "..."}}""", max_tokens=500, purpose="side")
    return str(r.get("reply") or "").strip()


def _draft(msg, row):
    """Auto-draft for new mail that needs a reply: reads the whole thread (trimmed), saves a Gmail DRAFT only."""
    from . import google
    try:
        thread, _, _ = thread_text(row.get("thread") or msg.get("thread_id"))
    except Exception as e:
        config.log("mail: thread read failed, using the newest email:", type(e).__name__)
        thread = f"--- {msg['from']}:\n{msg['body'][:4000]}"
    body = _write_reply(thread, msg["subject"])
    if not body:
        return None
    raw, thread_id, _ = google.build_mail(None, None, body, reply_to=msg["id"])
    with google.only("draft"):                          # the lock allows creating a draft here, nothing else
        d = google.save_draft(raw, thread_id)           # a DRAFT only: the user sends it from Gmail
    return d.get("draft_id")


# ---------------------------------------------------------------- "draft a reply to this" (wheel / Ctrl+Alt+G)
def _find_thread(text):
    """The Gmail thread for an email the user has open/selected: by Subject (+ sender), else by a distinctive line."""
    from . import google
    subj = re.search(r"(?im)^\s*subject:\s*(.+)$", text)
    subj = subj.group(1).strip() if subj else ""
    if not subj:                                        # a Gmail window title: "Re: Lunch? - me@x.com - Gmail"
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        subj = re.sub(r"\s+-\s+\S+@\S+\s+-\s+Gmail.*$|\s+-\s+Gmail$", "", first)[:120] if len(first) < 150 else ""
    sender = next((a for a in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text) if not _me(a)), "")
    tries = []
    clean = re.sub(r"^(re|fwd?|aw):\s*", "", subj, flags=re.I).replace('"', "")
    if clean:
        tries.append(f'subject:"{clean}"' + (f" from:{sender}" if sender else ""))
        tries.append(f'subject:"{clean}"')
    lines = sorted((ln.strip() for ln in text.splitlines() if 30 <= len(ln.strip()) <= 200), key=len, reverse=True)
    if lines:
        tries.append('"' + " ".join(lines[0].replace('"', "").split()[:10]) + '"')
    for q in tries:
        ids = google.api("GET", google.GMAIL + "/messages", {"q": q, "maxResults": 3}).get("messages", [])
        if ids:
            return ids[0]["threadId"]
    return None


def _me(addr):
    from . import planner
    return planner.is_me(addr)


def draft_for_text(text):
    """Text of the email the user has open/selected -> finds the Gmail thread, reads the whole thread, writes a reply
    in the user's style -> Approve card "Save draft". NEVER sends; nothing is saved until the user presses Save draft.
    Returns {"ok", "action_id", "message"}."""
    from . import google, notify
    text = str(text or "").strip()
    if not text:
        return {"ok": False, "action_id": None, "message": "Select the email (or open it) first."}
    if not google.status()["connected"]:
        return {"ok": False, "action_id": None, "message": "Gmail isn't connected (Settings)."}
    tid = _find_thread(text)
    if not tid:
        return {"ok": False, "action_id": None, "message": "I couldn't find that email in Gmail."}
    thread, reply_to, subject = thread_text(tid)
    body = _write_reply(thread, subject)
    if not body:
        return {"ok": False, "action_id": None, "message": "The draft came out empty. Try again."}
    raw, thread_id, shown = google.build_mail(None, None, body, reply_to=reply_to)
    subj = shown.split("Subject: ", 1)[1].split("\n", 1)[0] if "Subject: " in shown else subject
    row = db.add_action("gmail_draft", {"raw": raw, "thread": thread_id}, f"Save draft: {subj}"[:200], shown)
    notify.popup(f"dr{row['id']}", f"Draft reply: {subj}"[:150],
                 [body[:250], "Saved to Gmail Drafts only when you press Save draft. Never sent."],
                 [{"label": "Save draft", "action": f"mail:save:{row['id']}", "main": True},
                  {"label": "Skip", "action": f"mail:skip:{row['id']}"}], color="blue", label="EMAIL · DRAFT")
    return {"ok": True, "action_id": row["id"], "message": f"Draft ready for \"{subj}\". Press Save draft to put it in Gmail."}


def _say(key, title, lines, buttons, label, telegram=True, color="blue"):
    from . import notify
    notify.popup(key, title, lines, buttons, color=color, label=label)
    if telegram:
        from . import telegram as tg
        if tg.configured():
            tg.send("✉️ " + title + ("\n" + "\n".join(x for x in lines if x) if lines else ""),
                    buttons=[(b["label"][:30], "ibx:" + b["action"]) for b in buttons if b["action"].startswith("mail:")
                             and not b["action"].startswith(("mail:open", "mail:drafts"))][:4] or None)


def process(m, scan, people_mail):
    from . import google, spotter
    full = google.api("GET", f"{google.GMAIL}/messages/{m['id']}", {"format": "metadata",
                                                                     "metadataHeaders": ["From", "To", "Subject", "Date"]})
    labels = full.get("labelIds", [])
    h = google._headers(full)
    sender, addr = __import__("email.utils", fromlist=["parseaddr"]).parseaddr(h.get("from", ""))
    addr = (addr or "").lower()
    ts = datetime.fromtimestamp(int(full.get("internalDate", 0)) / 1000).strftime("%Y-%m-%d %H:%M")
    row = {"id": m["id"], "thread": full.get("threadId"), "sender": sender or addr, "sender_email": addr,
           "subject": h.get("subject", "(no subject)")[:200], "ts": ts}
    db.run("INSERT OR IGNORE INTO emails(id, thread, sender, sender_email, subject, ts, created) VALUES(?,?,?,?,?,?,?)",
           (row["id"], row["thread"], row["sender"], addr, row["subject"], ts, _ts()))
    cat = next((CATEGORY_LABEL[x] for x in labels if x in CATEGORY_LABEL), None)
    if cat == "promo" or "SPAM" in labels:              # promos: no AI needed, never urgent
        db.run("UPDATE emails SET category=?, status='done' WHERE id=?", (cat or "promo", m["id"]))
        return
    msg = google.read_mail(m["id"])                     # the text is used here and then dropped (not stored)
    signals = {"in_people": people_mail.get(addr, ""), "you_email_them_often": addr in scan.get("frequent", []),
               "school": bool(SCHOOL.search(addr)), "reply_to_your_email": row["thread"] in scan.get("threads", []),
               "automated_sender": bool(AUTOMATED.search(addr))}
    c = _classify(msg, signals, labels)
    urgent = bool(c.get("urgent"))
    fb = db.kv_get("mail_feedback") or {}
    if addr in fb.get("not", []):
        urgent = False
    if addr in fb.get("yes", []):
        urgent = True
    from . import planner
    from_me = planner.is_me(addr)                       # a note to self / own mail: no reply draft, no scheduling
    needs = bool(c.get("needs_reply")) and not signals["automated_sender"] and not from_me
    db.run("UPDATE emails SET summary=?, category=?, urgent=?, why=?, needs_reply=?, status=? WHERE id=?",
           (str(c.get("summary") or msg["subject"])[:200], str(c.get("category") or "other")[:20], int(urgent),
            str(c.get("why") or "")[:80], int(needs), "alerted" if urgent else "new", m["id"]))
    s = settings()
    who = row["sender"] or addr
    if urgent:
        STATE["alerts"] += 1
        lines = [row["subject"], c.get("summary") or ""] if s["tg_detail"] == "full" else []
        _say(f"m{m['id']}", f"Urgent email from {who}", lines + ([f"Why: {c['why']}"] if c.get("why") else []),
             [{"label": "Open in Gmail", "action": f"mail:open:{m['id']}", "main": True},
              {"label": "Done", "action": f"mail:done:{m['id']}"},
              {"label": "👍", "action": f"mail:up:{m['id']}"}, {"label": "👎 Not urgent", "action": f"mail:down:{m['id']}"}],
             "EMAIL · URGENT", color="amber")
    if needs and s["drafts"]:
        try:
            did = _draft(msg, row)
            if did:
                STATE["drafts"] += 1
                db.run("UPDATE emails SET draft_id=?, status=CASE WHEN status='alerted' THEN status ELSE 'drafted' END WHERE id=?",
                       (did, m["id"]))
                _say(f"d{m['id']}", f"Drafted a reply to {who}", [row["subject"]] if s["tg_detail"] == "full" else [],
                     [{"label": "Open Drafts", "action": "mail:drafts:0", "main": True}], "EMAIL · DRAFT SAVED IN GMAIL")
        except Exception as e:
            config.log("mail: draft failed:", type(e).__name__, e)
    item = {"app": "Gmail", "title": row["subject"], "snippet": msg["body"][:1500], "ts": _ts()}
    for it in (c.get("items") or [])[:4]:               # deadlines/events -> calendar cards, promises -> to-dos, people -> ask
        if isinstance(it, dict) and it.get("kind") in ("event", "deadline", "task", "schedule_request", "person") and it.get("title") \
                and not (from_me and it["kind"] in ("schedule_request", "person")):
            try:
                spotter.handle(it, item)
            except Exception as e:
                config.log("mail: linking failed:", type(e).__name__)
    b = c.get("bill")
    if isinstance(b, dict) and (b.get("amount") or b.get("service")):
        db.run("INSERT INTO bills(email, service, amount, due, recurring, ts) VALUES(?,?,?,?,?,?)",
               (m["id"], str(b.get("service") or who)[:80], str(b.get("amount") or "")[:30], str(b.get("due") or "")[:10],
                int(bool(b.get("recurring"))), ts))


def check():
    from . import google
    if not google.status()["connected"]:
        STATE["status"] = "Gmail not connected"
        return 0
    first = not db.q("SELECT 1 FROM emails LIMIT 1")
    STATE["status"] = "checking"
    try:
        scan = _sent_scan()
    except Exception as e:
        config.log("mail: sent scan failed:", type(e).__name__)
        scan = {}
    pm = _people_emails()
    new = _list_new(first)[:15]
    for m in reversed(new):                               # oldest first
        try:
            process(m, scan, pm)
        except Exception as e:
            if type(e).__name__ == "Preempted":
                break                                     # the user is chatting: try again next time
            config.log("mail: one email failed:", type(e).__name__, e)
            db.run("INSERT OR IGNORE INTO emails(id, subject, ts, created, status) VALUES(?,?,?,?,'error')",
                   (m["id"], "", _ts(), _ts()))
    STATE.update(status="idle", last=_now().strftime("%I:%M %p").lstrip("0"), checked=STATE["checked"] + len(new))
    db.run("DELETE FROM emails WHERE created < ?", ((_now() - timedelta(days=90)).strftime("%Y-%m-%d %H:%M"),))
    return len(new)


# ---------------------------------------------------------------- tidy-up (suggested; archived only after Approve)
def find_clutter():
    from . import google
    r = google.api("GET", google.GMAIL + "/messages", {"q": "in:inbox category:promotions is:unread older_than:2d", "maxResults": 300})
    ids = [m["id"] for m in r.get("messages", [])]
    by = {}
    for mid in ids[:150]:
        try:
            full = google.api("GET", f"{google.GMAIL}/messages/{mid}", {"format": "metadata",
                                                                          "metadataHeaders": ["From", "List-Unsubscribe"]})
        except Exception:
            continue
        h = google._headers(full)
        name, addr = __import__("email.utils", fromlist=["parseaddr"]).parseaddr(h.get("from", ""))
        k = (addr or "").lower()
        e = by.setdefault(k, {"sender": name or addr, "email": k, "ids": [], "unsub": ""})
        e["ids"].append(mid)
        link = re.findall(r"<(https?://[^>]+)>", h.get("list-unsubscribe", ""))
        if link and not e["unsub"]:
            e["unsub"] = link[0]
    senders = sorted((x for x in by.values() if len(x["ids"]) >= 2), key=lambda x: -len(x["ids"]))[:15]
    plan = {"ts": _ts(), "senders": senders, "count": sum(len(x["ids"]) for x in senders)}
    db.kv_set("mail_tidy", plan)
    return plan


# ---------------------------------------------------------------- buttons
def act(action, where="app"):
    m = re.fullmatch(r"mail:(\w+):?([\w.@+-]*)", action or "")
    if not m:
        return False, "Unknown button."
    verb, arg = m.group(1), m.group(2)
    from . import notify
    if verb == "open":
        r = db.q("SELECT thread FROM emails WHERE id=?", (arg,), one=True)
        os.startfile(gmail_link(r["thread"] if r else None))
        return True, "Opened in Gmail."
    if verb == "page":                                    # open the Email page inside the Secretary
        from . import inbox, window
        inbox.OPEN_REQ.update(t=time.time(), page="email")
        window.open_app(config.APP_URL + "/#email")
        return True, ""
    if verb == "drafts":
        os.startfile(gmail_link(page="drafts"))
        return True, "Opened your Gmail drafts."
    if verb in ("save", "skip"):                          # the Save draft / Skip buttons on a draft_for_text card
        a = db.action(int(arg)) if arg.isdigit() else None
        if not a or a["kind"] != "gmail_draft":           # these buttons only ever approve a draft, never a send
            return False, "That draft is gone."
        from . import telegram
        ok, text = telegram.decide(int(arg), "approve" if verb == "save" else "cancel", where)
        notify.close_popup(f"dr{arg}")
        return ok, text
    if verb == "done":
        db.run("UPDATE emails SET status='done' WHERE id=?", (arg,))
        notify.close_popup(f"m{arg}")
        return True, "Marked done."
    if verb in ("up", "down"):
        r = db.q("SELECT sender_email FROM emails WHERE id=?", (arg,), one=True)
        if r and r["sender_email"]:
            fb = db.kv_get("mail_feedback") or {"yes": [], "not": []}
            yes, no = fb.setdefault("yes", []), fb.setdefault("not", [])
            a = r["sender_email"]
            for lst in (yes, no):
                if a in lst:
                    lst.remove(a)
            (yes if verb == "up" else no).append(a)
            db.kv_set("mail_feedback", fb)
            db.run("UPDATE emails SET thumb=? WHERE id=?", (verb, arg))
        if verb == "down":
            db.run("UPDATE emails SET status='done', urgent=0 WHERE id=?", (arg,))
            notify.close_popup(f"m{arg}")
        return True, "Thanks, I'll learn from that."
    if verb == "archive":                                 # Approve on the tidy-up card: archive (never delete)
        from . import google
        plan = db.kv_get("mail_tidy") or {}
        n = 0
        for s in plan.get("senders", []):
            for mid in s["ids"]:
                try:
                    with google.only("archive"):        # the user pressed Approve; the lock allows archiving only
                        google.modify_mail(mid, remove=["INBOX"])
                    n += 1
                except Exception:
                    pass
        db.kv_set("mail_tidy", {})
        return True, f"Archived {n} promos. They're still in All Mail if you need them."
    if verb == "unsub":
        plan = db.kv_get("mail_tidy") or {}
        s = next((x for x in plan.get("senders", []) if x["email"] == arg), None)
        if s and s["unsub"]:
            os.startfile(s["unsub"])                       # the sender's own unsubscribe page: the user confirms there
            return True, "Opened their unsubscribe page."
        return False, "No unsubscribe link for that sender. Use Gmail's Unsubscribe button."
    return False, "Unknown button."


def items(flt="all", limit=80):
    where = {"urgent": "urgent=1", "reply": "needs_reply=1", "drafted": "draft_id!=''", "open": "status IN ('new','alerted','drafted')"}.get(flt, "1=1")
    return db.q(f"SELECT id, thread, sender, sender_email, subject, ts, summary, category, urgent, why, needs_reply, status, "
                f"draft_id, thumb FROM emails WHERE status!='error' AND subject!='' AND {where} ORDER BY ts DESC LIMIT ?", (limit,))


def needs():
    return [{"kind": "email", "title": f"Urgent email from {r['sender']}", "text": r["subject"],
             "buttons": [{"label": "Open in Gmail", "action": f"mail:open:{r['id']}", "main": True},
                         {"label": "Done", "action": f"mail:done:{r['id']}"}]}
            for r in db.q("SELECT * FROM emails WHERE urgent=1 AND status='alerted' ORDER BY ts DESC LIMIT 6")]


def summary_text():
    day = _now().strftime("%Y-%m-%d")
    rows = db.q("SELECT * FROM emails WHERE ts>=? AND status!='error' AND subject!=''", (day,))
    real = [r for r in rows if r["category"] not in ("promo", "social", "newsletter")]
    urgent = [r for r in rows if r["urgent"] and r["status"] == "alerted"]
    drafted = [r for r in rows if r["draft_id"]]
    lines = [f"{len(rows)} emails today, {len(real)} that aren't promos."]
    if urgent:
        lines.append("Still waiting on you: " + "; ".join(f"{r['sender']}: {r['subject'][:50]}" for r in urgent[:5]))
    if drafted:
        lines.append(f"Drafts ready in Gmail: {len(drafted)} (" + ", ".join(r["sender"] for r in drafted[:5]) + ")")
    top = [r for r in real if not r["urgent"]][:4]
    if top:
        lines.append("Also: " + "; ".join(f"{r['sender']}: {r['summary'][:60]}" for r in top))
    return lines


def worker():
    from . import notify
    time.sleep(45)
    last = 0.0
    while True:
        try:
            s = settings()
            if s["on"] and time.time() - last >= s["minutes"] * 60:
                last = time.time()
                check()
            now = _now()
            day = now.strftime("%Y-%m-%d")
            if now.hour >= s["summary_hour"] and db.kv_get("mail_summary_day") != day and db.q("SELECT 1 FROM emails LIMIT 1"):
                db.kv_set("mail_summary_day", day)
                _say("msum", "Your email today", summary_text(),
                     [{"label": "Open Gmail", "action": "mail:drafts:0", "main": True}], "EMAIL · EVENING SUMMARY")
            if now.weekday() == 6 and now.hour >= 17 and db.kv_get("mail_tidy_day") != day:
                db.kv_set("mail_tidy_day", day)
                plan = find_clutter()
                if plan["count"] >= 10:
                    _say("mtidy", f"Tidy up: archive {plan['count']} unread promos?",
                         [f"From {len(plan['senders'])} senders you never open, like " +
                          ", ".join(x["sender"] for x in plan["senders"][:3]) + ". They stay in All Mail."],
                         [{"label": "Archive them", "action": "mail:archive:0", "main": True},
                          {"label": "See senders", "action": "mail:page:0"}], "EMAIL · TIDY UP")
        except Exception as e:
            STATE["status"] = "error"
            config.log("mail: worker error:", type(e).__name__, e)
        time.sleep(30)
