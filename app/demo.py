"""Demo mode (Orbitary.pyw --demo): the real app with made-up data, so anyone can look around before setting anything up.

It has its own folder (demo-data, started fresh each time) and port, no AI model, and no internet: every address except this
PC's own is refused. The Approve cards work, but they change the made-up calendar. Chat answers are written in advance and say so."""
import os
import time
import urllib.parse
import urllib.request
from datetime import timedelta

from . import config

NOTE = "\n\n(Demo: this answer was written in advance. With the AI downloaded, you'd get a real one.)"


class Off(OSError):
    pass


def reset():
    """Start fresh. Runs before the database is opened, and only ever touches demo-data."""
    assert config.DEMO and os.path.basename(config.DATA) == "demo-data"
    for name in ("secretary.db", "secretary.db-wal", "secretary.db-shm", "settings.json", "vault.bin"):
        try:
            os.remove(os.path.join(config.DATA, name))
        except FileNotFoundError:
            pass


def _no_internet():
    real = urllib.request.OpenerDirector.open

    def guarded(self, req, *a, **k):
        url = req if isinstance(req, str) else req.full_url
        if urllib.parse.urlsplit(url).hostname not in ("127.0.0.1", "localhost"):
            raise Off("The demo doesn't use the internet.")
        return real(self, req, *a, **k)
    urllib.request.OpenerDirector.open = guarded
    os.startfile = lambda *a, **k: None                       # no Gmail / Maps tabs either


def _day(n, h, m=0):
    d = config.now().replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(days=n)
    return d


def _label(s):
    return s.strftime("%a %b ") + str(s.day) + ", " + s.strftime("%I:%M %p").lstrip("0")


def _calendar():
    from . import google, planner
    h = config.now().hour
    soon = min(max(h + 1, 9), 22)
    timed = [(_day(0, 8), _day(0, 8, 50), "Biology lecture"), (_day(0, soon), _day(0, soon, 45), "Study group: chapter 6"),
             (_day(1, 10), _day(1, 11, 15), "Statistics lecture"), (_day(1, 14), _day(1, 15), "Office hours with Prof. Lindqvist"),
             (_day(2, 9), _day(2, 10), "Dentist"), (_day(2, 23), _day(2, 23, 30), "History essay due"),
             (_day(3, 18), _day(3, 20), "Robotics club demo night"), (_day(5, 13), _day(5, 14), "Lunch with Priya")]
    planner._cal.update(t=time.time() + 10**9, start=_day(-1, 0), end=_day(40, 0), timed=sorted(timed), all_day=[])

    def create(title, start, end=None, all_day=False, location="", description=""):
        planner._cal["timed"] = sorted(planner._cal["timed"] + [(start, end or start + timedelta(hours=1), title)])
        return {"title": title, "start": _label(start)}

    def refuse(*a, **k):
        raise Off("The demo has no real Google account.")
    planner.refresh_calendar = planner.forget_calendar = lambda: None
    google.create_event = create
    google.api = google.token = google.start_signin = refuse
    google.disconnect = lambda: None
    google.busy = lambda a, b: ([x for x in planner._cal["timed"] if x[1] > a and x[0] < b], [])
    google.status = lambda: {"connected": True, "email": "alex@example.com (demo)", "has_client": True, "signin": "idle", "detail": ""}


def _seed():
    from . import db, mail, people, spotter
    ts = lambda mins=0: (config.now() - timedelta(minutes=mins)).strftime("%Y-%m-%d %H:%M")
    times = [{"start": s.isoformat(), "end": (s + timedelta(minutes=45)).isoformat(), "label": _label(s),
              "short": s.strftime("%a ") + s.strftime("%I:%M %p").lstrip("0")} for s in (_day(2, 15, 30), _day(2, 17), _day(3, 16))]
    offer = ", ".join(t["short"] for t in times[:2]) + " or " + times[2]["short"]
    chat = {"app": "discord.exe", "title": "Discord"}
    spotter._save({"kind": "schedule_request", "title": "Go over the lab report", "with": "Maya Torres", "sure": True,
                   "quote": "are you free this week after 3 to go over the lab report?"}, chat,
                  {"times": times, "reply": f"Sure! I'm free {offer}. What works for you?"})
    s = _day(4, 18)
    a = db.add_action("calendar_add", {"title": "Career fair", "start": s.isoformat(), "end": (s + timedelta(hours=2)).isoformat(),
                                       "all_day": False, "location": "Student center", "description": ""}, "Add event: Career fair",
                      _label(s) + "\nStudent center")
    spotter._save({"kind": "event", "title": "Career fair", "sure": True, "date": s.strftime("%Y-%m-%d"),
                   "quote": "Career fair at 6 PM in the student center"}, {"app": "chrome.exe", "title": "Campus news"}, {"action": a["id"]})
    due = _day(1, 20)
    a = db.add_action("todo_add", {"text": "Send Priya the slides", "due": due.strftime("%a %b ") + str(due.day)}, "Add to-do: Send Priya the slides",
                      "Due tomorrow")
    spotter._save({"kind": "task", "title": "Send Priya the slides", "sure": True, "quote": "I'll send you the slides tomorrow"}, chat,
                  {"action": a["id"]})
    for text, n in (("Finish statistics problem set 7", 1), ("Book train tickets home", 4), ("Return library books", 6)):
        d = _day(n, 17)
        db.add_note("todo", text, due=d.strftime("%a %b ") + str(d.day))
    for i, (who, addr, subj, summ, cat, urgent, why, reply, status, ago) in enumerate((
            ("Prof. Lindqvist", "lindqvist@example.edu", "Room change for tomorrow", "Office hours move to room 214. Asks you to confirm.",
             "school", 1, "It's about tomorrow", 1, "alerted", 25),
            ("Priya Nair", "priya@example.com", "Lunch next week?", "Suggests the noodle place near campus.", "people", 0, "", 1, "new", 90),
            ("City Power", "billing@example.com", "Your December bill", "$48.20, due January 5.", "money", 0, "", 0, "new", 200),
            ("Robotics club", "robotics@example.edu", "Demo night schedule", "Doors open at 6. Your team is third.", "school", 0, "", 0, "new", 300))):
        db.run("INSERT INTO emails(id, thread, sender, sender_email, subject, ts, summary, category, urgent, why, needs_reply, status, created) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (f"demo{i}", f"demo{i}", who, addr, subj, ts(ago), summ, cat, urgent, why, reply, status, ts(ago)))
    mail.STATE.update(status="idle", last=ts(3), checked=4)
    for p in ({"name": "Maya Torres", "school": "Lab partner, Biology", "interests": ["climbing", "jazz"], "tags": ["class"]},
              {"name": "Jordan Lee", "org": "Northwind Robotics", "role": "Engineer", "met_where": "Career fair", "tags": ["career"],
               "facts": ["Offered to look at your resume"]},
              {"name": "Priya Nair", "location": "Lives near campus", "dates": ["Birthday: March 3"], "tags": ["friend"]}):
        people._create(p, "demo", followup=False)
    db.add_message("user", "What does my week look like?")
    db.add_message("assistant", _answer("week")[0], tools=["📅 Calendar"])


# ---------------------------------------------------------------- chat, without a model
def _answer(text):
    """(reply, tool labels, event to prepare or None)"""
    from . import db, planner
    t, now = text.lower(), config.now()
    if any(w in t for w in ("add ", "schedule ", "put ", "book ")):
        s = _day(3, 19)
        return ("I've prepared this event. Press Approve and it goes on the (made-up) calendar. Nothing changes until you do." + NOTE,
                ["📅 Calendar"], ("Dinner with Priya", s))
    if any(w in t for w in ("week", "calendar", "today", "tomorrow", "free")):
        rows = [x for x in planner._cal["timed"] if now <= x[0] < now + timedelta(days=7)]
        return "Here's what's coming up:\n" + "\n".join(f"- {_label(s)}: {title}" for s, _, title in rows) + NOTE, ["📅 Calendar"], None
    if any(w in t for w in ("mail", "inbox", "gmail")):
        rows = db.q("SELECT sender, subject, summary FROM emails ORDER BY urgent DESC, ts DESC LIMIT 4")
        return "Your latest emails:\n" + "\n".join(f"- {r['sender']}: {r['subject']}. {r['summary']}" for r in rows) + NOTE, ["📧 Gmail"], None
    if any(w in t for w in ("to-do", "todo", "due", "deadline")):
        return "On your list:\n" + "\n".join(f"- {n['text']} ({n['due']})" for n in db.notes("todo")) + NOTE, ["📝 To-dos"], None
    return ("This is the demo, so there's no AI behind the chat. Try \"What does my week look like?\", \"Any important email?\" or "
            "\"Add dinner with Priya on Friday\".", [], None)


def _handle(text, source="app", job=None):
    from . import agent, db
    job = job or agent.new_job(text, source)
    try:
        with agent._chat_lock:
            if text.strip().lower() in ("/new", "new conversation"):
                db.new_session()
                job["reply"] = "Started a fresh conversation."
                return job["reply"]
            if job.get("target"):
                job["pair"] = db.target_turn(job["target"])
                text = job["pair"][0]["text"] if job["mode"] == "retry" else text
            reply, labels, event = _answer(text)
            job["now"] = "Demo"
            for i in range(0, len(reply), 6):
                if job.get("stop"):
                    reply = job["partial"]
                    break
                job["partial"] += reply[i:i + 6]
                time.sleep(0.015)
            if event and not job.get("stop"):
                title, s = event
                a = db.add_action("calendar_add", {"title": title, "start": s.isoformat(), "end": (s + timedelta(hours=1, minutes=30)).isoformat(),
                                                   "all_day": False, "location": "", "description": ""}, f"Add event: {title}", _label(s))
                db.kv_set("chat_actions", (db.kv_get("chat_actions", []) or [])[-49:] + [a["id"]])
                job.setdefault("approvals", []).append(a["id"])
            job["saved"] = db.chat_commit(job, text, reply, labels)
            job["reply"] = reply
            return reply
    except Exception as e:
        config.log("demo chat failed:", type(e).__name__, e)
        job.update(failed=True, reply="Something went wrong in the demo. Restart it for a fresh copy.")
        return job["reply"]
    finally:
        job["done"], job["finished"] = True, time.time()


def start():
    """Swap the parts that need the internet or the AI, then fill in the made-up data. Call before the server starts."""
    _no_internet()
    from . import agent, llm

    def no_ai(*a, **k):
        raise RuntimeError("The demo has no AI.")
    llm.start, llm.stop, llm.chat, llm.healthy = (lambda: False), (lambda: None), no_ai, (lambda *a, **k: False)
    llm.STATE.update(status="ready", detail="Demo")
    agent.handle = _handle
    _calendar()
    _seed()
    config.log("demo: ready")
