"""Coffee-chat scheduling cases, with FAKE data only (made-up people, a fake calendar week, no real Gmail/Calendar).
Run:  py -I -X utf8 tests\\coffee_chat_cases.py            (uses the live Qwen4 if the Secretary is running)
      py -I -X utf8 tests\\coffee_chat_cases.py --no-ai    (skip Qwen4: only the rules + the "perfect read" layer)
      py -I -X utf8 tests\\coffee_chat_cases.py C02 C13    (only these cases)

What it checks, per fake LinkedIn-style DM thread (tests/fixtures/coffee/cases.json):
  1. Rules   spotter.feed(): does the cheap rule step pass the text on to Qwen4 at all?
  2. Qwen4   spotter.read_snippet() + spotter.handle(): is a "Find a time" card made, and are its times good?
  3. Perfect planner.suggest() fed the best possible reading of the message (the fixture's "ideal"), so planner
             problems show up even when Qwen4 reads the message wrong.
  Good times = inside the sender's ranges, not on a busy slot, right length, and the label shows the right clock time.
Also planner.event_from_text (Ctrl+Alt+C) on agreed times, incl. one across a daylight-saving change.

Safety: the app code is copied to a temp folder (its database is a fresh empty one there; data\\ is never opened).
google is a stub with only a fake busy() (no API, no writes); notify/telegram are stubs; nothing is approved or held.
Qwen4 is called straight on the running llama-server (127.0.0.1:8081, cache slot 2, never starts or stops anything).
The fake user "Robin Vale" lives in US Pacific time (the script runs itself with TZ=PST8PDT)."""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
import urllib.request
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(HERE, "tests", "fixtures", "coffee", "cases.json")

if os.environ.get("TZ") != "PST8PDT":           # pin the "PC time zone" to US Pacific, whatever this PC uses
    env = dict(os.environ, TZ="PST8PDT")
    sys.exit(subprocess.call([sys.executable, "-I", "-X", "utf8", os.path.abspath(__file__), *sys.argv[1:]], env=env))

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
NO_AI = "--no-ai" in sys.argv
SPEC = json.load(open(FIX, encoding="utf-8"))
ME = SPEC["me"]

# ---------------------------------------------------------------- temp copy of the app + fake settings
ROOT = tempfile.mkdtemp(prefix="sec_coffee_")
os.makedirs(os.path.join(ROOT, "app"))
for f in glob.glob(os.path.join(HERE, "app", "*.py")):
    shutil.copy(f, os.path.join(ROOT, "app"))
os.makedirs(os.path.join(ROOT, "data"))
with open(os.path.join(ROOT, "data", "settings.json"), "w", encoding="utf-8") as f:
    json.dump({"my_names": ME["names"], "my_emails": ME["emails"]}, f)
sys.path.insert(0, ROOT)

# ---------------------------------------------------------------- stubs
LOG = {"popups": [], "closed": [], "llm": [], "tg": [], "google_calls": []}
CAL = {"timed": [], "all_day": []}
WORLD = {"now": None}
AI = {"on": False, "fail": False}
LLAMA = "http://127.0.0.1:8081"


def _ai_alive():
    try:
        with urllib.request.urlopen(LLAMA + "/health", timeout=3) as r:
            return json.loads(r.read() or b"{}").get("status") == "ok"
    except Exception:
        return False


def install_stubs():
    g = types.ModuleType("app.google")

    class only:
        def __init__(self, what):
            self.what = what

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    g.only = only
    g.status = lambda: {"connected": True, "email": ME["emails"]}

    def busy(a, b):
        LOG["google_calls"].append(("busy", a, b))
        return [x for x in CAL["timed"] if x[0] < b and x[1] > a], list(CAL["all_day"])
    g.busy = busy

    def nope(*a, **k):
        LOG["google_calls"].append(("WRITE/API", a))
        raise PermissionError("stub: no Google calls in this test")
    g.api = g.save_draft = g.build_mail = g.read_mail = nope
    g._local = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone()
    sys.modules["app.google"] = g

    llm = types.ModuleType("app.llm")

    class Preempted(Exception):
        pass
    llm.Preempted = Preempted
    llm.STATE = {"status": "ready", "warming": False}
    llm.PAUSED = {"why": ""}

    def json_call(prompt, max_tokens=700, purpose="side"):
        """Same request as app.llm.json_call, sent straight to the running llama-server (no start/stop, slot 2)."""
        if not AI["on"] or AI["fail"]:
            raise RuntimeError("Qwen4 not used in this step")
        body = {"messages": [{"role": "user", "content": prompt}], "stream": False, "cache_prompt": True,
                "reasoning_effort": "off", "id_slot": 2, "response_format": {"type": "json_object"},
                "temperature": 0, "max_tokens": max_tokens}
        req = urllib.request.Request(LLAMA + "/v1/chat/completions", data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        t = time.time()
        with urllib.request.urlopen(req, timeout=900) as r:
            out = json.loads(r.read())
        text = ((out.get("choices") or [{}])[0].get("message") or {}).get("content") or "{}"
        LOG["llm"].append((purpose, round(time.time() - t, 1), text[:600]))
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {}
    llm.json_call = json_call
    llm.chat = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("chat() not used in this test"))
    sys.modules["app.llm"] = llm

    n = types.ModuleType("app.notify")
    n.popup = lambda key, title, lines=(), buttons=(), **k: LOG["popups"].append(
        {"key": key, "title": title, "lines": list(lines), "buttons": list(buttons), **k})
    n.close_popup = lambda key: LOG["closed"].append(key)
    sys.modules["app.notify"] = n

    t = types.ModuleType("app.telegram")
    t.configured = lambda: False
    t.send = lambda *a, **k: LOG["tg"].append(a)

    def decide(*a, **k):
        raise AssertionError("nothing may be approved in this test")
    t.decide = decide
    sys.modules["app.telegram"] = t

    w = types.ModuleType("app.watcher")
    w.settings = lambda: {"on": True, "prefs": {}}
    sys.modules["app.watcher"] = w


install_stubs()
from app import config, db, planner, spotter  # noqa: E402

config.now = lambda: WORLD["now"]
config.log = lambda *parts: LOG.setdefault("applog", []).append(" ".join(str(p) for p in parts))
spotter.time = types.SimpleNamespace(time=time.time, sleep=lambda s: None)   # no 8 s retry waits


# ---------------------------------------------------------------- helpers
def iso(s):
    return datetime.fromisoformat(s)


def set_world(w):
    spec = SPEC["worlds"][w]
    WORLD["now"] = iso(spec["now"]).astimezone()          # like Windows: a FIXED offset for "now"
    CAL["timed"] = [(iso(a), iso(b), t) for a, b, t in spec["busy"]]
    CAL["all_day"] = [(d, t) for d, t in spec["all_day"]]
    planner._cal.update(t=0.0, start=None, end=None, timed=[], all_day=[])


def reset_db():
    for tbl in ("findings", "actions"):
        db.run(f"DELETE FROM {tbl}")
    db.kv_set("pings_told", {})
    spotter._recent.clear()
    while not spotter._q.empty():
        spotter._q.get_nowait()


def local(dt):
    """The true wall clock on this (Pacific) PC for an instant: DST-correct."""
    return dt.astimezone()


def hm(dt):
    return dt.strftime("%I:%M%p").lstrip("0").lower().replace(":00", "")


def fmt(dt):
    return local(dt).strftime("%a %b %d ").replace(" 0", " ") + hm(local(dt))


LABEL_RX = re.compile(r"^\w{3} \w{3} \d{1,2} (\d{1,2})(?::(\d{2}))?(am|pm)")


def judge_times(times, case, world):
    """Problems with a list of offered times [{"start","end","label"}]; empty list = all good."""
    probs = []
    wins = [(iso(a), iso(b)) for a, b in case.get("windows") or []]
    ooo = {d for d, _ in SPEC["worlds"][world]["all_day"]}
    for t in times:
        s, e = iso(t["start"]), iso(t["end"])
        tag = fmt(s)
        if wins and not case.get("allow_outside") and not any(a <= s and e <= b for a, b in wins):
            probs.append(f"{tag} is outside what they offered")
        for bs, be, title in CAL["timed"]:
            if s < be and e > bs:
                probs.append(f"{tag} clashes with '{title}'")
        if local(s).strftime("%Y-%m-%d") in ooo:
            probs.append(f"{tag} is on an all-day 'Out of office' day")
        if case.get("duration") and round((e - s).total_seconds() / 60) != case["duration"]:
            probs.append(f"{tag} is {round((e - s).total_seconds() / 60)} min, they asked for {case['duration']}")
        m = LABEL_RX.match(t.get("label") or "")
        if m:
            h = int(m.group(1)) % 12 + (12 if m.group(3) == "pm" else 0)
            shown = (h, int(m.group(2) or 0))
            true = (local(s).hour, local(s).minute)
            if shown != true:
                probs.append(f"card says '{m.group(0)}' but that slot really starts {hm(local(s))} your time")
        if s < WORLD["now"]:
            probs.append(f"{tag} is in the past")
    return probs


def plan_summary(times):
    return "; ".join(t.get("label", "?") for t in times) or "(no times)"


# ---------------------------------------------------------------- run the chat cases
AI["on"] = (not NO_AI) and _ai_alive()
print(f"Qwen4 live: {'yes' if AI['on'] else 'no (rules + perfect-read layer only)'}   temp copy: {ROOT}\n")
rows = []
cases = [c for c in SPEC["cases"] if not ARGS or c["id"] in ARGS]

for case in cases:
    if not case.get("after") or not any(r["id"] == case["after"] for r in rows):
        reset_db()
    set_world(case["world"])
    LOG["popups"].clear()
    n_find0 = db.q("SELECT COUNT(*) n FROM findings WHERE kind='schedule_request'", one=True)["n"]
    item_txt = case["thread"]
    res = {"id": case["id"], "name": case["name"], "expect": case["expect"], "notes": []}

    # 1. rules
    hit = spotter.feed(item_txt, "chrome.exe", "Messaging - Google Chrome", item_txt)
    res["rules"] = hit
    item = spotter._q.get_nowait()[2] if hit else {
        "snippet": item_txt, "app": "chrome.exe", "title": "Messaging - Google Chrome", "kinds": [],
        "ts": WORLD["now"].strftime("%Y-%m-%d %H:%M"), "pkey": None}

    # 2. Qwen4 (also when the rules missed, for diagnosis only: in real use Qwen4 never sees those)
    res["read"], res["ai_times"], res["ai_reply"], res["ai_popups"] = None, [], "", 0
    if AI["on"]:
        try:
            found = spotter._merge(spotter.read_snippet(dict(item)))
            res["read"] = found
            for it in found:
                spotter.handle(dict(it), dict(item))
        except Exception as e:
            res["notes"].append(f"Qwen4 step error: {type(e).__name__}: {e}")
            if isinstance(e, (urllib.error.URLError, ConnectionError, TimeoutError)):
                res["ai_down"] = True
        new = db.q("SELECT * FROM findings WHERE kind='schedule_request' ORDER BY id")[n_find0:]
        for r in new:
            d = json.loads(r["details"] or "{}")
            res["ai_times"] += d.get("times") or []
            res["ai_reply"] = d.get("reply") or res["ai_reply"]
            res["ai_with"] = d.get("with")
            res["ai_their_tz"] = d.get("their_tz")
        res["ai_cards"] = len(new)
        res["ai_popups"] = sum(1 for p in LOG["popups"] if "wants to meet" in p["title"])
        if not hit:
            res["notes"].append("rules missed it, so in real use Qwen4 never reads this")

    # 3. perfect read -> planner.suggest only (no card, no Qwen4)
    res["ideal_times"], res["ideal_reply"] = [], ""
    if case.get("ideal"):
        AI["fail"] = True
        try:
            plan = planner.suggest(dict(case["ideal"]), dict(item))
            res["ideal_times"], res["ideal_reply"], res["ideal_their_tz"] = plan["times"], plan["reply"], plan["their_tz"]
        except Exception as e:
            res["notes"].append(f"planner error: {type(e).__name__}: {e}")
        AI["fail"] = False

    # verdicts
    def verdict_detect(times, cards, their_tz):
        if not cards:
            return "FAIL", "no card"
        if not times:
            return ("PASS" if case.get("allow_outside") else "FAIL"), "card but no times"
        p = judge_times(times, case, case["world"])
        if case.get("their_tz") and not their_tz:
            p.append("times not shown in their time zone")
        return ("FAIL" if p else "PASS"), "; ".join(p)

    if case["expect"] == "detect":
        if AI["on"]:
            v, why = verdict_detect(res["ai_times"], res.get("ai_cards", 0), res.get("ai_their_tz"))
            if not hit:
                why = f"rules step never passed it to Qwen4 (Qwen4 alone would be {v}{': ' + why if why else ''})"
                v = "FAIL"
            res["ai_verdict"], res["ai_why"] = v, why
        v, why = verdict_detect(res["ideal_times"], 1, res.get("ideal_their_tz"))
        res["ideal_verdict"], res["ideal_why"] = v, why
    elif case["expect"] == "none":
        if AI["on"]:
            bad = hit and res.get("ai_cards", 0) > 0
            res["ai_verdict"] = "FAIL" if bad else "PASS"
            res["ai_why"] = ("made a 'wants to meet' card" + (f" with '{res.get('ai_with')}'" if res.get("ai_with") else "")) if bad \
                else ("rules did not trigger" if not hit else "Qwen4 found nothing to schedule")
        else:
            res["ai_verdict"], res["ai_why"] = ("PASS", "rules did not trigger") if not hit else ("?", "rules triggered; needs Qwen4 to tell")
    elif case["expect"] == "no_double":
        if AI["on"]:
            res["ai_verdict"] = "FAIL" if res.get("ai_cards", 0) or res["ai_popups"] else "PASS"
            res["ai_why"] = f"{res.get('ai_cards', 0)} extra card(s), {res['ai_popups']} extra popup(s)" if res["ai_verdict"] == "FAIL" \
                else ("no new card" + ("" if hit else " (rules did not re-trigger)"))
        # perfect-read layer: same request, different wording -> does handle() make a second card?
        AI["fail"] = True
        n0 = db.q("SELECT COUNT(*) n FROM findings WHERE kind='schedule_request'", one=True)["n"]
        first = dict(next(c for c in SPEC["cases"] if c["id"] == case["after"])["ideal"])
        if n0 == 0:                                   # no Qwen4 run: put the first request in through handle() too
            spotter.handle(dict(first), dict(item))
            n0 = db.q("SELECT COUNT(*) n FROM findings WHERE kind='schedule_request'", one=True)["n"]
        p0 = len(LOG["popups"])
        spotter.handle(dict(case["ideal"]), dict(item))
        n1 = db.q("SELECT COUNT(*) n FROM findings WHERE kind='schedule_request'", one=True)["n"]
        AI["fail"] = False
        res["ideal_verdict"] = "FAIL" if n1 > n0 else "PASS"
        res["ideal_why"] = (f"reworded request ('{case['ideal']['title']}' vs '{first['title']}') made a 2nd card "
                            f"and {len(LOG['popups']) - p0} popup(s)") if n1 > n0 else "no 2nd card"
    if res.get("ai_down"):                          # Qwen4 went away mid-run: say so, don't pass or fail it
        res["ai_verdict"], res["ai_why"] = "NOT RUN", "Qwen4 was offline"
    rows.append(res)
    print(f"[{case['id']}] {case['name']}")
    print(f"   rules passed it on: {hit}")
    if res["read"] is not None:
        print(f"   Qwen4 read: {json.dumps(res['read'], ensure_ascii=False)[:500]}")
        print(f"   Qwen4 card times: {plan_summary(res['ai_times'])}")
        if res["ai_reply"]:
            print(f"   Qwen4 reply: {res['ai_reply']}")
    if case.get("ideal") and case["expect"] == "detect":
        print(f"   perfect-read times: {plan_summary(res['ideal_times'])}")
        print(f"   perfect-read reply: {res['ideal_reply']}")
    for k in ("ai", "ideal"):
        if res.get(f"{k}_verdict"):
            print(f"   {k:5} -> {res[k + '_verdict']}  {res.get(k + '_why') or ''}")
    for n in res["notes"]:
        print(f"   note: {n}")
    print()

# ---------------------------------------------------------------- Ctrl+Alt+C (planner.event_from_text)
erows = []
if AI["on"]:
    for case in [c for c in SPEC["event_cases"] if not ARGS or c["id"] in ARGS]:
        reset_db()
        set_world(case["world"])
        try:
            r = planner.event_from_text(case["text"])
        except Exception as e:
            r = {"ok": False, "action_id": None, "message": f"error {type(e).__name__}: {e}"}
        args = db.action(r["action_id"])["args"] if r.get("action_id") else None
        args = json.loads(args) if isinstance(args, str) else args
        if "URLError" in r["message"] or "refused" in r["message"]:
            v, why = "NOT RUN", "Qwen4 was offline"
        elif case["start"]:
            want = iso(case["start"])
            if not args:
                v, why = "FAIL", f"no card: {r['message']}"
            else:
                got = iso(args["start"])
                p = []
                if got != want:
                    p.append(f"start {fmt(got)} but should be {fmt(want)}")
                if case.get("duration") and args.get("end"):
                    mins = round((iso(args["end"]) - got).total_seconds() / 60)
                    if mins != case["duration"]:
                        p.append(f"{mins} min, text says {case['duration']}")
                if re.search(r"robin", args["title"], re.I):
                    p.append("title names you")
                v, why = ("FAIL" if p else "PASS"), "; ".join(p)
        else:
            if not args:
                v, why = "PASS", f"no card ({r['message']})"
            else:
                got = iso(args["start"])
                inside = any(iso(a) <= got < iso(b) for a, b in case["windows"])
                v = "WARN" if inside else "FAIL"
                why = f"made a card for {fmt(got)} though no time was agreed" + ("" if inside else " (not even inside their ranges)")
        erows.append({"id": case["id"], "name": case["name"], "v": v, "why": why,
                      "got": (fmt(iso(args["start"])) + f" '{args['title']}'") if args else r["message"]})
        print(f"[{case['id']}] {case['name']}\n   got: {erows[-1]['got']}\n   -> {v}  {why}\n")

# ---------------------------------------------------------------- summary
assert not [c for c in LOG["google_calls"] if c[0] != "busy"], "a Google call other than busy() happened"
print("=" * 100)
print(f"{'case':5} {'expected':10} {'Qwen4 flow':10} {'perfect read':12} what went wrong")
for r in rows:
    print(f"{r['id']:5} {r['expect']:10} {r.get('ai_verdict', '-'):10} {r.get('ideal_verdict', '-'):12} "
          f"{(r.get('ai_why') or '')[:90]}")
    if r.get("ideal_why"):
        print(f"{'':41} perfect read: {r['ideal_why'][:120]}")
for r in erows:
    print(f"{r['id']:5} {'event':10} {r['v']:10} {'-':12} {r['why'][:90]}")
fails = sum(1 for r in rows for k in ("ai_verdict", "ideal_verdict") if r.get(k) == "FAIL") + sum(r["v"] == "FAIL" for r in erows)
print(f"\n{fails} failing checks. Qwen4 calls: {len(LOG['llm'])} ({sum(x[1] for x in LOG['llm']):.0f} s). "
      f"Google writes: 0. Approvals: 0.")
out = os.environ.get("COFFEE_RESULTS")
if out:
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"rows": rows, "events": erows, "llm": LOG["llm"]}, f, ensure_ascii=False, indent=1, default=str)
shutil.rmtree(ROOT, ignore_errors=True)
