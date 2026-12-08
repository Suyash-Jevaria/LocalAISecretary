"""Sends test messages to the running app in a throwaway conversation, then removes only what the test itself created.
Usage: py -I -X utf8 tests\\smoke.py ["question 1" "question 2" ...]

Safety (2026-12-07): the real conversation number is saved before switching, so a run that gets cut off can't leave the
app on the test conversation; and cleanup deletes only the exact messages this test sent and got back. Anything the user
typed during the test is moved into their real conversation, never deleted."""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import db  # noqa: E402

URL = "http://127.0.0.1:8095"
TEST_SESSION = 99999
mine = set()          # message ids this test created


def call(path, body=None):
    req = urllib.request.Request(URL + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def ask(text):
    t = time.time()
    before = {m["id"] for m in db.messages(TEST_SESSION, limit=500)}
    call("/api/chat", {"text": text})
    while True:
        time.sleep(0.5)
        st = call("/api/state")
        if not st["jobs"] and st["conversation"] and st["conversation"][-1]["role"] == "assistant":
            new = [m for m in db.messages(TEST_SESSION, limit=500) if m["id"] not in before]
            ours = [m for m in new if m["role"] == "user" and m["text"] == text]
            if ours:                               # our question + the reply saved right after it
                mine.add(ours[0]["id"])
                reply = [m for m in new if m["id"] > ours[0]["id"] and m["role"] == "assistant"]
                if reply:
                    mine.add(reply[0]["id"])
            m = st["conversation"][-1]
            stats = call(f"/api/stats?since={t}")
            print(f"\n> {text}\n  {time.time() - t:.1f}s | tools: {m['tools']} | {stats['prompt_tokens']} read "
                  f"(+{stats['cached_tokens']} cached), {stats['gen_tokens']} written @ {stats['gen_tps']} tok/s")
            print("  " + m["text"].replace("\n", "\n  ")[:900])
            return m


real_session = db.session()
if real_session == TEST_SESSION:                   # an earlier run was cut off: go back to the saved conversation
    real_session = db.kv_get("session_before_test", None)
    if not real_session:
        raise SystemExit("The app is on the test conversation and the real one isn't recorded. Fix kv 'session' by hand.")
    db.kv_set("session", real_session)
db.kv_set("session_before_test", real_session)
notes_before = {n["id"] for n in db.notes(include_done=True)}
db.kv_set("session", TEST_SESSION)
try:
    if len(sys.argv) > 1:                          # custom questions
        for q in sys.argv[1:]:
            ask(q)
        raise SystemExit
    ask("What's on my to-do list?")
    ask("Find me a chocolate chip cookie recipe. Just the ingredients list, short.")
    ask("What did I ask you to write a poem about before? Search our past conversations.")
    ask("Remember that my favorite coffee order is an oat milk latte.")
    time.sleep(12)   # memory extraction runs in the background
    print("\nmemories now:", [n["text"] for n in db.notes("profile")])
    ask("Add a to-do: buy printer paper")
    print("to-dos now:", [n["text"] for n in db.notes("todo")])
finally:
    db.kv_set("session", real_session)             # switch back first, so new messages go to the real conversation
    time.sleep(20)                                 # the memory saver runs a few seconds after each reply
    for mid in mine:
        db.run("DELETE FROM messages WHERE id=? AND session=?", (mid, TEST_SESSION))
    moved = db.run("UPDATE messages SET session=? WHERE session=?", (real_session, TEST_SESSION))
    for n in db.notes(include_done=True):
        if n["id"] not in notes_before:
            db.delete_note(n["id"])
    print(f"\ncleaned up: {len(mine)} test messages and test notes removed; your conversation #{real_session} restored")
