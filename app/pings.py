"""Ping center: one shared log of what the user was already told, so nothing about the same thing pings twice.

- Deadlines (9 AM briefing, deadline radar, the day-before nudge, Canvas alerts): recently_told() = mentioned in the
  last 4 hours.
- Events: ONE reminder per event (meetings.py sends it: time, leave-by, who's coming, join link, all on one card).
  should_ping(topic, kind, when) says no to every other "in 1 hour / in 10 min / join now" ping for that event.
- New finds (Autopilot / email): same_thing() checks a new event or deadline against the last 14 days of findings,
  the calendar and dismissed cards. Cheap word + date match first; only borderline cases ask Qwen4 (one short call).
- Learning: Approve / No on cards is counted per app. An app whose cards the user keeps dismissing gets quiet():
  its finds still go to the Inbox, but without a popup or Telegram ping.
Everything here is plain code on small lists stored in db.kv (no threads, no loops)."""
import re
import threading
import time
from datetime import date, datetime, timedelta

from . import db

KEY = "pings_told"                      # topic|class|day -> time told
LEARN_KEY = "pings_learn"               # app -> list of [time, "yes"/"no"]
KEEP = 3 * 24 * 3600                    # forget mentions older than 3 days
WINDOW = 4 * 3600                       # "already told" (deadlines) = within the last 4 hours
_lock = threading.Lock()

# Every "this event is about to start" ping counts as THE reminder for that event; only the first one goes out.
REMIND = {"remind", "prep", "leave", "join", "brief_1h", "event_60", "event_30", "soon"}


def topic(title):
    """Same deadline, whatever the source calls it: 'Due: Lab 4 report' == 'Lab 4 Report'."""
    t = re.sub(r"^\s*due:\s*", "", str(title or ""), flags=re.I)
    return re.sub(r"[^a-z0-9]", "", t.lower())[:40]


def _cls(kind):
    return "remind" if kind in REMIND else (kind or "deadline")


def _day(when):
    if isinstance(when, datetime):
        return when.strftime("%Y-%m-%d")
    if isinstance(when, date):
        return when.isoformat()
    return str(when or "")[:10]


def _load():
    told = db.kv_get(KEY) or {}
    now = time.time()
    return {k: v for k, v in told.items() if isinstance(v, (int, float)) and now - v < KEEP}


def told(*titles, kind="deadline", when=None):
    """Record that these were just mentioned to the user (kind: deadline, remind, brief_am, after...)."""
    with _lock:
        d, now = _load(), time.time()
        for t in titles:
            k = topic(t)
            if k:
                d[k] = now                                        # plain topic: what recently_told() reads
                if kind != "deadline" or when:
                    d[f"{k}|{_cls(kind)}|{_day(when)}"] = now
        db.kv_set(KEY, d)


def recently_told(title, window=WINDOW):
    k = topic(title)
    return bool(k) and time.time() - _load().get(k, 0) < window


def should_ping(title, kind, when=None):
    """True if a ping of this kind about this thing hasn't gone out yet. Doesn't record: call told() after pinging
    (or use claim(), which does both).
    kind: "remind" (the one pre-event card; prep/leave/join/brief_1h/event_60/event_30 count as the same),
          "brief_1h" (always no while meeting reminders are on: the reminder already says who's coming),
          "brief_am" (morning heads-up; no if the event starts within 2 hours: the reminder covers it),
          "after" ("How did it go?"), "deadline" (no if mentioned in the last 4 hours), "find" (a new card)."""
    k = topic(title)
    if not k:
        return True
    d = _load()
    if kind == "brief_1h" and _meetings_on():
        return False
    if kind == "deadline":
        return time.time() - d.get(k, 0) >= WINDOW
    if kind == "brief_am" and isinstance(when, datetime):
        now = datetime.now(when.tzinfo) if when.tzinfo else datetime.now()
        if timedelta(0) <= when - now <= timedelta(hours=2):
            return False
        if f"{k}|remind|{_day(when)}" in d:
            return False
    return f"{k}|{_cls(kind)}|{_day(when)}" not in d


def claim(title, kind, when=None):
    """should_ping + told in one step (thread-safe): True means "go ahead, you're the one ping"."""
    with _lock:
        k = topic(title)
        if not k:
            return True
        ok = should_ping(title, kind, when)
        if ok:
            d = _load()
            d[k] = time.time()
            d[f"{k}|{_cls(kind)}|{_day(when)}"] = time.time()
            db.kv_set(KEY, d)
        return ok


def _meetings_on():
    try:
        from . import meetings
        return bool(meetings.settings()["on"])
    except Exception:
        return False


# ---------------------------------------------------------------- learning from Approve / No, per app
def source(app):
    """'chrome.exe' / 'Google Chrome' / 'Gmail' -> one short name per app."""
    a = re.sub(r"\.exe$", "", str(app or "").lower().strip())
    return re.sub(r"[^a-z0-9]+", "", a)[:30] or "unknown"


def learn(app, decision):
    """decision: "yes" (approved / held) or "no" (dismissed / cancelled)."""
    if decision not in ("yes", "no"):
        return
    with _lock:
        d = db.kv_get(LEARN_KEY) or {}
        s = source(app)
        cut = time.time() - 30 * 86400
        d[s] = [x for x in d.get(s, []) if x[0] > cut][-19:] + [[time.time(), decision]]
        db.kv_set(LEARN_KEY, d)


def quiet(app):
    """True if the user dismissed most cards from this app lately (3+ "no" and at least 3 of every 4): its new finds
    go to the Inbox without a popup. One Approve from there tips it back."""
    xs = (db.kv_get(LEARN_KEY) or {}).get(source(app), [])
    cut = time.time() - 30 * 86400
    no = sum(1 for t, v in xs if t > cut and v == "no")
    yes = sum(1 for t, v in xs if t > cut and v == "yes")
    return no >= 3 and no > 3 * yes


# ---------------------------------------------------------------- "is this the same thing?"
STOP = set("the a an and or of to for with in on at my your our me you we is are be due by from this that it its "
           "about new event meeting reminder deadline please".split())
NUMS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
        "nine": "9", "ten": "10", "first": "1", "second": "2", "third": "3", "fourth": "4", "fifth": "5"}


def _stem(w):
    for suf in ("'s", "ing", "es", "ed", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)]
    return w


def words(t):
    """Meaningful words of a title, lightly stemmed; numbers kept separately ('Quiz 4' != 'Quiz 5')."""
    out, nums = set(), set()
    for w in re.findall(r"[a-z0-9']+", str(t or "").lower()):
        w = NUMS.get(w, w).strip("'")
        if w.isdigit():
            nums.add(str(int(w)))
        elif len(w) >= 3 and w not in STOP:
            out.add(_stem(w))
    return out, nums


def word_score(a, b):
    """0..1: how much of the shorter title is in the longer one. 0 when both have numbers and they differ."""
    (wa, na), (wb, nb) = words(a), words(b)
    if na and nb and not (na & nb):
        return 0.0
    if not wa or not wb:
        return 1.0 if (na and na == nb and not wa and not wb) else 0.0
    return len(wa & wb) / min(len(wa), len(wb))


def _as_date(w):
    if isinstance(w, datetime):
        return w.date()
    if isinstance(w, date):
        return w
    try:
        return datetime.strptime(str(w)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _as_time(w):
    """The clock time of a when, if it has one: datetime or "YYYY-MM-DD HH:MM" -> naive datetime, else None."""
    if isinstance(w, datetime):
        return w.replace(tzinfo=None) if w.tzinfo is None else w.astimezone().replace(tzinfo=None)
    m = re.match(r"(\d{4}-\d{2}-\d{2})[ T](\d{1,2}):(\d{2})", str(w or ""))
    return datetime.strptime(f"{m.group(1)} {int(m.group(2)):02d}:{m.group(3)}", "%Y-%m-%d %H:%M") if m else None


SURE_SAME, SURE_NEW = 0.75, 0.34


def same_thing(title, when, candidates, ask_ai=True):
    """Is a new find (title, when) already one of candidates [(title, when, where_from), ...]?
    Returns (verdict, match): verdict "same" | "new" | "unsure" (borderline and Qwen4 couldn't say), match = the
    candidate it matched or None. Dates more than a day apart are different things (weekly class != next week's)."""
    d0 = _as_date(when)
    border = []
    for c in candidates:
        ctitle, cwhen = c[0], c[1]
        d1 = _as_date(cwhen)
        if d0 and d1 and abs((d0 - d1).days) > 1:
            continue
        t0, t1 = _as_time(when), _as_time(cwhen)
        if t0 and t1 and abs((t0 - t1).total_seconds()) > 3 * 3600:
            continue                                     # same day, hours apart: two different things
        s = word_score(title, ctitle)
        if d0 and d1 and d0 != d1:
            s -= 0.2                                     # a day off (time zones, "due by midnight") is a weaker match
        if s >= SURE_SAME:
            return "same", c
        if s >= SURE_NEW:
            border.append((s, c))
    if not border:
        return "new", None
    border = [c for _, c in sorted(border, key=lambda x: -x[0])][:5]
    if not ask_ai:
        return "unsure", border[0]
    from . import llm
    lst = "\n".join(f"{i + 1}) {c[0]} ({_day(c[1]) or 'no date'})" for i, c in enumerate(border))
    try:
        r = llm.json_call(f"""Is the NEW item the same real-world thing as one of the KNOWN items (just worded
differently)? Same class/meeting/deadline/plan = same. Different assignment, person or occasion = not the same.
NEW: {title} ({_day(when) or 'no date'})
KNOWN:
{lst}
JSON only: {{"same": number of the matching KNOWN item, or 0}}""", max_tokens=20, purpose="autopilot")       # not "screen": that would wipe Autopilot's pre-read instructions
        n = int(r.get("same") or 0)
    except Exception:
        return "unsure", border[0]
    if 1 <= n <= len(border):
        return "same", border[n - 1]
    return "new", None


def recent_findings(days=14, kinds=("event", "deadline", "task")):
    """[(title, date, "found"|"dismissed")] from the Inbox of the last `days` days (dismissed ones included)."""
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
    try:
        rows = db.q("SELECT kind, title, status, trim(COALESCE(json_extract(details, '$.date'), '') || ' ' || "
                    "COALESCE(json_extract(details, '$.time'), '')) d FROM findings WHERE ts >= ? AND kind IN (%s)"
                    % ",".join("?" * len(kinds)), (since, *kinds))
    except Exception:
        return []
    return [(r["title"], r["d"], "dismissed" if r["status"] == "dismissed" else "found") for r in rows]
