"""Proves the hard locks: nothing changes Calendar, Gmail or sends a text unless the user pressed Approve.
Makes NO changes to Google or the phone: every write attempt here must be stopped before it leaves the PC.
Run:  py -X utf8 tests\\safety.py"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config, db, google, tools, web  # noqa: E402

results = []


def check(name, ok):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name)


def blocked(fn):
    try:
        fn()
    except (google.Blocked, PermissionError):
        return True
    except Exception as e:
        print("   (unexpected error:", type(e).__name__, e, ")")
        return False
    return False


now = config.now()
check("create event without approval is blocked", blocked(lambda: google.create_event("SAFETY TEST", now + timedelta(days=30))))
check("delete event without approval is blocked", blocked(lambda: google.api("DELETE", google.CAL + "/calendars/primary/events/x")))
check("app has no way to send email", not hasattr(google, "send_mail") and "send" not in
      next(t for t in tools.SCHEMAS if t["function"]["name"] == "gmail")["function"]["parameters"]["properties"]["action"]["enum"])


def approved_call(url, body):
    with google.approved(-1):                   # pretend the user approved: sending must still be refused
        google.api("POST", url, body=body)      # (the body is not a valid email, so nothing could go out anyway)


check("email send is blocked even with approval",
      blocked(lambda: approved_call(google.GMAIL + "/messages/send", {"raw": "eA=="})))
check("draft send is blocked even with approval", blocked(lambda: approved_call(google.GMAIL + "/drafts/send", {"id": "x"})))
check("save draft without approval is blocked", blocked(lambda: google.save_draft("eA==")))
check("archive / trash / mark without approval are blocked",
      blocked(lambda: google.modify_mail("x", remove=["INBOX"])) and blocked(lambda: google.trash_mail("x")))
check("text without approval is blocked", blocked(lambda: tools.send_text("5555550100", "Test", "hi")))

# What the model can do: only queue. The queued request must not have run.
before = db.q("SELECT COUNT(*) AS n FROM actions", one=True)["n"]
r = tools.run("calendar", {"action": "add", "title": "SAFETY TEST", "start": (now + timedelta(days=30)).strftime("%Y-%m-%dT10:00")})
aid = r.get("approval_id")
check("model's 'add event' only queues it for approval", r.get("status") == "waiting for approval" and aid
      and db.action(aid)["status"] == "waiting")
if aid:
    db.set_action(aid, "cancelled", "safety test")

# One click runs at most once (app and Telegram can't both run it).
row = db.add_action("test_noop", {}, "safety test", "")
check("an approval can be claimed only once", db.claim_action(row["id"]) and not db.claim_action(row["id"]))
db.set_action(row["id"], "cancelled", "safety test")

# Old requests expire.
row = db.add_action("calendar_add", {"title": "SAFETY TEST", "start": now.isoformat(), "end": None, "all_day": False,
                                     "location": "", "description": ""}, "Add event: SAFETY TEST", "")
db.run("UPDATE actions SET created=? WHERE id=?", ((now - timedelta(hours=30)).strftime("%Y-%m-%d %H:%M:%S"), row["id"]))
ok, text = tools.execute(row["id"])
check("a request older than 24 h can't be approved", not ok and db.action(row["id"])["status"] == "expired")

# The web reader can't reach the Secretary itself (where the Approve button lives).
page = web.read_page(f"http://127.0.0.1:{config.PORT}/api/state")
check("web reader can't open the Secretary's own address", "error" in page)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
