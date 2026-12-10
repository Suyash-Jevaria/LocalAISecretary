"""Autopilot: find good meeting times. The code lists the free slots (from the calendar, inside the user's preferences);
Qwen4 then picks the 3 best and writes a short reply. Preferences live in Settings (Autopilot window) and can be changed."""
import threading
import time
from datetime import datetime, timedelta

from . import config, google, habits, llm

PREFS = {"earliest": "09:00", "latest": "22:00", "buffer_min": 30, "duration_min": 60, "days_ahead": 7,
         "no_days": []}          # e.g. ["Sun"]


def prefs():
    from . import watcher
    return {**PREFS, **(watcher.settings().get("prefs") or {})}


def _hm(s, default):
    try:
        h, m = map(int, str(s).split(":")[:2])
        return h, m
    except ValueError:
        return default


_cal = {"t": 0.0, "start": None, "end": None, "timed": [], "all_day": []}
_cal_lock = threading.Lock()
CAL_FRESH = 180                     # seconds a calendar copy is trusted (it's refreshed in the background)


def refresh_calendar():
    """Copy the next 30 days of the calendar (read-only), so finding free times takes milliseconds, not seconds."""
    now = config.now().replace(hour=0, minute=0, second=0, microsecond=0)
    timed, all_day = google.busy(now, now + timedelta(days=31))
    with _cal_lock:
        _cal.update(t=time.time(), start=now, end=now + timedelta(days=31), timed=timed, all_day=all_day)


def busy_cached(start, end):
    if not (_cal["start"] and time.time() - _cal["t"] < CAL_FRESH and start >= _cal["start"] and end <= _cal["end"]):
        if end - start <= timedelta(days=31) and start >= config.now().replace(hour=0, minute=0, second=0, microsecond=0):
            refresh_calendar()
        else:
            return google.busy(start, end)[0]
    return [x for x in _cal["timed"] if x[1] > start and x[0] < end]


def worker():
    """Keeps the calendar copy fresh while Autopilot is on (so a meeting request gets times instantly)."""
    from . import watcher
    while True:
        try:
            if watcher.settings()["on"] and google.status()["connected"] and time.time() - _cal["t"] > CAL_FRESH - 30:
                refresh_calendar()
        except Exception as e:
            config.log("planner: calendar refresh failed:", type(e).__name__)
        time.sleep(20)


def forget_calendar():
    """After the Secretary adds an event, read the calendar again next time."""
    _cal["t"] = 0.0


def free_slots(duration_min, start_day=None, end_day=None, p=None):
    """Free start times (every 30 min) that fit duration + buffer, inside the preferred hours, from the calendar."""
    p = p or prefs()
    now = config.now()
    first = max(now + timedelta(hours=2), start_day or now)
    last = end_day or (now + timedelta(days=int(p["days_ahead"])))
    last = max(last, first + timedelta(days=1))
    timed = busy_cached(first.replace(hour=0, minute=0, second=0, microsecond=0), last + timedelta(days=1))
    rules = habits.confirmed_rules()                 # the user's confirmed habits refine the general settings
    buf_min = next((r["minutes"] for r in rules if r["type"] == "buffer"), int(p["buffer_min"]))
    buf = timedelta(minutes=buf_min)
    dur = timedelta(minutes=duration_min)
    out = []
    day = first.replace(hour=0, minute=0, second=0, microsecond=0)
    while day <= last and len(out) < 300:
        name = day.strftime("%a")
        if name not in p["no_days"]:
            win = next((r for r in rules if r["type"] == "day_window" and name in r["days"]), None)
            eh, em = _hm(win["earliest"] if win else p["earliest"], (9, 0))
            lh, lm = _hm(win["latest"] if win else p["latest"], (22, 0))
            blocked = [(day.replace(hour=_hm(r["from"], (0, 0))[0], minute=_hm(r["from"], (0, 0))[1]),
                        day.replace(hour=_hm(r["to"], (0, 0))[0], minute=_hm(r["to"], (0, 0))[1]))
                       for r in rules if r["type"] in ("avoid", "fixed") and name in r["days"]]
            t = day.replace(hour=eh, minute=em)
            end_of_day = day.replace(hour=lh, minute=lm)
            while t + dur <= end_of_day:
                if t >= first and all(t + dur + buf <= s or t >= e + buf for s, e, _ in timed) \
                        and all(t + dur <= s or t >= e for s, e in blocked):
                    out.append(t)
                t += timedelta(minutes=30)
        day += timedelta(days=1)
    return out, timed


def habit_duration(title, default):
    for r in habits.confirmed_rules():
        if r["type"] == "duration" and r["keyword"] in (title or "").lower():
            return r["minutes"]
    return default


def habit_prefer(title, slots):
    """If a confirmed habit says this kind of plan is best at certain times, keep only those slots (when any fit)."""
    for r in habits.confirmed_rules():
        if r["type"] == "prefer" and r["keyword"] in (title or "").lower():
            lo, hi = _hm(r["from"], (0, 0)), _hm(r["to"], (23, 59))
            keep = [t for t in slots if t.strftime("%a") in r["days"] and lo <= (t.hour, t.minute) < hi]
            if keep:
                return keep
    return slots


def _label(t, dur):
    end = t + timedelta(minutes=dur)
    f = lambda x: x.strftime("%I:%M").lstrip("0").replace(":00", "") + x.strftime("%p").lower()
    return f"{t.strftime('%a %b %d').replace(' 0', ' ')} {f(t)}–{f(end)}", f"{t.strftime('%a')} {f(t)}"


def _spread(slots, n=3):
    """3 picks: different days first (soonest), then on the same day at least an hour apart."""
    picks, days = [], set()
    for t in slots:
        if t.date() not in days and t.minute == 0:
            picks.append(t)
            days.add(t.date())
        if len(picks) == n:
            return picks
    for t in slots:
        if all(abs((t - x).total_seconds()) >= 3600 for x in picks):
            picks.append(t)
        if len(picks) == n:
            break
    return picks


def suggest(it, item):
    p = prefs()
    dur = habit_duration(it.get("title"), max(15, min(480, int(it.get("duration_min") or p["duration_min"]))))
    parse = lambda s: datetime.strptime(s, "%Y-%m-%d").astimezone() if s else None
    try:
        a, b = parse(it.get("earliest_date") or it.get("date")), parse(it.get("latest_date"))
    except ValueError:
        a, b = None, None
    slots, timed = free_slots(dur, a, b.replace(hour=23, minute=59) if b else None, p)
    if not slots:
        slots, timed = free_slots(dur, None, None, p)
    slots = habit_prefer(it.get("title"), slots)
    lo, hi = _hm(it.get("earliest_time"), None), _hm(it.get("latest_time"), None)   # "after 6pm", "before noon"
    if lo or hi:
        slots = [t for t in slots if (not lo or (t.hour, t.minute) >= lo) and (not hi or (t.hour, t.minute) <= hi)] or slots
    else:
        slots = _kind_hours(it, slots)
    times = sorted(_spread(slots)) if slots else []     # picked by code (instant); Qwen4 only polishes the reply later
    labels = [_label(t, dur) for t in times]
    reply = ("I'm free " + ", ".join(lab[1] for lab in labels[:-1]) + (" or " if len(labels) > 1 else "")
             + labels[-1][1] + ". What works for you?") if times else "I'm pretty booked this week. Could we look at next week?"
    return {"times": [{"start": t.isoformat(), "end": (t + timedelta(minutes=dur)).isoformat(), "label": lab[0],
                       "short": lab[1]} for t, lab in zip(times, labels)], "reply": reply[:400], "duration_min": dur}


# Usual hours for kinds of plans (used unless a kept habit says otherwise). Start-time windows, 24h.
KIND_HOURS = [
    (("breakfast",), (8, 0), (10, 30)),
    (("lunch",), (11, 30), (13, 30)),
    (("dinner", "drinks", "party"), (18, 0), (20, 30)),
    (("coffee", "chat", "catch up", "catch-up"), (10, 0), (17, 0)),
    (("basketball", "game", "gym", "hang", "movie", "play"), (17, 0), (21, 0)),
    (("study", "project", "work", "meeting", "call", "review", "sync", "interview"), (10, 0), (18, 0)),
]


def _kind_hours(it, slots):
    text = f"{it.get('title', '')} {it.get('quote', '')}".lower()
    for words, lo, hi in KIND_HOURS:
        if any(w in text for w in words):
            keep = [t for t in slots if lo <= (t.hour, t.minute) <= hi]
            return keep or slots
    return slots


def polish_reply(it, plan):
    """Qwen4 rewrites the reply so it sounds like the user (a few seconds; the times are already shown)."""
    if not plan["times"]:
        return plan["reply"]
    r = llm.json_call(f"""Write a short casual reply the user could paste in this chat, offering exactly these times:
{'; '.join(t['label'] for t in plan['times'])}.
The message they're answering: "{(it.get('quote') or it.get('title') or '')[:200]}"
One or two sentences, friendly, no greeting fluff, no other times. JSON only: {{"reply": "..."}}""",
                      max_tokens=120, purpose="autopilot")
    return (r.get("reply") or plan["reply"]).strip()[:400]
