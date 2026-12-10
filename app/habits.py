"""Habits: the Secretary learns how the user likes to schedule things, from
- the last 3 months of their calendar (read-only),
- their PC activity (Autopilot's app log: when they're usually on the PC),
- their taps (Hold / Ignore / Approve / Cancel / thumbs up / thumbs down on suggestions),
- habits they type in themselves.
The code turns these into small statistics; Qwen4 turns the statistics into plain sentences, each with a rule the time
picker can follow. New habits are only PROPOSED: the user confirms (or rejects / edits) each one; only confirmed habits
are used. It re-learns after every few taps and about once a day, so it adapts quickly."""
import json
import re
import statistics
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from . import config, db

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
RULE_TYPES = {
    "day_window": "on these days, plans fit between earliest and latest: {days, earliest HH:MM, latest HH:MM}",
    "avoid": "keep this time free on these days: {days, from HH:MM, to HH:MM}",
    "buffer": "gap to leave between events: {minutes}",
    "duration": "plans whose title has this word usually last: {keyword, minutes}",
    "prefer": "plans whose title has this word are best at: {keyword, days, from HH:MM, to HH:MM}",
    "fixed": "a regular commitment (not to schedule over): {title, days, from HH:MM, to HH:MM}",
    "note": "anything else worth knowing (not used by the time picker): {}",
}
STATE = {"status": "idle", "last": None, "detail": ""}
_lock = threading.Lock()
LEARN_AFTER_TAPS = 3


# ---------------------------------------------------------------- feedback (the user's taps)
def log_feedback(kind, finding=None, details=None):
    """kind: hold | ignore | approve | cancel | up | down."""
    db.run("INSERT INTO feedback(ts, finding, kind, details) VALUES(?,?,?,?)",
           (config.now().strftime("%Y-%m-%d %H:%M"), finding, kind, json.dumps(details or {}, ensure_ascii=False)))
    since = db.kv_get("habits_taps_since_learn", 0) + 1
    db.kv_set("habits_taps_since_learn", since)
    if since >= LEARN_AFTER_TAPS and time.time() - (db.kv_get("habits_learned_at", 0) or 0) > 2 * 3600:
        learn_soon()                       # learns quickly from taps, but at most every 2 hours


def thumbs(fid, up):
    r = db.q("SELECT kind, title, details FROM findings WHERE id=?", (int(fid),), one=True)
    if not r:
        return False
    d = json.loads(r["details"] or "{}")
    log_feedback("up" if up else "down", int(fid), {"kind": r["kind"], "title": r["title"],
                                                     "times": [t["label"] for t in d.get("times") or []]})
    db.run("UPDATE findings SET details=json_set(details, '$.thumb', ?) WHERE id=?", ("up" if up else "down", int(fid)))
    return True


# ---------------------------------------------------------------- statistics
def _hm(t):
    return t.strftime("%H:%M")


def _med(xs):
    return statistics.median(xs) if xs else None


def _mins(t):
    return t.hour * 60 + t.minute


def _clock(m):
    m = int(round(m / 15.0) * 15) % (24 * 60)
    return f"{m // 60:02d}:{m % 60:02d}"


def _norm_title(t):
    t = re.sub(r"\d+", "#", (t or "").lower())
    return re.sub(r"[^a-z#& ]+", " ", t).strip()[:60]


def calendar_stats(days=90):
    from . import google
    if not google.status()["connected"]:
        return {"note": "Google isn't connected"}
    now = config.now()
    start = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    timed, all_day = google.busy(start, now)
    timed = [x for x in timed if (x[1] - x[0]) < timedelta(hours=14)]
    by_day = defaultdict(list)
    for s, e, t in timed:
        by_day[s.date()].append((s, e, t))
    wd = {d: {"first": [], "last": [], "busy_days": 0} for d in DAYS}
    gaps = []
    for day, evs in by_day.items():
        evs.sort()
        name = DAYS[day.weekday()]
        wd[name]["first"].append(_mins(evs[0][0]))
        wd[name]["last"].append(_mins(max(e for _, e, _ in evs)))
        wd[name]["busy_days"] += 1
        for (s1, e1, _), (s2, _, _) in zip(evs, evs[1:]):
            g = (s2 - e1).total_seconds() / 60
            if 0 <= g <= 180:
                gaps.append(g)
    weeks = max(1, round(days / 7))
    per_day = {d: {"days_with_events": f"{v['busy_days']} of ~{weeks}",
                   "usual_first_start": _clock(_med(v["first"])) if v["first"] else None,
                   "earliest_start": _clock(min(v["first"])) if v["first"] else None,
                   "usual_last_end": _clock(_med(v["last"])) if v["last"] else None,
                   "latest_end": _clock(max(v["last"])) if v["last"] else None} for d, v in wd.items()}
    groups = defaultdict(list)                       # same kind of event: durations and times
    for s, e, t in timed:
        groups[_norm_title(t)].append((s, e))
    kinds = []
    for title, xs in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:40]:
        if not title:
            continue
        slots = Counter((DAYS[s.weekday()], _hm(s)) for s, _ in xs)
        (top_day, top_time), top_n = slots.most_common(1)[0]
        kinds.append({"title": title, "times_seen": len(xs),
                      "usual_minutes": int(_med([(e - s).total_seconds() / 60 for s, e in xs])),
                      "usual_hours": f"{_clock(_med([_mins(s) for s, _ in xs]))}",
                      "most_common_slot": f"{top_day} {top_time} ({top_n}x)",
                      "weekdays": dict(Counter(DAYS[s.weekday()] for s, _ in xs))})
    return {"range": f"last {days} days", "events": len(timed), "per_weekday": per_day,
            "usual_gap_between_events_min": int(_med(gaps)) if gaps else None, "kinds_of_events": kinds,
            "all_day_events": len(all_day)}


def pc_stats(days=30):
    since = (config.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    rows = db.q("SELECT start, end FROM activity WHERE start >= ? AND app != '(away)' AND seconds > 60", (since,))
    first, last = defaultdict(lambda: 24 * 60), defaultdict(int)
    for r in rows:
        s, e = datetime.fromisoformat(r["start"]), datetime.fromisoformat(r["end"])
        k = s.date()
        first[k] = min(first[k], _mins(s))
        last[k] = max(last[k], _mins(e) if e.date() == k else 24 * 60 - 1)
    if not first:
        return {"note": "no PC activity recorded yet (Autopilot off or just started)"}
    by = defaultdict(lambda: {"first": [], "last": []})
    for k in first:
        by[DAYS[k.weekday()]]["first"].append(first[k])
        by[DAYS[k.weekday()]]["last"].append(last[k])
    return {"days_recorded": len(first),
            "per_weekday": {d: {"usually_first_on_pc": _clock(_med(v["first"])), "usually_last_on_pc": _clock(_med(v["last"]))}
                            for d, v in by.items()}}


def feedback_stats(limit=60):
    rows = db.q("SELECT ts, kind, details FROM feedback ORDER BY id DESC LIMIT ?", (limit,))
    return [{"when": r["ts"], "tap": r["kind"], **json.loads(r["details"] or "{}")} for r in rows]


# ---------------------------------------------------------------- learning
def _valid(rule):
    if not isinstance(rule, dict) or rule.get("type") not in RULE_TYPES:
        return None
    t = rule["type"]
    hm = lambda v: v if isinstance(v, str) and re.fullmatch(r"\d{2}:\d{2}", v) else None
    days = [d for d in (rule.get("days") or []) if d in DAYS]
    if t == "day_window" and days and hm(rule.get("earliest")) and hm(rule.get("latest")):
        return {"type": t, "days": days, "earliest": rule["earliest"], "latest": rule["latest"]}
    if t in ("avoid", "fixed") and days and hm(rule.get("from")) and hm(rule.get("to")):
        out = {"type": t, "days": days, "from": rule["from"], "to": rule["to"]}
        if t == "fixed":
            out["title"] = str(rule.get("title") or "")[:80]
        return out
    if t == "buffer" and str(rule.get("minutes", "")).isdigit():
        return {"type": t, "minutes": max(0, min(240, int(rule["minutes"])))}
    if t == "duration" and rule.get("keyword") and str(rule.get("minutes", "")).isdigit():
        return {"type": t, "keyword": str(rule["keyword"]).lower()[:30], "minutes": max(10, min(600, int(rule["minutes"])))}
    if t == "prefer" and rule.get("keyword") and hm(rule.get("from")) and hm(rule.get("to")):
        return {"type": t, "keyword": str(rule["keyword"]).lower()[:30], "days": days or DAYS,
                "from": rule["from"], "to": rule["to"]}
    if t == "note":
        return {"type": t}
    return None


def _key(rule, text):
    t = rule["type"]
    if t == "day_window":
        return f"day_window|{','.join(rule['days'])}"
    if t in ("avoid", "fixed"):
        return f"{t}|{','.join(rule['days'])}|{rule['from']}"
    if t == "buffer":
        return "buffer"
    if t in ("duration", "prefer"):
        return f"{t}|{rule['keyword']}"
    return "note|" + re.sub(r"[^a-z]+", " ", text.lower()).strip()[:60]


def all_habits(status=None):
    rows = db.q("SELECT * FROM habits" + (" WHERE status=?" if status else "") + " ORDER BY status, id",
                (status,) if status else ())
    for r in rows:
        r["rule"] = json.loads(r["rule"] or "{}")
    return rows


def _m(v):
    try:
        h, m = map(int, str(v).split(":"))
        return h * 60 + m
    except ValueError:
        return None


def _same(a, b):
    """True if two rules say (nearly) the same thing, so a re-learn doesn't propose it again."""
    if a.get("type") != b.get("type"):
        return False
    t = a["type"]
    if t in ("buffer",):
        return True
    if t in ("duration", "prefer") and a.get("keyword") != b.get("keyword"):
        return False
    if t in ("day_window", "avoid", "fixed", "prefer"):
        if not set(a.get("days") or []) & set(b.get("days") or []):
            return False
        f = "earliest" if t == "day_window" else "from"
        x, y = _m(a.get(f)), _m(b.get(f))
        return x is not None and y is not None and abs(x - y) <= 60
    return t != "note"


def _upsert(text, rule, evidence, status="proposed"):
    """Saves a habit. A proposal that matches (nearly) any habit already kept, proposed or turned down is skipped, so
    re-learning never repeats itself and never un-keeps a kept habit."""
    key = _key(rule, text)
    now = config.now().strftime("%Y-%m-%d %H:%M")
    if status == "proposed":
        for h in all_habits():
            if h["key"] == key or _same(rule, h["rule"]) or h["text"].strip().lower() == text.strip().lower():
                return None
    old = db.q("SELECT * FROM habits WHERE key=?", (key,), one=True)
    if old:
        db.run("UPDATE habits SET text=?, rule=?, evidence=?, status=?, updated=? WHERE id=?",
               (text, json.dumps(rule), evidence, status, now, old["id"]))
        return old["id"]
    return db.run("INSERT INTO habits(key, text, rule, evidence, status, created, updated) VALUES(?,?,?,?,?,?,?)",
                  (key, text, json.dumps(rule), evidence, status, now, now))


def learn():
    """Re-learn habits now. Returns the ids of new or changed proposals."""
    from . import llm
    with _lock:
        STATE.update(status="reading your calendar", detail="")
        cal = calendar_stats()
        STATE["status"] = "reading your PC activity and taps"
        pc, fb = pc_stats(), feedback_stats()
        known = [{"habit": h["text"], "status": h["status"]} for h in all_habits()]
        STATE["status"] = "thinking (Qwen4)"
        prompt = f"""You learn a person's scheduling habits so their assistant can suggest good times for plans.
Below: statistics from the last 3 months of their calendar, when they're on their PC, and how they reacted to suggested
times (hold = they took that time, ignore/cancel/down = they didn't like it, up = they liked it).
Propose habits that are clearly supported (even a few consistent examples are enough; be quick to learn, but don't
invent). Learn from the taps especially: if they ignore or thumb down mornings, that's a habit. Write each habit as one
short plain sentence to the user ("You usually...", "You keep ... free") and give the evidence in a few words.
Each habit needs a rule of one of these types:
{json.dumps(RULE_TYPES, indent=1)}
Days are Mon Tue Wed Thu Fri Sat Sun; times are HH:MM 24h. Up to 12 habits. Don't repeat these already known ones
(a CHANGED version of a confirmed one is fine):
{json.dumps(known, ensure_ascii=False)}

CALENDAR: {json.dumps(cal, ensure_ascii=False)}
PC: {json.dumps(pc, ensure_ascii=False)}
TAPS (newest first): {json.dumps(fb, ensure_ascii=False)}

JSON only: {{"habits": [{{"text": "...", "evidence": "...", "rule": {{"type": "...", ...}}}}]}}"""
        try:
            r = llm.json_call(prompt, max_tokens=1600, purpose="autopilot")
        except Exception as e:
            STATE.update(status="idle", detail=f"couldn't learn: {e}")
            raise
        new = []
        for h in (r.get("habits") or [])[:12]:
            rule = _valid((h or {}).get("rule"))
            text = str((h or {}).get("text") or "").strip()[:200]
            if rule and text:
                hid = _upsert(text, rule, str(h.get("evidence") or "")[:200])
                if hid:
                    new.append(hid)
        db.kv_set("habits_taps_since_learn", 0)
        db.kv_set("habits_learned_at", time.time())
        STATE.update(status="idle", last=config.now().strftime("%a %I:%M %p").replace(" 0", " "),
                     detail=f"{len(new)} new or changed")
        config.log(f"habits: learned, {len(new)} new or changed")
        if new:
            _tell(new)
        return new


def _tell(ids):
    """New proposals: ONE Telegram message and one PC notification (never one per habit)."""
    from . import notify, telegram
    hs = [h for h in (db.q("SELECT id, text FROM habits WHERE id=?", (i,), one=True) for i in ids) if h]
    if not hs:
        return
    notify.show(f"I noticed {len(hs)} new habit{'s' if len(hs) > 1 else ''}",
                ["; ".join(h["text"] for h in hs[:3])[:200], "Open the Inbox to keep or skip them"], [("Review", "open")],
                tag="habits")
    if telegram.configured():
        telegram.send(f"🧠 I noticed {len(hs)} new habit{'s' if len(hs) > 1 else ''} (only kept ones are used):\n"
                      + "\n".join(f"• {h['text']}" for h in hs),
                      buttons=[("✓ Keep all", "habk:" + ",".join(str(h["id"]) for h in hs)),
                               ("✕ Skip all", "habx:" + ",".join(str(h["id"]) for h in hs))], silent=True)


_soon = threading.Event()


def learn_soon():
    _soon.set()


def worker():
    """Learns once a day (or when the app starts and it's been a day), and soon after every few taps."""
    time.sleep(120)                                    # let Qwen4 warm up first
    while True:
        due = time.time() - (db.kv_get("habits_learned_at", 0) or 0) > 20 * 3600
        if due or _soon.is_set():
            _soon.clear()
            from . import imagegen, llm, watcher
            if watcher.settings()["on"] and imagegen.STATE["status"] == "off" and not llm.PAUSED["why"]:
                try:
                    learn()
                except Exception as e:
                    config.log("habits: learning failed:", type(e).__name__, e)
                    db.kv_set("habits_learned_at", time.time() - 19 * 3600)   # try again in about an hour
        _soon.wait(300)


# ---------------------------------------------------------------- the user's decisions
def decide(hid, keep):
    db.run("UPDATE habits SET status=?, updated=? WHERE id=?",
           ("confirmed" if keep else "rejected", config.now().strftime("%Y-%m-%d %H:%M"), int(hid)))


def remove(hid):
    db.run("DELETE FROM habits WHERE id=?", (int(hid),))


def from_text(text, hid=None):
    """The user typed or edited a habit: Qwen4 turns the sentence into a rule. It's confirmed (the user wrote it)."""
    from . import llm
    text = (text or "").strip()[:300]
    if not text:
        raise ValueError("Type the habit first.")
    r = llm.json_call(f"""Turn this scheduling habit into a rule. Rule types:
{json.dumps(RULE_TYPES, indent=1)}
Days are Mon Tue Wed Thu Fri Sat Sun; times HH:MM 24h. If it doesn't fit a type, use "note".
Habit: "{text}"
JSON only: {{"text": "the habit as one short sentence to the user (You ...)", "rule": {{"type": "...", ...}}}}""",
                      max_tokens=300, purpose="quick")
    rule = _valid(r.get("rule")) or {"type": "note"}
    clean = str(r.get("text") or text).strip()[:200]
    if hid:
        db.run("UPDATE habits SET key=?, text=?, rule=?, status='confirmed', updated=? WHERE id=?",
               (_key(rule, clean) + f"#{hid}", clean, json.dumps(rule), config.now().strftime("%Y-%m-%d %H:%M"), int(hid)))
        return int(hid)
    return _upsert(clean, rule, "you told me", status="confirmed")


# ---------------------------------------------------------------- used by the time picker
def confirmed_rules():
    return [h["rule"] for h in all_habits("confirmed")]


def confirmed_text():
    return [h["text"] for h in all_habits("confirmed")]
