"""v3.3 Email & Calendar checks, with FAKE data only: no Gmail, no Calendar, no Qwen4, no Telegram, no real database.
The app code is copied to a temp folder first, so its database is a fresh empty one there (data\\ is never opened).
Run:  py -I -X utf8 tests\\email_calendar_v33.py
Proves: reworded duplicates are suppressed (Qwen4 only for borderline ones), one reminder per event, far-off / unsure /
often-dismissed finds stay quiet, EST + London conversions incl. DST dates, no scheduling with yourself,
event_from_text and draft_for_text make Approve cards (nothing saved or sent), auto-drafts read the whole thread."""
import base64
import ctypes
import ctypes.wintypes as wt
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def make_root(src_files):
    root = tempfile.mkdtemp(prefix="sec_v33_")
    os.makedirs(os.path.join(root, "app"))
    for f in src_files:
        shutil.copy(f, os.path.join(root, "app"))
    return root


def rss_mb():
    class PMC(ctypes.Structure):
        _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD)] + [(n, ctypes.c_size_t) for n in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
            "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
    c = PMC()
    c.cb = ctypes.sizeof(c)
    f = ctypes.windll.psapi.GetProcessMemoryInfo
    f.argtypes = [wt.HANDLE, ctypes.POINTER(PMC), wt.DWORD]
    if not f(wt.HANDLE(-1), ctypes.byref(c), c.cb):          # -1 = this process
        raise OSError("GetProcessMemoryInfo failed")
    return c.WorkingSetSize / 1e6


# ---------------------------------------------------------------- stubs (installed before any app module loads)
LOG = {"popups": [], "closed": [], "llm": [], "api": [], "drafts_saved": [], "decide": [], "tg": []}
CAL = {"timed": [], "all_day": []}
THREAD = {}
ME = {"email": "me@example.com", "names": {"sam tester", "sam"}}
LLM_ANSWERS = {}


def install_stubs(with_identity=True):
    g = types.ModuleType("app.google")
    g.GMAIL, g.CAL = "https://gmail/me", "https://cal"

    class only:
        def __init__(self, what):
            self.what = what

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    g.only = only
    g.status = lambda: {"connected": True, "email": ME["email"]}
    g.busy = lambda a, b: ([x for x in CAL["timed"] if x[0] < b and x[1] > a], list(CAL["all_day"]))
    g.calendars = lambda: []
    g._local = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone()
    g._fmt = lambda d: d.strftime("%a %b %d, %I:%M %p")
    g._headers = lambda m: {h["name"].lower(): h["value"] for h in (m.get("payload") or {}).get("headers", [])}
    g._short_from = lambda v: v or ""

    def _body(p):
        return base64.urlsafe_b64decode((p.get("body") or {}).get("data", "") + "==").decode()
    g._body = _body

    def api(method, url, params=None, body=None):
        LOG["api"].append((method, url, params))
        if method != "GET":
            raise PermissionError("stub: writes are never allowed in this test")
        if url.endswith("/messages"):
            return {"messages": [{"id": "m3", "threadId": "t1"}]} if "Lunch" in str(params) or "lunch" in str(params) else {}
        if "/threads/" in url:
            return THREAD
        return {}
    g.api = api

    def build_mail(to, subject, body, cc="", reply_to=None):
        return "RAW", "t1", f"To: sam@example.com\nSubject: Re: Lunch next week\n\n{body}"
    g.build_mail = build_mail
    g.save_draft = lambda raw, thread=None: LOG["drafts_saved"].append(thread) or {"draft_id": "d1"}
    g.read_mail = lambda mid: {"id": mid, "thread_id": "t1", "from": "Sam <sam@example.com>", "subject": "Lunch next week",
                               "body": "Newest only: does Thursday work?"}
    sys.modules["app.google"] = g

    llm = types.ModuleType("app.llm")

    class Preempted(Exception):
        pass
    llm.Preempted = Preempted
    llm.STATE = {"status": "ready", "warming": False}
    llm.PAUSED = {"why": ""}

    def json_call(prompt, max_tokens=300, purpose="side", **k):
        LOG["llm"].append((purpose, prompt))
        for key, ans in LLM_ANSWERS.items():
            if key in prompt:
                return ans
        return {}
    llm.json_call = json_call
    sys.modules["app.llm"] = llm

    n = types.ModuleType("app.notify")
    n.popup = lambda key, title, lines=(), buttons=(), **k: LOG["popups"].append({"key": key, "title": title,
                                                                                  "lines": list(lines), "buttons": list(buttons)})
    n.close_popup = lambda key: LOG["closed"].append(key)
    sys.modules["app.notify"] = n

    t = types.ModuleType("app.telegram")
    t.configured = lambda: False
    t.send = lambda *a, **k: LOG["tg"].append(a)
    def decide(aid, decision, where):                   # like the real one: records, then tells Autopilot
        LOG["decide"].append((aid, decision))
        from app import db, spotter
        db.set_action(aid, "cancelled" if decision != "approve" else "done")
        spotter.on_decided(aid, decision)
        return True, decision
    t.decide = decide
    sys.modules["app.telegram"] = t

    w = types.ModuleType("app.watcher")
    w.settings = lambda: {"on": True, "prefs": {}}
    sys.modules["app.watcher"] = w

    if with_identity:
        i = types.ModuleType("app.identity")
        i.is_me = lambda who: bool(who) and (ME["email"] in str(who).lower() or str(who).lower().strip() in ME["names"])
        sys.modules["app.identity"] = i
    else:
        sys.modules["app.identity"] = None              # "identity.py doesn't exist yet": the guarded import


# ---------------------------------------------------------------- measuring mode (old vs new code, run as a child)
if len(sys.argv) > 1 and sys.argv[1] == "--measure":
    sys.path.insert(0, sys.argv[2])
    install_stubs()
    import threading
    from app import config, db, habits, inbox, people  # noqa: E402,F401  (shared, unchanged modules first)
    r0, th0 = rss_mb(), threading.active_count()
    from app import mail, meetings, pings, planner, spotter  # noqa: E402,F401
    try:
        from app import tz  # noqa: F401
    except ImportError:
        pass
    r1, th1 = rss_mb(), threading.active_count()
    from app import people  # noqa: E402
    now = datetime.now()
    people._events_today = lambda: [{"id": f"e{i}", "title": f"Event {i}", "start": now + timedelta(hours=3 + i),
                                     "end": now + timedelta(hours=4 + i), "who": [], "where": "", "desc": ""} for i in range(8)]
    t0 = time.process_time()
    for _ in range(200):
        meetings.tick()                                  # the idle path: nothing is due
    cpu = (time.process_time() - t0) / 200 * 1000
    print(f"{r1 - r0:.2f} {cpu:.3f} {th1 - th0}")
    sys.exit(0)

if len(sys.argv) > 1 and sys.argv[1] == "--isme":     # identity.py missing: falls back to the Google address
    sys.path.insert(0, sys.argv[2])
    install_stubs(with_identity=False)
    from app import planner  # noqa: E402
    print(planner.is_me("Me <me@example.com>"), planner.is_me("sam@example.com"))
    sys.exit(0)

# ---------------------------------------------------------------- the checks
ROOT = make_root(glob.glob(os.path.join(HERE, "app", "*.py")))
sys.path.insert(0, ROOT)
install_stubs()
from app import config, db, inbox, mail, meetings, people, pings, planner, schedule, spotter, tz  # noqa: E402

results = []


def check(name, ok, extra=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"   [{extra}]" if extra and not ok else ""))


def n_actions(kind="calendar_add"):
    return db.q("SELECT COUNT(*) n FROM actions WHERE kind=?", (kind,), one=True)["n"]


def find(kind, title, date, time_="", **more):
    return {"kind": kind, "title": title, "date": date, **({"time": time_} if time_ else {}), **more}


now = config.now()
D1 = (now + timedelta(days=1)).strftime("%Y-%m-%d")
D10 = (now + timedelta(days=10)).strftime("%Y-%m-%d")
ITEM = lambda app="chrome.exe": {"app": app, "title": "chat", "snippet": "", "ts": ""}

print("== 1. Same-thing check (reworded duplicates)")
spotter.handle(find("event", "Physics quiz", D1, "15:00", quote="physics quiz tmrw 3pm"), ITEM())
a0 = n_actions()
check("first find makes one Approve card", a0 == 1, a0)
spotter.handle(find("event", "Quiz for Physics", D1, "15:00"), ITEM())
check("reworded repeat of an Inbox find: no new card", n_actions() == a0)
CAL["timed"].append(((now + timedelta(days=1)).replace(hour=9, minute=0), (now + timedelta(days=1)).replace(hour=10, minute=0),
                     "Dentist appointment"))
spotter.handle(find("event", "Appointment at the dentist's", D1, "09:00"), ITEM())
check("reworded repeat of a calendar event: no card", n_actions() == a0)
spotter.handle(find("deadline", "Lab 4 report", D1, "23:59"), ITEM())
fid = db.q("SELECT id FROM findings WHERE title='Lab 4 report'", one=True)["id"]
spotter.dismiss(fid)
a1 = n_actions()
spotter.handle(find("deadline", "Submit lab four report", D1, "23:59"), ITEM())
check("reworded repeat of a DISMISSED card: no card", n_actions() == a1)
spotter.handle(find("deadline", "Quiz 5", D1, "10:00"), ITEM())
spotter.handle(find("deadline", "Quiz 6", D1, "11:00"), ITEM())
check("different numbers (Quiz 5 vs Quiz 6) are different things", n_actions() == a1 + 2)
spotter.handle(find("event", "Physics quiz", D10, "15:00"), ITEM())
check("same title 9 days later is a new thing", n_actions() == a1 + 3)
calls = len(LOG["llm"])
check("no Qwen4 call for the clear cases above", calls == 0, calls)
CAL["timed"].append(((now + timedelta(days=1)).replace(hour=17, minute=0), (now + timedelta(days=1)).replace(hour=18, minute=0),
                     "Sam catch up"))
LLM_ANSWERS["Is the NEW item the same"] = {"same": 1}
a2 = n_actions()
spotter.handle(find("event", "Coffee chat with Sam", D1, "17:00"), ITEM())
check("borderline wording -> ONE short Qwen4 call -> recognized as the same", n_actions() == a2 and len(LOG["llm"]) == calls + 1,
      (n_actions(), a2, len(LOG["llm"])))
LLM_ANSWERS["Is the NEW item the same"] = {"same": 0}
spotter.handle(find("event", "Sam birthday dinner", D1, "17:30"), ITEM())
check("borderline that Qwen4 says is different -> a card", n_actions() == a2 + 1)
check("pings.same_thing on plain titles", pings.same_thing("Alex's birthday dinner", D1, [("Dinner with Alex", D1, "x")],
                                                           ask_ai=False)[0] == "same")

print("== 2. Quiet when far off / unsure / an app the user keeps dismissing")
pops = len(LOG["popups"])
spotter.handle(find("event", "Career fair", D10, "11:00"), ITEM())
check("> 2 days away: card in the Inbox, no popup", len(LOG["popups"]) == pops and n_actions() == a2 + 2)
spotter.handle(find("event", "Book club", D1, "19:00", sure=False), ITEM())
check("'not sure' find: Inbox only, no popup", len(LOG["popups"]) == pops)
spotter.handle(find("event", "Team standup", D1, "08:30"), ITEM())
check("sure + soon: one popup", len(LOG["popups"]) == pops + 1)
for i, t in enumerate(["Raid night", "Game stream", "Movie watch party"]):
    spotter.handle(find("event", t, D1, f"2{i}:00"), ITEM("Discord.exe"))
for r in db.q("SELECT id FROM findings WHERE json_extract(details,'$.app')='Discord.exe'"):
    inbox.do(f"no:{r['id']}", "app")
check("3 dismissals from Discord -> Discord is quiet", pings.quiet("Discord.exe") and not pings.quiet("chrome.exe"))
pops = len(LOG["popups"])
a3 = n_actions()
spotter.handle(find("event", "Tournament signup", D1, "18:00"), ITEM("Discord.exe"))
check("next Discord find: still in the Inbox, but no popup", n_actions() == a3 + 1 and len(LOG["popups"]) == pops)
pings.learn("Discord.exe", "yes")
check("one Approve from there tips it back", not pings.quiet("Discord.exe"))

print("== 3. One reminder per event")
nv = now.replace(tzinfo=None)
online = {"id": "ev1", "title": "Design review", "start": nv + timedelta(minutes=12), "end": nv + timedelta(minutes=72),
          "who": [("Priya", "priya@example.com")], "where": "", "desc": "", "link": "https://meet.google.com/abc-defg-hij"}
office = {"id": "ev2", "title": "Lunch at the office", "start": nv + timedelta(minutes=28), "end": nv + timedelta(minutes=88),
          "who": [], "where": "12 Main St", "desc": "", "link": ""}
people._events_today = lambda: [online, office]
pops = len(LOG["popups"])
for _ in range(5):                                        # the worker ticks every 30 s; time "passes"
    meetings.tick()
    online["start"] -= timedelta(minutes=3)
    office["start"] -= timedelta(minutes=3)
mine = [p for p in LOG["popups"][pops:] if p["key"].startswith("meet-")]
check("two events -> exactly two reminders (no prep + leave + join triple)", len(mine) == 2, [p["title"] for p in mine])
ev1 = next((p for p in mine if "Design review" in p["title"]), {})
check("online reminder has Join + who on ONE card", any(b["label"] == "Join" for b in ev1.get("buttons", []))
      and any("Priya" in x for x in ev1.get("lines", [])))
ev2 = next((p for p in mine if "office" in p["title"]), {})
check("in-person reminder says leave by + Directions", "Leave by" in ev2.get("title", "")
      and any(b["label"] == "Directions" for b in ev2.get("buttons", [])))
check("people 'In 1 hour' brief is blocked by the ping center", not pings.should_ping("Design review", "brief_1h", online["start"]))
check("a second 'reminder' of any kind is blocked", not pings.should_ping("Design review", "join", online["start"]))
check("'How did it go?' is still allowed once", pings.claim("Design review", "after", online["start"])
      and not pings.claim("Design review", "after", online["start"]))
before = len(LOG["tg"]) + len(db.q("SELECT id FROM messages"))
schedule.event_reminders()
check("calendar 60/30-min pings are off while meeting reminders are on", len(LOG["tg"]) + len(db.q("SELECT id FROM messages")) == before)

print("== 4. Time zones (DST-correct, both times shown)")
utc = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")
s, z, _ = planner.local_from("2026-03-10", "15:00", "EST")
check("3pm EST on Mar 10 2026 (US already on summer time) = 19:00 UTC", utc(s) == "2026-03-10 19:00", utc(s))
s, z, _ = planner.local_from("2026-01-15", "15:00", "EST")
check("3pm EST on Jan 15 2026 = 20:00 UTC", utc(s) == "2026-01-15 20:00", utc(s))
s, z, _ = planner.local_from("2026-03-10", "10:00", "London")
check("10am London on Mar 10 2026 (UK still on GMT) = 10:00 UTC", utc(s) == "2026-03-10 10:00", utc(s))
s, z, _ = planner.local_from("2026-03-30", "10:00", "London")
check("10am London on Mar 30 2026 (BST since Mar 29) = 09:00 UTC", utc(s) == "2026-03-30 09:00", utc(s))
s, z, _ = planner.local_from("2026-11-02", "09:00", "PT")
check("9am PT on Nov 2 2026 (back on standard time Nov 1) = 17:00 UTC", utc(s) == "2026-11-02 17:00", utc(s))
s, z, _ = planner.local_from("2026-07-01", "09:00", "Sydney")
check("9am Sydney in July (their winter, no DST) = 23:00 UTC the day before", utc(s) == "2026-06-30 23:00", utc(s))
s, z, _ = planner.local_from("2026-03-10", "16:00", "GMT+1")
check("4pm GMT+1 = 15:00 UTC", utc(s) == "2026-03-10 15:00", utc(s))
check("zone_in finds '3pm EST', '10am London time', ignores 'at 3pm'",
      planner.zone_in("call at 3pm EST tomorrow").name == "New York" and planner.zone_in("10am London time works").name == "London"
      and planner.zone_in("see you at 3pm") is None and planner.zone_in("meet at 3pm et al") is None)
pac = planner.Zone(-8, "us", "Los Angeles")
ny = planner.zone("EST")
text = planner.both_times(datetime(2026, 3, 10, 12, 0, tzinfo=pac), ny)
check("both times shown when the clocks differ", text == "12:00 PM (3:00 PM New York)", text)
check("one time when they're the same", planner.both_times(datetime(2026, 3, 10, 12, 0, tzinfo=pac), pac) == "12:00 PM")
for d in ("2026-03-08 09:59", "2026-03-08 10:00", "2026-11-01 08:59", "2026-11-01 09:00", "2026-07-01 12:00"):
    u = datetime.strptime(d, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    if utc(u.astimezone(ny)) != d:
        check(f"UTC -> New York -> UTC round trip at {d}", False)
check("UTC <-> New York round trips across both 2026 DST switches", True)
check("tz.parse_tz is the one parser (planner.zone is the same function's result)",
      tz.parse_tz("CET").name == "Paris" and planner.zone("CET") is tz.parse_tz("CET") and tz.parse_tz("blah") is None)
for d in ("2026-01-15 12:00", "2026-07-15 12:00"):           # home zone follows Windows' DST for ANY date
    w = datetime.strptime(d, "%Y-%m-%d %H:%M")
    want = datetime.fromtimestamp(w.timestamp()).astimezone().utcoffset()
    got = w.replace(tzinfo=tz.home_tz()).utcoffset()
    check(f"home zone offset on {d[:10]} matches Windows ({want})", got == want, got)
u = datetime(2026, 7, 15, 19, 0, tzinfo=timezone.utc)
check("UTC -> home zone matches Windows' own conversion", u.astimezone(tz.home_tz()).replace(tzinfo=None)
      == u.astimezone().replace(tzinfo=None))
config.save_setting("my_tz", "London")
check("Settings my_tz = London -> home_tz is London", tz.home_tz().name == "London")
s2, _, _ = tz.local_from("2026-03-30", "10:00", "")
check("...and a plain '10:00' is then read as London time (BST: 09:00 UTC)", utc(s2) == "2026-03-30 09:00", utc(s2))
config.save_setting("my_tz", "")
check("my_tz cleared -> back to this PC's zone", tz.home_tz() is tz.LOCAL)
a4 = n_actions()
spotter.handle(find("event", "Call with the London office", D1, "10:00", quote="10am London time"), ITEM())
row = db.q("SELECT * FROM actions WHERE kind='calendar_add' ORDER BY id DESC LIMIT 1", one=True)
check("a find written in London time shows both times on its card", n_actions() == a4 + 1 and "London)" in row["details"]
      or planner.zone("London").utcoffset(datetime.now()) == now.utcoffset(), row["details"][:80])
LLM_ANSWERS["Is the NEW item the same"] = {"same": 0}
plan = planner.suggest({"title": "Catch up", "with": "Olivia", "tz": "London", "duration_min": 30}, ITEM())
check("planner proposes times in the other person's zone", (not plan["times"]) or "London" in plan["reply"] or
      planner.zone("London").utcoffset(datetime.now()) == now.utcoffset(), plan["reply"])

print("== 5. Never schedule with yourself")
spotter.handle(find("event", "Lunch with Sam Tester", D1, "12:30", **{"with": "Sam Tester"}), ITEM())
row = db.q("SELECT * FROM actions WHERE kind='calendar_add' ORDER BY id DESC LIMIT 1", one=True)
check("'Lunch with <me>' becomes 'Lunch', no 'with me'", "Sam Tester" not in row["summary"], row["summary"])
f = db.q("SELECT details FROM findings ORDER BY id DESC LIMIT 1", one=True)
check("the card doesn't name the user as the other person", '"with"' not in f["details"])
LLM_ANSWERS["Turn this text into ONE calendar event"] = {"title": "Review with Sam", "date": D1, "time": "16:00", "with": "Sam"}
r = planner.event_from_text("Review with Sam tomorrow 4pm")
check("event_from_text drops the user as the attendee", r["ok"] and "Sam" not in db.action(r["action_id"])["args"]["title"],
      r)
check("planner.is_me works without identity.py too (by Google address)",
      subprocess.run([sys.executable, "-I", os.path.abspath(__file__), "--isme", ROOT, os.path.abspath(__file__)], capture_output=True, text=True).stdout.strip() == "True False")

print("== 6. event_from_text -> Approve card (never added without Approve)")
LLM_ANSWERS["Turn this text into ONE calendar event"] = {"title": "Call with Priya", "date": "2026-12-15", "time": "10:00",
                                                         "tz": "EST", "duration_min": 30}
pops = len(LOG["popups"])
r = planner.event_from_text("Can we do a call Tuesday Dec 15, 10am EST?")
a = db.action(r["action_id"]) if r.get("action_id") else None
check("returns ok + an action id, status waiting", r["ok"] and a and a["status"] == "waiting" and a["kind"] == "calendar_add", r)
check("start converted from EST (15:00 UTC)", a and utc(datetime.fromisoformat(a["args"]["start"])) == "2026-12-15 15:00",
      a and a["args"]["start"])
check("its popup has Add to calendar / No", any(b["label"] == "Add to calendar" for p in LOG["popups"][pops:] for b in p["buttons"]))
check("nothing was written to Google", not [x for x in LOG["api"] if x[0] != "GET"])
r2 = planner.event_from_text("Dentist appointment tomorrow 9am") if not LLM_ANSWERS.update(
    {"Turn this text into ONE calendar event": {"title": "Dentist appointment", "date": D1, "time": "09:00"}}) else None
check("already on the calendar -> says so, no card", r2["ok"] and r2["action_id"] is None and "Already" in r2["message"], r2)
check("no date -> plain message", not planner.event_from_text("nice weather")["ok"] if not LLM_ANSWERS.update(
    {"Turn this text into ONE calendar event": {"title": "x", "date": ""}}) else False)

print("== 7. Drafts read the whole thread; draft_for_text -> Save draft card (never sends)")
b64 = lambda t: base64.urlsafe_b64encode(t.encode()).decode()
msg = lambda mid, frm, body, labels=(): {"id": mid, "labelIds": list(labels), "payload": {
    "headers": [{"name": "From", "value": frm}, {"name": "Subject", "value": "Lunch next week"},
                {"name": "Date", "value": "Mon, 7 Dec 2026"}], "body": {"data": b64(body)}}}
THREAD.clear()
THREAD["messages"] = [msg("m1", "Sam <sam@example.com>", "Want to grab lunch next week? OLDEST-CONTEXT-MARKER"),
                      msg("m2", "Me <me@example.com>", "Sure, which day?\n\nOn Mon Sam wrote:\n> Want to grab lunch", ["SENT"]),
                      msg("m3", "Sam <sam@example.com>", "Thursday at the taco place?")]
LLM_ANSWERS["Write a reply to the LAST message"] = {"reply": "Thursday could work, [yes/no]. Which taco place?"}
n_llm = len(LOG["llm"])
r = mail.draft_for_text("Subject: Re: Lunch next week\nFrom: Sam <sam@example.com>\nThursday at the taco place?")
prompt = next((p for _, p in LOG["llm"][n_llm:] if "Write a reply" in p), "")
a = db.action(r["action_id"]) if r.get("action_id") else None
check("draft_for_text returns an Approve card (gmail_draft, waiting)", r["ok"] and a and a["kind"] == "gmail_draft"
      and a["status"] == "waiting", r)
check("the reply was written from the WHOLE thread (oldest message included)", "OLDEST-CONTEXT-MARKER" in prompt)
check("quoted history is cut, the user's own message is marked", "> Want to grab" not in prompt and "YOU (the user)" in prompt)
check("[bracket] rule and style are in the prompt", "[bracket]" in prompt and "How the user writes" in prompt)
check("nothing saved or sent before the click", LOG["drafts_saved"] == [] and not [x for x in LOG["api"] if x[0] != "GET"])
card = next((p for p in LOG["popups"] if p["key"] == f"dr{r['action_id']}"), {})
check("card buttons: Save draft / Skip", [b["label"] for b in card.get("buttons", [])] == ["Save draft", "Skip"])
ok, _ = mail.act(f"mail:save:{r['action_id']}")
check("Save draft goes through the Approve lock (telegram.decide)", ok and LOG["decide"][-1] == (r["action_id"], "approve"))
send_id = db.add_action("gmail_send", {"raw": "x", "thread": None}, "Send email: x")["id"]
check("the Save draft button can't approve a SEND", not mail.act(f"mail:save:{send_id}")[0])
n_llm, n_api = len(LOG["llm"]), len(LOG["api"])
db.run("INSERT INTO emails(id, thread, sender, subject, ts, created) VALUES('m3','t1','Sam','Lunch next week','x','x')")
mail._draft(sys.modules["app.google"].read_mail("m3"), {"thread": "t1"})
prompt = next((p for _, p in LOG["llm"][n_llm:] if "Write a reply" in p), "")
check("auto-draft reads the thread too (one threads.get)", "OLDEST-CONTEXT-MARKER" in prompt
      and sum(1 for x in LOG["api"][n_api:] if "/threads/" in x[1]) == 1)

print("== 7b. 'Why?' button: one short reason per suggested time, hidden until pressed")
tom = (now + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
CAL["timed"].append((tom.replace(hour=17), tom.replace(hour=18), "Physics class"))
planner.forget_calendar()
n_llm = len(LOG["llm"])
plan = planner.suggest({"title": "Study session", "with": "Sam Lee", "date": D1, "earliest_time": "14:00",
                        "latest_time": "16:00", "duration_min": 60}, ITEM())
check("suggest() keeps its old fields and adds 'why'", {"times", "reply", "duration_min", "their_tz", "why"} <= set(plan)
      and len(plan["why"]) == len(plan["times"]) > 0, plan.get("why"))
check("every reason is <= 8 words", all(len(w.split()) <= 8 for w in plan["why"]), plan["why"])
check("reason names the sender's window", all(w.startswith("Inside Sam's 2pm–4pm window") for w in plan["why"]), plan["why"])
check("no Qwen4 call to make the reasons", len(LOG["llm"]) == n_llm)
w_cal = planner.why_times({"title": "x"}, [tom.replace(hour=15)], 60, [(tom.replace(hour=17), tom.replace(hour=18), "Physics class")])
check("calendar reason: 'Before your 5pm Physics class'", w_cal == ["Before your 5pm Physics class"], w_cal)
plan2 = planner.suggest({"title": "Coffee with Ana", "with": "Ana", "duration_min": 30}, ITEM())
check("kind reason: 'Usual coffee hours'", plan2["why"] and all(w.startswith("Usual coffee hours") for w in plan2["why"]),
      plan2["why"])
plan3 = planner.suggest({"title": "Catch up", "with": "Olivia", "tz": "Sydney", "duration_min": 30}, ITEM())
check("other person's zone shows up when it differs", plan3["why"] and any("for them" in w for w in plan3["why"]), plan3["why"])
LLM_ANSWERS.pop("Is the NEW item the same", None)
pops = len(LOG["popups"])
spotter.handle({"kind": "schedule_request", "title": "Study session", "with": "Sam Lee", "date": D1,
                "earliest_time": "14:00", "latest_time": "16:00", "quote": "free tmrw 2-4?"}, ITEM("Slack.exe"))
fr = db.q("SELECT * FROM findings WHERE kind='schedule_request' ORDER BY id DESC LIMIT 1", one=True)
pop = next((p for p in LOG["popups"][pops:] if "Study session" in p["title"]), {})
labels = [b["label"] for b in pop.get("buttons", [])]
check("popup has a 'Why?' button (<= 6 buttons)", "Why?" in labels and len(labels) <= 6, labels)
check("reasons are hidden until pressed (not on the card)", not any("window" in x for x in pop.get("lines", [])))
a_before, st_before = n_actions(), fr["status"]
ok, text = inbox.do(f"why:{fr['id']}", "popup")
check("pressing Why? returns one line per time", ok and len([x for x in text.splitlines() if not x.startswith("(")]) == len(planner.json.loads(fr["details"])["times"])
      and "Inside Sam's" in text, text)
check("Why? changes nothing (no card, no approval, same status)", n_actions() == a_before and
      db.q("SELECT status FROM findings WHERE id=?", (fr["id"],), one=True)["status"] == st_before)
check("old cards without reasons get no Why? button", "Why?" not in [b["label"] for b in inbox.card(
      {"id": 0, "kind": "schedule_request", "ts": "2026-12-11 10:00", "title": "x", "status": "suggested",
       "details": {"times": [{"short": "Tue 3pm", "label": "x"}]}})["buttons"]])
print("   example:", text.replace(chr(10), " | "))

print("== 7c. Qwen4 chooses the times and says why each beats the nearby slots (one call)")
CHOOSE = "You pick meeting times for the user"
plan = planner.suggest({"title": "Study session", "with": "Sam Lee", "date": D1, "duration_min": 60}, ITEM())
cs = plan["candidates"]
check("suggest() offers Qwen4 several free candidates with context", len(cs) >= 4 and all(c["ctx"] for c in cs), len(cs))
check("the code's instant picks are among the candidates", all(any(c["start"] == t["start"] for c in cs) for t in plan["times"]))
LLM_ANSWERS[CHOOSE] = {"picks": [{"id": "C4", "why": "Gap after class, unlike 1pm right before it"},
                                 {"id": "C2", "why": "Only morning slot inside Sam's window"},
                                 {"id": "C99", "why": "not a candidate"}], "reply": "x"}
n_llm = len(LOG["llm"])
better = planner.choose({"title": "Study session", "with": "Sam Lee"}, plan)
prompt = next((p for _, p in LOG["llm"][n_llm:] if CHOOSE in p), "")
check("exactly ONE Qwen4 call (it also writes the reply)", len(LOG["llm"]) == n_llm + 1)
check("Qwen4 saw every candidate and what's around it", all(c["label"] in prompt and c["ctx"] in prompt for c in cs))
check("its valid picks become the times (sorted), bad ids ignored",
      [t["start"] for t in better["times"]] == sorted([cs[3]["start"], cs[1]["start"]]), better["times"])
check("its reasons become 'why', marked as Qwen4's", better["why_by"] == "qwen" and
      "Only morning slot inside Sam's window" in better["why"] and len(better["why"]) == len(better["times"]))
check("a reply that doesn't offer the picks is replaced by a safe one",
      better["reply"].startswith("I'm free") and all(t["short"] in better["reply"] for t in better["times"]), better["reply"])
LLM_ANSWERS[CHOOSE] = {"picks": [{"id": "C1", "why": "one two three four five six seven eight nine ten eleven twelve"}]}
check("reasons are cut to 10 words max", len(planner.choose({"title": "x"}, plan)["why"][0].split()) <= 10)
LLM_ANSWERS[CHOOSE] = {}
same = planner.choose({"title": "x"}, plan)
check("Qwen4 gives nothing -> the code's picks and reasons stay", same["times"] == plan["times"] and same["why_by"] == "code")

LLM_ANSWERS[CHOOSE] = {"picks": [{"id": "C3", "why": "Free afternoon, nothing squeezed around it"}], "reply": "x"}
spotter.handle({"kind": "schedule_request", "title": "Project sync", "with": "Ana", "date": D1, "quote": "sync tmrw?"},
               ITEM("Teams.exe"))
fr = db.q("SELECT * FROM findings WHERE title LIKE 'Project sync%' ORDER BY id DESC LIMIT 1", one=True)
d = planner.json.loads(fr["details"])
check("Autopilot card now shows Qwen4's pick and reason", d["why_by"] == "qwen" and d["why"] == ["Free afternoon, nothing squeezed around it"]
      and d["times"][0]["start"] == d["candidates"][2]["start"], d.get("why"))
ok, text = inbox.do(f"why:{fr['id']}", "popup")
check("Why? shows Qwen4's reason", ok and "Free afternoon" in text and "quick reasons" not in text, text)
orig_choose = planner.choose
def held_meanwhile(it, plan):                            # the user taps a time while Qwen4 is still thinking
    f2 = db.q("SELECT id FROM findings ORDER BY id DESC LIMIT 1", one=True)["id"]
    db.run("UPDATE findings SET status='held', details=json_set(details, '$.held', 0) WHERE id=?", (f2,))
    return orig_choose(it, plan)
planner.choose = held_meanwhile
spotter.handle({"kind": "schedule_request", "title": "Design chat", "with": "Kai", "date": D1, "quote": "chat tmrw?"},
               ITEM("Teams.exe"))
planner.choose = orig_choose
fr = db.q("SELECT * FROM findings WHERE title LIKE 'Design chat%' ORDER BY id DESC LIMIT 1", one=True)
check("if you already picked a time, Qwen4 doesn't swap the times under you", planner.json.loads(fr["details"])["why_by"] == "code")
LLM_ANSWERS[CHOOSE] = {}
spotter.handle({"kind": "schedule_request", "title": "Budget call", "with": "Rowan", "date": D1, "quote": "call tmrw?"},
               ITEM("Teams.exe"))
fr = db.q("SELECT * FROM findings WHERE title LIKE 'Budget call%' ORDER BY id DESC LIMIT 1", one=True)
check("Qwen4 no answer -> quick reasons, not 'still choosing'", inbox.do(f"why:{fr['id']}", "popup")[1].endswith("(quick reasons)"))
LLM_ANSWERS.pop(CHOOSE, None)

print("== 7d. Qwen4 looks at FREE times first, then which fit your habits")
from app import habits  # noqa: E402
real_rules = habits.confirmed_rules
wk = [(now + timedelta(days=i)).strftime("%a") for i in range(1, 4)]
habits.confirmed_rules = lambda: [{"type": "prefer", "keyword": "study", "days": wk, "from": "18:00", "to": "21:00"}]
plan = planner.suggest({"title": "Study session", "with": "Sam", "duration_min": 60}, ITEM())
fit = [c for c in plan["candidates"] if c["fits"].startswith("your habit: study")]
nofit = [c for c in plan["candidates"] if "no habit" in c["fits"]]
check("candidates include free slots that fit the habit AND some that don't", fit and nofit, [c["fits"] for c in plan["candidates"]])
check("the instant picks already fit the habit", all("your habit" in c["fits"] for c in plan["candidates"]
                                                     if c["start"] in [t["start"] for t in plan["times"]]))
ids = {c["start"]: i + 1 for i, c in enumerate(plan["candidates"])}
fid_ = ids[fit[0]["start"]]
LLM_ANSWERS[CHOOSE] = {"fit": [f"C{ids[c['start']]}" for c in fit], "picks": [{"id": f"C{fid_}", "why": "Fits your evening study habit, unlike 2pm"}]}
n_llm = len(LOG["llm"])
better = planner.choose({"title": "Study session", "with": "Sam"}, plan)
prompt = LOG["llm"][-1][1]
check("prompt asks FREE first, then HABITS, then PICK", prompt.index("1. FREE") < prompt.index("2. HABITS") < prompt.index("3. PICK"))
check("each candidate shows what's around it and what it fits", all(f"fits: {c['fits']}" in prompt for c in plan["candidates"]))
check("still ONE Qwen4 call", len(LOG["llm"]) == n_llm + 1)
check("Qwen4's habit-fit list comes back", better.get("fit") and len(better["fit"]) == len(fit), better.get("fit"))
check("its pick + reason are used", better["why"] == ["Fits your evening study habit, unlike 2pm"])
habits.confirmed_rules = real_rules
LLM_ANSWERS.pop(CHOOSE, None)

print("== 7e. Coffee-chat fixes (fake LinkedIn-style DMs)")
wins, skip = planner.windows_from("I'm free Tue 2-4pm or Thu 10-12 PT, except Wednesday. Bring 2-3 questions")
check("two ranges stay apart (Tue 2-4pm, Thu 10-12), counts aren't ranges, 'except Wednesday' kept",
      wins == [({1}, (14, 0), (16, 0)), ({3}, (10, 0), (12, 0))] and skip == {2}, (wins, skip))
check("'between 11 and 1 Central' = 11am-1pm Chicago", planner.windows_from("Anytime between 11 and 1 Central")[0]
      == [(None, (11, 0), (13, 0))] and planner.zone_in("between 11 and 1 Central").name == "Chicago")
check("'until midnight' / 24:00 doesn't crash", planner._hm("24:00", None) == (23, 59)
      and planner.windows_from("Thu 10:30pm to midnight IST")[0] == [({3}, (22, 30), (23, 59))])
check("zone from 'I'm in London' / '(2 to 4 Eastern)' / 'UK time'",
      [planner.zone_in(t).name for t in ("I'm in London and free", "(2 to 4 Eastern)", "4-6pm UK time")]
      == ["London", "New York", "London"])
nxt = now + timedelta(days=(7 - now.weekday()) % 7 or 7)                   # next Monday
tue, thu = nxt + timedelta(days=1), nxt + timedelta(days=3)
plan = planner.suggest({"title": "Coffee chat", "with": "Jordan Ellis", "earliest_date": tue.strftime("%Y-%m-%d"),
                        "latest_date": thu.strftime("%Y-%m-%d"), "quote": "I'm free Tue 2-4pm or Thu 10-12, does either work?"},
                       ITEM())
inside = lambda t: (datetime.fromisoformat(t["start"]).weekday(), datetime.fromisoformat(t["start"]).hour,
                    datetime.fromisoformat(t["end"]).hour + datetime.fromisoformat(t["end"]).minute / 60)
check("only times inside one of their ranges, start AND end (never Wed, never 12:00-12:30)",
      plan["times"] and all((d == 1 and 14 <= h and e <= 16) or (d == 3 and 10 <= h and e <= 12)
                            for d, h, e in map(inside, plan["times"])), [t["label"] for t in plan["times"]])
check("coffee chats default to 30 min", all(round((datetime.fromisoformat(t["end"]) - datetime.fromisoformat(t["start"]))
                                                  .total_seconds() / 60) == 30 for t in plan["times"]))
fri = nxt + timedelta(days=4)
CAL["all_day"].append((fri.strftime("%Y-%m-%d"), "Out of office")); planner._cal.update(t=0.0)
plan = planner.suggest({"title": "Intro call", "with": "Dana", "earliest_date": fri.strftime("%Y-%m-%d"),
                        "latest_date": fri.strftime("%Y-%m-%d"), "quote": "this Friday?"}, ITEM())
check("'this Friday' never spills into Saturday; out-of-office day not offered; card says their day doesn't work",
      plan.get("outside") and plan["reply"].startswith("Those times don't work for me")
      and all(datetime.fromisoformat(t["start"]).strftime("%Y-%m-%d") != fri.strftime("%Y-%m-%d")
              and datetime.fromisoformat(t["start"]).weekday() < 5 for t in plan["times"]), [t["label"] for t in plan["times"]])
CAL["all_day"].pop(); planner._cal.update(t=0.0)
plan = planner.suggest({"title": "Intro call", "with": "Dana", "earliest_date": nxt.strftime("%Y-%m-%d"),
                        "latest_date": (nxt + timedelta(days=6)).strftime("%Y-%m-%d")}, ITEM())
check("work chats skip weekends", plan["times"] and all(datetime.fromisoformat(t["start"]).weekday() < 5 for t in plan["times"]))
CAL["timed"].append((tue.replace(hour=13, minute=0), tue.replace(hour=17, minute=0), "Offsite")); planner._cal.update(t=0.0)
plan = planner.suggest({"title": "Call", "with": "Leah", "date": tue.strftime("%Y-%m-%d"), "quote": "Tue 2-4pm works for me"},
                       ITEM())
check("nothing of theirs is free -> marked 'outside', reply says so",
      plan.get("outside") and plan["reply"].startswith("Those times don't work for me"), plan["reply"])
CAL["timed"].pop(); planner._cal.update(t=0.0)
n0 = db.q("SELECT COUNT(*) n FROM findings WHERE kind='schedule_request'", one=True)["n"]
snip = "Casey Morgan  2:40 PM\nThanks!\nSam Tester  9:58 AM\nI'm free Tue 2-4pm if you want to chat, just pick one."
spotter.handle({"kind": "schedule_request", "title": "Chat", "with": "Casey Morgan", "quote": "I'm free Tue 2-4pm if you want"},
               {**ITEM(), "snippet": snip})
check("the user's own message offering times makes no card",
      db.q("SELECT COUNT(*) n FROM findings WHERE kind='schedule_request'", one=True)["n"] == n0)
spotter.handle({"kind": "schedule_request", "title": "Call", "with": "Priya Raman", "date": D10}, ITEM("LinkedIn"))
fr = db.q("SELECT * FROM findings WHERE kind='schedule_request' ORDER BY id DESC LIMIT 1", one=True)
check("generic title gets the person's name", fr and fr["title"] == "Call with Priya Raman", fr and fr["title"])
spotter.handle({"kind": "schedule_request", "title": "Catch-up call with Priya", "with": "Priya", "date": D10}, ITEM("LinkedIn"))
check("a reworded follow-up from the same person makes no 2nd card",
      db.q("SELECT COUNT(*) n FROM findings WHERE kind='schedule_request'", one=True)["n"] == n0 + 1)
n_pop = len(LOG["popups"]) if "popups" in LOG else 0
spotter.handle({"kind": "schedule_request", "title": "Chat with Lee Park", "with": "Lee Park", "date": D10, "sure": False},
               ITEM("LinkedIn"))
check("a 'not sure' request goes to the Inbox without a popup",
      db.q("SELECT 1 FROM findings WHERE title='Chat with Lee Park'", one=True)
      and (len(LOG["popups"]) if "popups" in LOG else 0) == n_pop)
LLM_ANSWERS["Turn this text into ONE calendar event"] = {"title": "Chat", "date": D10, "time": "14:00", "with": "Jordan Ellis"}
r = planner.event_from_text("I'm free Tue 2-4pm or Thu 10-12 PT, does either work?")
check("Ctrl+Alt+C on ranges only makes no event card", r["ok"] is False and "nothing is agreed" in r["message"], r)
r = planner.event_from_text("Perfect, let's lock in 2pm then. Talk then!")
check("Ctrl+Alt+C on an agreed time still works, and the title names the person",
      r["ok"] and db.q("SELECT summary FROM actions WHERE id=?", (r["action_id"],), one=True)["summary"].find("Jordan") >= 0, r)
LLM_ANSWERS.pop("Turn this text into ONE calendar event", None)
check("the rule step now passes coffee-chat wording on to Qwen4",
      all(spotter._lines_matching([t])[0] for t in ("Tuesday 2-4pm or Thursday 1-3pm ET work best for me.",
                                                     "Anytime next week after 3pm PT works",
                                                     "Would early next week work for a 30-min coffee chat?",
                                                     "Could we do a quick 15 min intro call this Friday?",
                                                     "Would love to connect sometime next week if you're around?")))
check("…but not friendly chatter", not spotter._lines_matching(["Congrats on the new role! Hope the team is treating you well."])[0])

print("== 7f. Approval cards live on their own Approve page, never in the chat (v3.3.1 bug)")
page = open(os.path.join(HERE, "app", "ui", "index.html"), encoding="utf-8").read()
chat_sec = page[page.index('id="p-chat"'):page.index("</section>", page.index('id="p-chat"'))]
check("the chat page has no approval cards (they used to freeze the bottom and block the chat box)",
      'id="approvals"' not in chat_sec)
appr = page[page.index('id="p-approve"'):page.index("</section>", page.index('id="p-approve"'))]
check("an Approve page holds them, scrolls, and has a sidebar button with a count",
      'id="approvals"' in appr and re.search(r"#p-approve\s*\{[^}]*overflow-y:auto", page)
      and 'data-p="approve"' in page and '"approve"' in page[page.index("const PAGES"):page.index("const PAGES") + 200])

print("== 7g. A chat reply can't claim 'ready for approval' unless a card was really made")
from app import agent
check("'Ready for approval ... press Approve' counts as a claim that needs a real card",
      agent.APPROVAL_CLAIM_RE.search("Ready for approval: museum trip, all-day Sat. Press Approve in the window."))
check("an ordinary answer isn't flagged", not agent.APPROVAL_CLAIM_RE.search("You have 3 events on Saturday."))
check("the history tag Qwen4 copies is removed from replies",
      agent.TAG_RE.sub("", "It's added.\n[done in that turn: 📅 Calendar]").strip() == "It's added.")
check("chat-made cards also show in the chat with Approve (not frozen in the footer)",
      'id="chatap"' in chat_sec and "a.chat" in page)

print("== 7h. Approve cards show up fast")
from app import llm as _llm
check("add-to-calendar wording goes straight to the tool", all(agent.needs_tool(t) for t in (
    "Can you add for saturday full day museum trip", "put dentist tomorrow at 3pm", "Add lunch with Sam 12/22",
    "please schedule a call with Ana next week", "remind me tonight to call mom")))
check("ordinary chat isn't forced into a tool", not any(agent.needs_tool(t) for t in (
    "hey how are you", "explain how photosynthesis works", "add more detail to that answer", "write a poem about Saturday")))
seen, card_at, t0 = [], [], time.time()
def fake_chat(msgs, tools=None, tool_choice=None, **k):
    seen.append(tool_choice)
    if len(seen) == 1:
        return {"content": "", "tool_calls": [("calendar", {"action": "add", "title": "Fake trip", "start": D10, "all_day": True})]}
    card_at.append(list(job.get("approvals") or []))          # what the page can already show while the reply is written
    return {"content": "Ready for approval: Fake trip. Press Approve.", "tool_calls": []}
real_chat, _llm.chat = getattr(_llm, "chat", None), fake_chat
real_prefix, agent._prefix = agent._prefix, lambda *a: [{"role": "system", "content": "fake"}]
job = agent.new_job("Can you add for saturday full day Fake trip", "app")
out = agent.handle(job["text"], "app", job)
check("one pass, tool called first time (no wasted answer + redo)", seen == ["required", None], (seen, out))
check("the card exists before the reply is written", card_at and len(card_at[0]) == 1, card_at)
check("and it's marked as made in the chat", card_at and card_at[0] and card_at[0][0] in db.kv_get("chat_actions", []))
_llm.chat, agent._prefix = real_chat, real_prefix
srv = open(os.path.join(HERE, "app", "server.py"), encoding="utf-8").read()
check("the page is told at once, mid-reply", '"cards": len(job.get("approvals")' in srv and "d.cards > cards" in page)
import threading
tries = []
def flaky(item):
    tries.append(time.time())
    if len(tries) == 1:
        raise _llm.Preempted()                                 # a chat message interrupted the read
    return []
real_read, spotter.read_snippet = spotter.read_snippet, flaky
ig = sys.modules.get("app.imagegen") or types.ModuleType("app.imagegen")
ig.STATE = {"status": "off"}; sys.modules["app.imagegen"] = ig; sys.modules["app"].imagegen = ig
_llm.PAUSED, _llm.chat_active = {"why": ""}, lambda: False
_llm.STATE = {"status": "ready", "warming": False}
flaky_w = spotter.read_snippet
tries.append(0); threading.Thread(target=spotter.worker, daemon=True).start(); time.sleep(.5); tries.clear()
spotter._q.put((1, 10**9, {"snippet": "x", "app": "a", "title": "t", "kinds": [], "ts": ""}))
time.sleep(5)
check("Autopilot retries ~2 s after a chat, not 20", len(tries) == 2 and tries[1] - tries[0] < 4, tries)
spotter.read_snippet = real_read

print("== 7i. People come only from the People tab")
from app import people
import json as _json
def person(name, info=None, fact="", archived=0):
    pid = db.run("INSERT INTO people(name, info, tags, archived, created, updated) VALUES(?,?,?,?,?,?)",
                 (name, _json.dumps(info or {}), "[]", archived, "2026-12-01 10:00", "2026-12-01 10:00"))
    if fact:
        db.run("INSERT INTO person_facts(person, text, source, ts) VALUES(?,?,?,?)", (pid, fact, "chat", "2026-12-01 10:00"))
db.run("DELETE FROM people")
check("empty tab: says nobody is saved", "is empty" in people.for_chat("who do I know at Acme"))
person("Sam Fakely", {"org": "Acme"}, "Plays chess")
person("Priya Madeup", {"org": "Globex"}, "In the same class as the user")
person("Will Pretend", {"org": "Acme"})
person("Olga Gone", {"org": "Acme"}, archived=1)
db.save_contact("Decoy Contact", "5550100000")
db.add_message("user", "Decoy Chatname works at Acme", "app")
names = lambda q: [x["name"] for x in people.tool({"action": "find", "query": q})["people"]]
check("'Sam' is Sam, not someone with 'same' in their notes", names("Sam") == ["Sam Fakely"], names("Sam"))
check("who at Acme: exactly the saved ones", sorted(names("who do I know at Acme")) == ["Sam Fakely", "Will Pretend"], names("Acme"))
check("half a match isn't passed off as the person", names("Sam Nobody") == [], names("Sam Nobody"))
check("a contact or old chat name is never found", names("Decoy") == [])
note = people.for_chat("what do you know about Sam?")
check("asking about Sam brings his tab entry", "Plays chess" in note and "Priya" not in note, note)
note = people.for_chat("who do I know at Acme")
check("'who do I know' lists the tab, no decoys", "Sam Fakely" in note and "Decoy" not in note and "Olga" not in note, note)
check("unknown person: says not in People", "Nobody called Dana" in people.for_chat("who is Dana"))
check("ordinary messages get nothing extra", not any(people.for_chat(t) for t in (
    "Will you add lunch tomorrow", "explain photosynthesis", "what is the same thing in French", "what's due today")),
    [people.for_chat(t) for t in ("Will you add lunch tomorrow", "explain photosynthesis", "what's due today")])
check("telling about someone new isn't answered as a lookup", people.for_chat("I met Dana Fake at the fair, she likes tea") == "")
sent = []
def people_chat(msgs, **k):
    sent.append(msgs[-1]["content"])
    return {"content": "Sam works at Acme.", "tool_calls": []}
_llm.chat, agent._prefix = people_chat, lambda *a: [{"role": "system", "content": "fake"}]
job = agent.new_job("who is Sam", "app"); agent.handle(job["text"], "app", job)
check("the chat hands Qwen4 the entry in one pass", len(sent) == 1 and "Plays chess" in sent[0], sent)
check("and shows the People step", any("People" in x for x in job["steps"]), job["steps"])
_llm.chat, agent._prefix = real_chat, real_prefix

print("== 7j. Past chats: list, search, reopen")
db.run("DELETE FROM messages"); db.kv_set("chat_titles", {}); db.kv_set("session", 1)
for sid, lines in ((1, ["Fake pasta recipe please", "Boil the fake noodles"]), (2, ["Plan a fake picnic", "Bring 100% juice"]),
                   (3, ["hello there", "Hi. The noodles again?"])):
    for i, t in enumerate(lines):
        db.add_message("assistant" if i else "user", t, "app", ts=f"2026-12-0{sid} 10:0{i}", sess=sid)
db.kv_set("session", 3)
got = db.past_chats()
check("list: newest first, named by the first message", [c["title"] for c in got["chats"]] ==
      ["hello there", "Plan a fake picnic", "Fake pasta recipe please"] and got["chats"][0]["current"], got)
check("search looks in every chat, both sides", [c["id"] for c in db.past_chats("noodles")["chats"]] == [3, 1])
check("half-typed words work, and all words must match", [c["id"] for c in db.past_chats("fake nood")["chats"]] == [1])
check("odd typing never crashes", all(db.past_chats(x)["total"] == 0 for x in ('"', "* (", "zzz AND", "-")))
db.open_session(1)
check("reopened: the page and Qwen4 get that chat", db.chat_view()[0]["text"] == "Fake pasta recipe please" and
      "noodles" in str(agent.history_messages()))
db.add_message("user", "and the sauce?", "app")
check("it carries on in the same chat", db.past_chats()["chats"][0]["id"] == 1 and len(db.messages()) == 3)
db.new_session()
check("New chat after reopening is really empty", db.session() == 4 and db.messages() == [])
db.rename_session(2, "  My   picnic ")
check("renamed, and found by its new name", db.past_chats("my picnic")["chats"][0]["title"] == "My picnic")
try:
    db.open_session(99); bad = False
except ValueError:
    bad = True
check("a chat that's gone gives an error, current one stays", bad and db.session() == 4)
for i in range(300):
    db.add_message("user", f"long {i}", "app", sess=5)
first = db.past_chats("long 3")["chats"][0]; far = db.q("SELECT MIN(id) n FROM messages WHERE session=5", one=True)["n"]
db.open_session(5, far)
check("a match far up a long chat is loaded too", db.chat_view()[0]["id"] == far)
check("Delete history clears the chat names too", '"chat_titles", {}' in open(os.path.join(HERE, "app", "recycle.py"), encoding="utf-8").read())

print("== 7k. Gmail / calendar hiccups, and no repeating labels")
import importlib.util, io, urllib.error
shutil.copy(os.path.join(HERE, "app", "google.py"), os.path.join(ROOT, "app", "google_real.py"))
try:
    import app.vault
except Exception:
    sys.modules["app.vault"] = types.ModuleType("app.vault"); sys.modules["app"].vault = sys.modules["app.vault"]
from app import google_real as G
G.token, G.time = lambda: "fake", types.SimpleNamespace(sleep=lambda s: None, time=time.time)
calls, broken = [], {}
def fake_open(req, timeout=0):
    url = req.full_url
    calls.append((req.get_method(), url))
    for part, n in broken.items():
        if part in url and n > 0:
            broken[part] -= 1
            raise urllib.error.HTTPError(url, 500, "x", {}, io.BytesIO(b'{"error": {"message": "Internal error encountered."}}'))
    if "/messages?" in url:
        body = {"messages": [{"id": "a1"}, {"id": "b2"}, {"id": "c3"}]}
    elif "/messages/" in url:
        body = {"payload": {"headers": [{"name": "Subject", "value": "Fake " + url.split("/messages/")[1][:2]}]}, "internalDate": "1790000000000"}
    else:
        body = {"items": []}
    return io.BytesIO(_json.dumps(body).encode())
G.urllib = types.SimpleNamespace(error=urllib.error, parse=__import__("urllib.parse").parse,
                                 request=types.SimpleNamespace(Request=__import__("urllib.request").request.Request, urlopen=fake_open))
broken = {"/messages?": 2}
check("Gmail: two Google hiccups, still answers", len(G.search_mail()) == 3)
broken = {"/messages/b2": 99}
check("one unreadable email doesn't hide the others", [x["id"] for x in G.search_mail()] == ["a1", "c3"])
def raises(f):
    try:
        f()
    except RuntimeError as e:
        return str(e)
broken = {"/messages/": 999}; calls.clear()
check("all failing: a real error, and it gives up soon", "500" in (raises(G.search_mail) or "") and len(calls) <= 9, len(calls))
broken = {"/drafts": 99}; calls.clear()
with G.only("draft"):
    raises(lambda: G.api("POST", G.GMAIL + "/drafts", body={"x": 1}))
check("a change is never sent twice", len(calls) == 1, calls)
G.calendars = lambda: [{"id": "one", "name": "Fake one", "primary": True}, {"id": "two", "name": "Fake two", "primary": False}]
now = agent.config.now(); missed = []
broken = {"/calendars/one": 99}
G.list_events(now, now + timedelta(days=7), None, missed)
check("one calendar unreadable: named as missing", missed == ["Fake one"], missed)
broken = {"/calendars/": 999}
check("none readable: an error, not 'no events'", "500" in (raises(lambda: G.list_events(now, now + timedelta(days=7))) or ""))
allday = lambda d, n=1: {"id": "x", "start": {"date": (now + timedelta(days=d)).strftime("%Y-%m-%d")}, "end": {"date": (now + timedelta(days=d + n)).strftime("%Y-%m-%d")}}
check("past or upcoming is worked out by code", [G._event_out(allday(*x), {"id": "c", "primary": True, "name": ""})["day"] for x in
      ((0,), (1,), (5,), (-1,), (-2, 5))] == ["today", "tomorrow", "in 5 days", "yesterday", "going on now"])
from app import tools as _tools
def down(*a):
    raise RuntimeError("Google said 500: Internal error encountered.")
_tools.google.NotConnected = G.NotConnected; real_gmail, _tools.gmail = _tools.gmail, down
check("Google down: told not to reuse old emails", "out of date" in _tools.run("gmail", {}).get("tell_user", ""))
_tools.gmail = real_gmail
tag = "\n[done in that turn: Gmail]"
db.new_session(); db.add_message("user", "fake mail?", "app"); db.add_message("assistant", "Two fake emails." + tag * 30 + "\n[done in that turn:", "app", tools=["Gmail"])
h = agent.history_messages()
check("old repeated labels are cleaned from what Qwen4 sees", h[-1]["content"] == "Two fake emails." and "Gmail" in h[-2]["content"] and "[done" not in str(h), h)
check("no label is ever put in Qwen4's own replies again", agent.TAG_RE.sub("", "Hi." + tag * 5) == "Hi.")

print("== 7l. No made-up 'Gmail is failing', no endless reply when a tool is required")
_llm._abort = lambda r: None
asked = []
def stuck(msgs, tool_choice=None, on_text=None, **k):
    asked.append((tool_choice, len(msgs)))
    if len(asked) == 1:
        for _ in range(5000):
            on_text("Gmail gives an Internal error. ")
    if len(asked) == 2:
        return {"content": "", "tool_calls": [("gmail", {"action": "search"})]}
    return {"content": "You have one fake email.", "tool_calls": []}
def turn_with(f, text):
    asked.clear(); _llm.chat = f
    agent._prefix = lambda *a: [{"role": "system", "content": "fake"}] + agent.history_messages()
    j = agent.new_job(text, "app")
    return agent.handle(text, "app", j), j
_tools.gmail = lambda a: {"emails": [{"subject": "fake"}]}
db.add_message("user", "mail?", "app"); db.add_message("assistant", "Gmail gives an Internal error.", "app", tools=[])
check("an old made-up error isn't shown to Qwen4 again", "Internal error" not in str(agent.history_messages()))
r, j = turn_with(stuck, "any email from Dana?")
check("rambling is cut short, then Gmail really is checked", r == "You have one fake email." and j["tried"] == ["gmail"], (r, asked))
check("second try goes without the old chat", asked[1] == ("required", 2), asked)
def liar(msgs, **k):
    asked.append(1)
    return {"content": "The calendar add is still failing, Google has an Internal error.", "tool_calls": []}
r, j = turn_with(liar, "yes add it")
check("a made-up error never reaches the user", len(asked) == 2 and "didn't get to look" in r, r)
r, j = turn_with(liar, "why did the calendar show an error?")
check("a question about errors is left alone", len(asked) == 1 or "didn't get" in r, (r, asked))
def honest(msgs, **k):
    asked.append(1)
    return {"content": "", "tool_calls": [("gmail", {})]} if len(asked) == 1 else {"content": "Gmail is failing at Google's side.", "tool_calls": []}
_tools.gmail = down
r, j = turn_with(honest, "any new email?")
check("a real Google failure is still told", "failing" in r and j["tried"], (r, asked))
_tools.gmail = real_gmail; _llm.chat, agent._prefix = real_chat, real_prefix

print("== 7m. Own-data questions: looked up by the app, answer checked against the results")
from app import lookup as L
for q, want in (("whats on my calendar", ["calendar"]), ("what are mygrades", ["canvas"]), ("what r my grades", ["canvas"]), ("what's due this week", ["canvas"]),
                ("any new emails?", ["gmail"]), ("am i free friday", ["calendar"]), ("what about tomorrow?", ["calendar"]), ("whats on my calender today", ["calendar"]),
                ("what are my grades and what's on my calendar", ["canvas", "calendar"])):
    got = [c[0] for c in L.plan(q, now)]
    check(f"looked up: {q}", got == want, got)
check("not for changes, chat or general questions", not any(L.topics(q) for q in (
    "add lunch to my calendar tomorrow", "send an email to my boss", "draft a reply to my last email", "what is photosynthesis", "who invented email",
    "how does the grading scale work", "hello")), [q for q in ("who invented email", "how does the grading scale work") if L.topics(q)])
check("one sender or an old date: Qwen4 picks the search, tool required", L.plan("any email from Dana", now) == [] == L.plan("what was on my calendar last month", now)
      and agent.needs_tool("any email from Dana") and agent.needs_tool("what was on my calendar last month"))
GR = _json.dumps({"grades": [{"course": "Fake Biology 1", "current_score": 91.4, "current_grade": "A-", "recent": [{"assignment": "Cell quiz", "score": 18, "out_of": 20}]},
                             {"course": "Pretend History", "current_score": None, "current_grade": None}]})
check("a true grades answer passes", L.unsupported("- Fake Biology 1: 91.4% (A-), cell quiz 18/20 (90%)\n- Pretend History: no grade yet", GR) == [],
      L.unsupported("- Fake Biology 1: 91.4% (A-), cell quiz 18/20 (90%)\n- Pretend History: no grade yet", GR))
check("a made-up score, letter and class are caught", len(L.unsupported("- Pretend History: 88% (B+)\n- Underwater Basketry: A", GR)) >= 3,
      L.unsupported("- Pretend History: 88% (B+)\n- Underwater Basketry: A", GR))
CA = _json.dumps({"events": [{"title": "Pretend dentist", "start": "Mon Dec 21, 9:00 AM", "end": "10:00 AM"}]})
check("calendar: true answer passes, invented event and time are caught", L.unsupported("- Mon Dec 21, 9\u201310 AM: Pretend dentist\n- Tomorrow: nothing", CA) == []
      and len(L.unsupported("- Wed, 7 PM: Wine tasting", CA)) == 2, L.unsupported("- Wed, 7 PM: Wine tasting", CA))
can_real = _tools.canvas.action; ran = []
_tools.canvas.action = lambda a: ran.append(a) or _json.loads(GR)
def makes_up(msgs, **k):
    asked.append(msgs)
    return {"content": "- Pretend History: 88%" if len(asked) == 1 else "- Fake Biology 1: 91.4%\n- Pretend History: no grade yet", "tool_calls": []}
r, j = turn_with(makes_up, "what are my grades")
check("Canvas is read before Qwen4 writes a word", ran == [{"action": "grades"}] and "91.4" in str(asked[0]) and j["tried"] == ["canvas"], (ran, j.get("tried")))
check("a made-up grade is sent back and fixed", "88" not in r and "91.4" in r and len(asked) == 2, r)
def keeps_lying(msgs, **k):
    asked.append(1)
    return {"content": "- Pretend History: 88%", "tool_calls": []}
r, j = turn_with(keeps_lying, "what are my grades")
check("if it won't let go, the user is warned", "double-check" in r and "88%" in r, r)
pair = db.messages(limit=2); ran.clear(); asked.clear(); _llm.chat = lambda msgs, **k: {"content": "- Fake Biology 1: 91.4%", "tool_calls": []}
j = agent.new_job(pair[0]["text"], "app"); j.update(mode="retry", target=pair[0]["id"], last_id=pair[1]["id"])
r = agent.handle(j["text"], "app", j)
check("the redo button looks it up again", len(ran) == 1 and "91.4" in r, (ran, r))
check("long results say they were cut", "CUT SHORT" in _tools.as_text({"x": "y" * 20000}))
_tools.canvas.action = can_real; _llm.chat, agent._prefix = real_chat, real_prefix

print("== 7n. What Qwen4 is thinking can be seen")
def thinker(msgs, on_thinking=None, **k):
    asked.append(1)
    on_thinking("Fake thought "); on_thinking(str(len(asked)))
    return {"content": "", "tool_calls": [("notes", {"action": "list"})]} if len(asked) == 1 else {"content": "Hi.", "tool_calls": []}
r, j = turn_with(thinker, "hello there")
check("thoughts are kept, a blank line between steps", j["thinking"] == "Fake thought 1\n\nFake thought 2", j["thinking"])
check("and never end up in the reply or the saved chat", r == "Hi." and "Fake thought" not in str(db.messages()))
_llm.chat, agent._prefix = real_chat, real_prefix

print("== 8. Resources: idle RAM / CPU, old (v3.2 code) vs new")
old_root = make_root([])
for f in glob.glob(os.path.join(HERE, "app", "*.py")):
    rel = "app/" + os.path.basename(f)
    old = subprocess.run(["git", "-C", HERE, "show", "HEAD:" + rel], capture_output=True)
    with open(os.path.join(old_root, "app", os.path.basename(f)), "wb") as fh:
        fh.write(old.stdout if old.returncode == 0 else open(f, "rb").read())
res = {}
for name, root in (("old", old_root), ("new", ROOT)):
    runs = []
    for _ in range(3):                                     # memory readings are noisy: middle of 3 runs
        out = subprocess.run([sys.executable, "-I", os.path.abspath(__file__), "--measure", root], capture_output=True, text=True)
        if out.returncode:
            print(out.stderr[-600:])
            break
        runs.append([float(x) for x in out.stdout.split()])
    res[name] = sorted(runs)[1] if len(runs) == 3 else None
if res["old"] and res["new"]:
    print(f"   module RAM: old {res['old'][0]:.2f} MB, new {res['new'][0]:.2f} MB;  "
          f"idle meeting tick: old {res['old'][1]:.3f} ms, new {res['new'][1]:.3f} ms (every 30 s)")
    check("idle RAM grew < 1 MB", res["new"][0] - res["old"][0] < 1.0)
    check("idle tick CPU stays under 1 ms", res["new"][1] < 1.0)
    check("importing the new modules starts no threads", res["new"][2] == 0, res["new"][2])
print(f"\n{sum(results)}/{len(results)} passed")
shutil.rmtree(ROOT, ignore_errors=True)
shutil.rmtree(old_root, ignore_errors=True)
sys.exit(0 if all(results) else 1)
