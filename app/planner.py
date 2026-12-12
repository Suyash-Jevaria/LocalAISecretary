"""Autopilot: find good meeting times. The code lists the free slots (from the calendar, inside the user's preferences);
Qwen4 then picks the 3 best and writes a short reply. Preferences live in Settings (Autopilot window) and can be changed."""
import json
import re
import threading
import time
from datetime import datetime, timedelta

from . import config, google, habits, llm
# Time zones live in tz.py (the one place for them); these names stay importable from here for older callers.
from .tz import Zone, both_times, home_tz, local_from, parse_tz, to_home, zone, zone_in, zone_label  # noqa: F401
from . import tz

try:                                        # Personal Intelligence's identity.py (names, emails, home time zone)
    from . import identity
except ImportError:
    identity = None


# ---------------------------------------------------------------- who the user is (guarded until identity.py exists)
def is_me(who):
    """True if `who` (an email, "Name <email>" or a name) is the user. Cheap, no AI."""
    if not who:
        return False
    if identity:
        try:
            return bool(identity.is_me(who))
        except Exception:
            pass
    me = (google.status().get("email") or "").lower() if google.status().get("connected") else ""
    w = str(who).lower()
    return bool(me) and (me in w or w.strip() == me.split("@")[0])


PREFS = {"earliest": "09:00", "latest": "22:00", "buffer_min": 30, "duration_min": 60, "days_ahead": 7,
         "no_days": []}          # e.g. ["Sun"]


def prefs():
    from . import watcher
    return {**PREFS, **(watcher.settings().get("prefs") or {})}


def _hm(s, default):
    try:
        h, m = map(int, str(s).split(":")[:2])
        return (23, 59) if h >= 24 else (h, m)          # "24:00" = until midnight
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


def calendar_around(when, days=1):
    """[(title, start, "calendar")] for timed + all-day events within `days` of `when` (read-only). Uses the
    background copy when it covers that range, so the same-thing check usually costs no Google call."""
    day0 = when.replace(hour=0, minute=0, second=0, microsecond=0)
    a, b = day0 - timedelta(days=days), day0 + timedelta(days=days + 1)
    if _cal["start"] and time.time() - _cal["t"] < CAL_FRESH * 3 and a >= _cal["start"] and b <= _cal["end"]:
        timed, all_day = _cal["timed"], _cal.get("all_day") or []
    else:
        timed, all_day = google.busy(a, b)
    out = [(t, s, "calendar") for s, e, t in timed if s < b and e > a]
    out += [(t, d, "calendar") for d, t in all_day if a.strftime("%Y-%m-%d") <= str(d) < b.strftime("%Y-%m-%d")]
    return out


def free_slots(duration_min, start_day=None, end_day=None, p=None):
    """Free start times (every 30 min) that fit duration + buffer, inside the preferred hours, from the calendar."""
    p = p or prefs()
    now = config.now().astimezone(tz.home_tz())       # the user's zone with real DST rules (not a fixed offset)
    first = max(now + timedelta(hours=2), start_day or now)
    if end_day:                                       # "this Friday" means Friday only, never Saturday too
        last = end_day
    else:
        last = max(now + timedelta(days=int(p["days_ahead"])), first + timedelta(days=1))
    timed = busy_cached(first.replace(hour=0, minute=0, second=0, microsecond=0), last + timedelta(days=1))
    off = _days_off(first.replace(hour=0, minute=0, second=0, microsecond=0), last + timedelta(days=1))
    rules = habits.confirmed_rules()                 # the user's confirmed habits refine the general settings
    buf_min = next((r["minutes"] for r in rules if r["type"] == "buffer"), int(p["buffer_min"]))
    buf = timedelta(minutes=buf_min)
    dur = timedelta(minutes=duration_min)
    out = []
    day = first.replace(hour=0, minute=0, second=0, microsecond=0)
    while day <= last and len(out) < 300:
        name = day.strftime("%a")
        if name not in p["no_days"] and day.strftime("%Y-%m-%d") not in off:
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


OFF = re.compile(r"\b(out of (the )?office|ooo|pto|vacation|holiday|day off|off work|leave|sick|travel(l)?ing)\b", re.I)


def _days_off(a, b):
    """All-day calendar entries like "Out of office" / "Vacation": no times offered on those days."""
    if _cal["start"] and a >= _cal["start"] and b <= _cal["end"]:
        all_day = _cal.get("all_day") or []
    else:
        try:
            all_day = google.busy(a, b)[1]
        except Exception:
            all_day = []
    return {str(d)[:10] for d, title in all_day if OFF.search(title or "")}


# ---------------------------------------------------------------- the sender's own time ranges, read by code
_DAYS = {"monday": 0, "mon": 0, "tuesday": 1, "tues": 1, "tue": 1, "wednesday": 2, "wed": 2, "thursday": 3,
         "thurs": 3, "thur": 3, "thu": 3, "friday": 4, "fri": 4, "saturday": 5, "sat": 5, "sunday": 6, "sun": 6}
_DAY_RX = re.compile(r"\b(" + "|".join(sorted(_DAYS, key=len, reverse=True)) + r")s?\b\.?", re.I)
_T = r"(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?"
_RANGE = re.compile(r"(?<![\d/:.-])" + _T + r"\s*(?:-|–|—|to|and|till|until)\s*(?:(midnight|noon)|" + _T + r")(?![\d/])"
                    r"(?!\s*(?:people|persons|guests|min|mins|minutes|hours?|hrs?|days?|weeks?|times|x)\b)", re.I)
_BARE_OK = re.compile(r"(between|from|around|\b(" + "|".join(sorted(_DAYS, key=len, reverse=True)) + r")s?\.?)\W{0,3}$",
                      re.I)
_EXCEPT = re.compile(r"\b(?:except|but not|not on|other than)\s+(?:on\s+)?(" + "|".join(sorted(_DAYS, key=len, reverse=True))
                     + r")", re.I)


def _h24(h, ap):
    ap = (ap or "").lower().replace(".", "")
    if ap == "pm" and h < 12:
        return h + 12
    if ap == "am" and h == 12:
        return 0
    return h


def windows_from(text):
    """"Tue 2-4pm or Thu 10-12 PT, except Wednesday" -> ([(weekdays or None, (14,0), (16,0)), ...], {2}).
    Times are in the SENDER's clock. Plain code, no AI: it keeps two ranges apart even when the AI read merges them."""
    t = str(text or "")
    wins, prev = [], 0
    for m in _RANGE.finditer(t):
        h1, m1, a1 = int(m.group(1)), int(m.group(2) or 0), m.group(3)
        if m.group(4):                                 # "10:30pm to midnight", "9 till noon"
            hi, a2 = ((23, 59) if m.group(4).lower() == "midnight" else (12, 0)), "pm"
        else:
            h2, m2, a2 = int(m.group(5)), int(m.group(6) or 0), m.group(7)
            if h1 > 24 or h2 > 24 or m1 > 59 or m2 > 59:
                continue
            if not a1 and not a2:
                # "10-12", "11 and 1": a time only next to a day / "between" / a zone ("Bring 2-3 questions" is not)
                if not (_BARE_OK.search(t[max(0, m.start() - 25):m.start()]) or zone_in(t[m.start():m.end() + 14])):
                    continue
                a1 = "am" if 8 <= h1 <= 11 else "pm"   # office-hours guess
                a2 = "am" if 8 <= h2 <= 11 else "pm"
            hi = (_h24(h2, a2 or a1), m2)
        if not a1:                                     # "2-4pm" -> 2pm; "11-1pm" -> 11am
            a1 = a2
            if (_h24(h1, a1), m1) > hi:
                a1 = "am" if (a2 or "").lower().startswith("p") else "pm"
        lo = (_h24(h1, a1), m1)
        if hi in ((24, 0), (0, 0)) and lo > (12, 0):   # "until 12am" = midnight
            hi = (23, 59)
        if hi <= lo:
            continue
        seg = t[prev:m.start()]
        days = {_DAYS[d.lower()] for d in _DAY_RX.findall(seg)}
        if re.search(r"\bweekdays?\b", seg, re.I):
            days |= {0, 1, 2, 3, 4}
        if not days:                                   # "2-4pm on Tuesday"
            nxt = _RANGE.search(t, m.end())
            after = re.split(r"[.!?]", t[m.end():nxt.start() if nxt else len(t)])[0]
            days = {_DAYS[d.lower()] for d in _DAY_RX.findall(after)}
        wins.append((days or None, lo, hi))
        prev = m.end()
    return wins, {_DAYS[d.lower()] for d in _EXCEPT.findall(t)}


def _in_windows(t, dur, wins, their):
    """Start AND end inside one window, in the sender's clock."""
    a = t.astimezone(their) if their else t
    b = (t + timedelta(minutes=dur)).astimezone(their) if their else t + timedelta(minutes=dur)
    for days, lo, hi in wins:
        if days is not None and a.weekday() not in days:
            continue
        end = (b.hour, b.minute) if b.date() == a.date() else ((23, 59) if (b.hour, b.minute) == (0, 0) else (99, 0))
        if lo <= (a.hour, a.minute) and end <= hi:
            return True
    return False


WORK = re.compile(r"\b(coffee chat|intro|call|interview|recruit\w*|role|meeting|sync|standup|1:1|review|demo|"
                  r"linkedin|career|job|internship)\b", re.I)
SOCIAL = re.compile(r"\b(weekend|saturday|sunday|sat|sun|dinner|drinks|party|brunch|game|movie|hang|hike|basketball|gym|"
                    r"birthday)\b", re.I)
SHORT_CHAT = re.compile(r"\b(coffee|chat|intro|call|catch[- ]?up|connect)\b", re.I)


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


def _f(x):
    return x.strftime("%I:%M").lstrip("0").replace(":00", "") + x.strftime("%p").lower()


def _label(t, dur, their=None):
    """("Tue Mar 10 3pm–4pm", "Tue 3pm"); with the other person's zone: "... (8pm–9pm London)" and the short one in
    their time, since the reply goes to them."""
    end = t + timedelta(minutes=dur)
    long = f"{t.strftime('%a %b %d').replace(' 0', ' ')} {_f(t)}–{_f(end)}"
    short = f"{t.strftime('%a')} {_f(t)}"
    if their:
        a, b = t.astimezone(their), end.astimezone(their)
        if a.replace(tzinfo=None) != t.replace(tzinfo=None):
            day = "" if a.date() == t.date() else a.strftime(" %a")
            long += f" ({_f(a)}–{_f(b)}{day} {zone_label(their, a)})"
            short = f"{a.strftime('%a')} {_f(a)}"
    return long, short


def their_zone(it, item=None):
    """The other person's time zone: written in the message ("3pm EST", "I'm in London", "2 to 4 Eastern"), or their
    city on their People card."""
    z = zone(it.get("tz")) if it.get("tz") else (zone_in(it.get("quote") or "")
                                                 or zone_in((item or {}).get("snippet") or ""))
    if z or not it.get("with"):
        return z
    try:
        from . import db
        for r in db.q("SELECT name, info FROM people WHERE archived=0 AND lower(name)=lower(?)", (str(it["with"]).strip(),)):
            info = json.loads(r["info"] or "{}")
            z = zone(info.get("tz") or info.get("timezone") or "") or zone(info.get("location") or "")
            if z:
                return z
    except Exception:
        pass
    return None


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


def _name(it):
    w = str(it.get("with") or "").strip()
    return w.split()[0] if w else ""


def _who(it):
    return (_name(it) + "'s") if _name(it) else "their"


def _hm_txt(hm):
    return _f(datetime(2000, 1, 1, *hm))


def _cal_reason(t, dur, timed):
    """Where the time sits on the user's calendar that day, in a few words."""
    end = t + timedelta(minutes=dur)
    day = [(s, e, title) for s, e, title in timed if s.date() == t.date()]
    short = lambda x: " ".join(str(x or "event").split()[:2])[:16]
    nxt = min(((s, title) for s, e, title in day if s >= end), default=None)
    prev = max(((e, title) for s, e, title in day if e <= t), default=None)
    if nxt and nxt[0] - end <= timedelta(hours=2):
        return f"before your {_f(nxt[0])} {short(nxt[1])}"
    if prev and t - prev[0] <= timedelta(hours=2):
        return f"after your {short(prev[1])} ends"
    if not day:
        return "nothing else that day"
    gap = min(([t - prev[0]] if prev else []) + ([nxt[0] - end] if nxt else []))
    return f"free {int(gap.total_seconds() // 3600)}h+ either side" if gap >= timedelta(hours=1) else "free with a buffer"


def why_times(it, times, dur, timed, their=None, used=None):
    """One very short reason per offered time (<= ~8 words), from the same data suggest() used. No AI call.
    used: which filter picked the slots: {"window": (lo, hi)} | {"habit": kw} | {"kind": word}."""
    used = used or {}
    out = []
    for t in times:
        parts = []
        lo, hi = used.get("window") or (None, None)
        if used.get("outside"):
            parts.append("None of their times are free")
        elif lo == "several":
            parts.append(f"Inside one of {_who(it)} ranges")
        elif lo and hi:
            parts.append(f"Inside {_who(it)} {_hm_txt(lo)}–{_hm_txt(hi)} window" + (f" ({zone_label(their)})" if their else ""))
        elif lo or hi:
            parts.append(f"{'After' if lo else 'Before'} {_hm_txt(lo or hi)}, as {_name(it) or 'they'} asked")
        elif it.get("date") and it["date"] == t.strftime("%Y-%m-%d"):
            parts.append(f"The day {_name(it) or 'they'} asked for")
        elif it.get("earliest_date") or it.get("latest_date"):
            parts.append(f"Within {_who(it)} dates")
        elif used.get("habit"):
            parts.append(f"Your usual {used['habit']} time")
        elif used.get("kind"):
            parts.append(f"Usual {used['kind']} hours")
        parts.append(_cal_reason(t, dur, timed))
        if their and not (lo or hi):
            a = t.astimezone(their)
            if a.replace(tzinfo=None) != t.replace(tzinfo=None):
                parts.append(f"{_f(a)} for them")
        text = parts[0][0].upper() + parts[0][1:]
        for x in parts[1:]:
            if len((text + "; " + x).split()) <= 8:
                text += "; " + x
        out.append(text)
    return out


def suggest(it, item):
    p = prefs()
    text = f"{it.get('title', '')} {it.get('quote', '')}"
    base = it.get("duration_min") or (30 if SHORT_CHAT.search(text) else p["duration_min"])   # coffee chats: 30 min
    dur = habit_duration(it.get("title"), max(15, min(480, int(base))))
    if WORK.search(text) and not SOCIAL.search(text):  # work chats: no weekend times unless they ask
        p = {**p, "no_days": list(dict.fromkeys(list(p["no_days"]) + ["Sat", "Sun"]))}
    parse = lambda s: datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=tz.home_tz()) if s else None
    try:
        a, b = parse(it.get("earliest_date") or it.get("date")), parse(it.get("latest_date"))
    except ValueError:
        a, b = None, None
    their = their_zone(it, item)
    wins, skip = windows_from(it.get("quote") or "")
    wins += [(None, _hm(w.get("from"), (0, 0)), _hm(w.get("to"), (23, 59))) for w in it.get("windows") or []
             if isinstance(w, dict) and not w.get("date")]
    for w in it.get("windows") or []:                 # the AI read's own windows with a date: that weekday only
        try:
            if isinstance(w, dict) and w.get("date"):
                wins.append(({datetime.strptime(w["date"], "%Y-%m-%d").weekday()}, _hm(w.get("from"), (0, 0)),
                             _hm(w.get("to"), (23, 59))))
        except ValueError:
            pass
    if their and a:                                    # their day can start/end on a different day of yours
        a = max(a - timedelta(days=1), config.now().astimezone(tz.home_tz()))
    if their and b:
        b = b + timedelta(days=1)
    slots, timed = free_slots(dur, a, b.replace(hour=23, minute=59) if b else None, p)
    if skip:
        slots = [t for t in slots if (t.astimezone(their) if their else t).weekday() not in skip]
    widened = False
    if not slots:                      # nothing free on the days they asked for: other days, and the card says so
        widened = bool(a or b)
        slots, timed = free_slots(dur, None, None, p)
    free_all = slots                   # every free slot, before habits / usual hours narrow it (Qwen4 sees both)
    used = {}                          # which rule picked the slots (for the "Why?" button)
    before = slots
    slots = habit_prefer(it.get("title"), slots)
    if slots is not before:
        used["habit"] = next((r["keyword"] for r in habits.confirmed_rules() if r["type"] == "prefer"
                              and r["keyword"] in (it.get("title") or "").lower()), "")
    lo, hi = _hm(it.get("earliest_time"), None), _hm(it.get("latest_time"), None)   # "after 6pm", "before noon"
    outside = False
    if wins:                           # their own ranges, kept apart ("Tue 2-4 or Thu 10-12"); start AND end inside
        kept = [t for t in slots if _in_windows(t, dur, wins, their)]
        if kept:
            used["window"] = (min(w[1] for w in wins), max(w[2] for w in wins)) if len(wins) == 1 else ("several", None)
        outside = not kept
        slots = kept or slots
    elif lo or hi:                     # said by them, so in their clock when their zone is known
        kept = [t for t in slots if _in_windows(t, dur, [(None, lo or (0, 0), hi or (23, 59))], their)]   # END inside too
        if kept:
            used["window"] = (lo, hi)
        outside = not kept
        slots = kept or slots
    else:
        before = slots
        slots = _kind_hours(it, slots)
        if slots is not before and not used.get("habit"):
            text = f"{it.get('title', '')} {it.get('quote', '')}".lower()
            used["kind"] = next((w for words, _, _ in KIND_HOURS for w in words if w in text), "")
    times = sorted(_spread(slots)) if slots else []     # instant first picks; Qwen4 then chooses from `candidates`
    labels = [_label(t, dur, their) for t in times]
    cands = _candidates(slots, times, [] if wins or lo or hi else free_all)   # never offer outside their ranges
    yours = f" ({zone_label(their)} time)" if their and any(lab[0].endswith(")") for lab in labels) else ""
    outside = outside or widened
    if outside:
        used = {"outside": True}
    reply = (("Those times don't work for me, but I'm free " if outside else "I'm free ")
             + ", ".join(lab[1] for lab in labels[:-1]) + (" or " if len(labels) > 1 else "")
             + labels[-1][1] + yours + ". What works for you?") if times else "I'm pretty booked this week. Could we look at next week?"
    return {"times": [{"start": t.isoformat(), "end": (t + timedelta(minutes=dur)).isoformat(), "label": lab[0],
                       "short": lab[1]} for t, lab in zip(times, labels)], "reply": reply[:400], "duration_min": dur,
            "their_tz": zone_label(their) if yours else "",
            "why": why_times(it, times, dur, timed, their, used),      # shown only when the user taps "Why?"
            "why_by": "code",                                          # "qwen" once choose() has run
            "outside": outside,                                        # none of their times work: other free times
            "rule": _rule_text(it, used, their),
            "candidates": [{"start": t.isoformat(), "end": (t + timedelta(minutes=dur)).isoformat(),
                            "label": _label(t, dur, their)[0], "short": _label(t, dur, their)[1],
                            "ctx": _ctx(t, dur, timed, their), "fits": _fits(t, it, their, lo, hi)} for t in cands]}


def _candidates(fitting, picks, free_all=None, per_day=3, total=10, others=4):
    """The free slots Qwen4 chooses from: the code's picks, then slots that fit the habits / usual hours (a few per
    day, 90+ min apart), then up to `others` free slots that DON'T fit, so Qwen4 can see the difference."""
    out = list(picks)

    def add(pool, limit):
        n = 0
        for t in pool:
            if len(out) >= limit or n >= limit:
                break
            same = [x for x in out if x.date() == t.date()]
            if t not in out and len(same) < per_day and all(abs((t - x).total_seconds()) >= 5400 for x in same):
                out.append(t)
                n += 1
    add(fitting, total)
    keep = set(fitting)
    add([t for t in (free_all or []) if t not in keep], len(out) + others)
    return sorted(out)


def _fits(t, it, their=None, lo=None, hi=None):
    """What a free slot fits: the user's kept habits, the usual hours for this kind of plan, the other person's window."""
    title = (it.get("title") or "").lower()
    text = f"{title} {(it.get('quote') or '').lower()}"
    hm = (t.hour, t.minute)
    out = []
    for r in habits.confirmed_rules():
        if r["type"] == "prefer" and r["keyword"] in title and t.strftime("%a") in r["days"] \
                and _hm(r["from"], (0, 0)) <= hm < _hm(r["to"], (23, 59)):
            out.append(f"your habit: {r['keyword']} {r['from']}-{r['to']}")
    for words, a, b in KIND_HOURS:
        w = next((x for x in words if x in text), None)
        if w:
            if a <= hm <= b:
                out.append(f"usual {w} hours")
            break
    if lo or hi:
        th = t.astimezone(their) if their else t
        if (not lo or (th.hour, th.minute) >= lo) and (not hi or (th.hour, th.minute) <= hi):
            out.append(f"inside {_name(it) or 'their'}'s asked window")
    return "; ".join(out) or "no habit or usual-hours match"


def _ctx(t, dur, timed, their):
    """What's around a slot, for Qwen4: the events before/after it that day and the other person's clock."""
    end = t + timedelta(minutes=dur)
    day = [(s, e, title) for s, e, title in timed if s.date() == t.date()]
    short = lambda x: " ".join(str(x or "event").split()[:4])[:30]
    prev = max(((e, title) for s, e, title in day if e <= t), default=None)
    nxt = min(((s, title) for s, e, title in day if s >= end), default=None)
    bits = [f"after {short(prev[1])} (ends {_f(prev[0])})" if prev else "nothing before",
            f"before {short(nxt[1])} ({_f(nxt[0])})" if nxt else "nothing after"]
    if len(day) == 0:
        bits = ["calendar empty that day"]
    if their:
        a = t.astimezone(their)
        if a.replace(tzinfo=None) != t.replace(tzinfo=None):
            bits.append(f"{_f(a)} {a.strftime('%a')} for them")
    return "; ".join(bits)


def _rule_text(it, used, their):
    if used.get("outside"):
        return "none of the other person's times are free; these are other free times"
    if used.get("window") and used["window"][0] == "several":
        return f"{_name(it) or 'They'} offered several ranges (see their message); only offer times inside them"
    if used.get("window"):
        lo, hi = used["window"]
        z = f" {zone_label(their)} time" if their else ""
        return (f"{_name(it) or 'They'} asked for " + (f"{_hm_txt(lo)}–{_hm_txt(hi)}" if lo and hi else
                ("after " + _hm_txt(lo)) if lo else ("before " + _hm_txt(hi))) + z)
    if used.get("habit"):
        return f"the user's kept habit for {used['habit']}"
    if used.get("kind"):
        lo, hi = next((lo, hi) for words, lo, hi in KIND_HOURS if used["kind"] in words)
        return f"usual {used['kind']} hours {_hm_txt(lo)}–{_hm_txt(hi)}"
    return ""


CHOOSE_PROMPT = """You pick meeting times for the user. Work in this order:
1. FREE: every CANDIDATE below is a free time on the user's calendar (already checked). Note what's around each one.
2. HABITS: decide which free candidates fit the user's habits and the usual hours for this kind of plan (see each
   candidate's "fits" and the habit list) and what the other person asked for. Put their ids in "fit".
3. PICK the best 3 (fewer if fewer make sense), preferring candidates from step 2. Also: leave breathing room around
   other events, avoid squeezing right before or after something, sensible hours for the other person's time zone,
   some variety in days unless one day is clearly best. Pick a candidate that doesn't fit only if it's clearly better.
For each pick give ONE extremely short reason (max 8 words) saying why it beats the nearby slots, e.g.
"Fits your evening study habit, unlike 2pm" or "Gap after class, unlike 1pm before it".
Then write a short casual reply the user could paste, offering exactly your picks (in the other person's time zone if
one is given, saying which zone). One or two sentences, no greeting fluff.
JSON only: {"fit": ["C2"], "picks": [{"id": "C2", "why": "..."}], "reply": "..."}"""


def choose(it, plan):
    """Qwen4 chooses the 3 best times from the free candidates and says, very briefly, why each beats the slots near it.
    Same single call that used to only polish the reply (no extra AI call). If Qwen4 can't answer, the code's picks and
    reasons stay. Returns the updated plan (times / why / reply / why_by)."""
    cands = plan.get("candidates") or []
    if len(cands) < 2:
        return {**plan, "reply": polish_reply(it, plan) if plan.get("times") else plan["reply"]}
    lines = "\n".join(f"C{i + 1}: {c['label']} | around: {c['ctx']} | fits: {c.get('fits') or '?'}"
                      for i, c in enumerate(cands))
    habits_txt = "; ".join(habits.confirmed_text()[:5])
    r = llm.json_call(f"""{CHOOSE_PROMPT}
Plan: {(it.get('title') or '')[:80]}{(' with ' + str(it['with'])[:40]) if it.get('with') else ''} ({plan.get('duration_min')} min)
Their message: "{(it.get('quote') or '')[:200]}"
{('Rule used: ' + plan['rule']) if plan.get('rule') else ''}
{('The other person is in ' + plan['their_tz'] + ' time.') if plan.get('their_tz') else ''}
{('User habits: ' + habits_txt) if habits_txt else ''}
CANDIDATES (your time zone):
{lines}""", max_tokens=260, purpose="autopilot")
    picks, seen = [], set()
    for p in (r.get("picks") or [])[:3]:
        m = re.fullmatch(r"\s*C?(\d+)\s*", str((p or {}).get("id") or ""))
        i = int(m.group(1)) - 1 if m else -1
        if 0 <= i < len(cands) and i not in seen:
            seen.add(i)
            why = " ".join(str(p.get("why") or "").split()[:10]).strip(" .")
            picks.append((cands[i], why or "Picked by Qwen4"))
    if not picks:
        return {**plan, "reply": str(r.get("reply") or plan["reply"]).strip()[:400]}
    picks.sort(key=lambda x: x[0]["start"])
    times = [{k: c[k] for k in ("start", "end", "label", "short")} for c, _ in picks]
    reply = str(r.get("reply") or "").strip()[:400]
    if not reply or not all(t["short"].split()[0] in reply for t in times):     # reply must offer exactly the picks
        reply = ("I'm free " + ", ".join(t["short"] for t in times[:-1]) + (" or " if len(times) > 1 else "")
                 + times[-1]["short"] + (f" ({plan['their_tz']} time)" if plan.get("their_tz") else "") + ". What works for you?")
    fit = [cands[int(m.group(1)) - 1]["short"] for m in (re.fullmatch(r"\s*C?(\d+)\s*", str(x)) for x in r.get("fit") or [])
           if m and 0 < int(m.group(1)) <= len(cands)]
    return {**plan, "times": times, "why": [w for _, w in picks], "why_by": "qwen", "reply": reply, "fit": fit[:10]}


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
    tzn = (f" These times are for someone in {plan['their_tz']}: write the times in THEIR time (the part in brackets)"
           f" and say \"{plan['their_tz']} time\".") if plan.get("their_tz") else ""
    r = llm.json_call(f"""Write a short casual reply the user could paste in this chat, offering exactly these times:
{'; '.join(t['label'] for t in plan['times'])}.{tzn}
The message they're answering: "{(it.get('quote') or it.get('title') or '')[:200]}"
One or two sentences, friendly, no greeting fluff, no other times. JSON only: {{"reply": "..."}}""",
                      max_tokens=120, purpose="autopilot")
    return (r.get("reply") or plan["reply"]).strip()[:400]


# ---------------------------------------------------------------- "make this an event" (wheel / Ctrl+Alt+C)
EVENT_PROMPT = """Turn this text into ONE calendar event for the user. Use the date list to resolve "Friday", "tomorrow".
Answer JSON only, leave out unknown fields:
{"title": "short, e.g. Coffee with Sam", "date": "YYYY-MM-DD", "time": "HH:MM 24h", "end_time": "HH:MM",
 "duration_min": 60, "tz": "time zone written next to the time, e.g. EST or London", "where": "", "with": "person"}
Put the other person's name in the title ("Call with Dana", never just "Call").
If the text only OFFERS choices or ranges and no single time is agreed yet ("Tue 2-4pm or Thu 10-12, does either
work?"), answer {"title": "...", "date": "", "choices": true}. If there is no date at all, answer {"title": "...", "date": ""}."""


def event_from_text(text):
    """Selected text / natural language -> an Approve card to add a calendar event (never added without Approve).
    Times written in another zone ("3pm EST") are converted to the user's zone; the card shows both.
    Returns {"ok", "action_id", "message"}."""
    from . import db, inbox, pings, spotter
    text = str(text or "").strip()
    if not text:
        return {"ok": False, "action_id": None, "message": "Select some text with a date first."}
    r = llm.json_call(f"""{EVENT_PROMPT}
Dates: {spotter._dates()}. Now: {config.now().strftime('%a %b %d %I:%M %p')}.
TEXT:
{text[:2500]}""", max_tokens=200, purpose="quick")
    title = str(r.get("title") or "").strip()[:150]
    wins, _ = windows_from(text)
    agreed = re.search(r"\b(lock (it )?in|confirm\w*|see you|talk then|booked|works for me|sounds (good|great)|perfect|"
                       r"let'?s (do|go with|say))\b", text, re.I)
    if r.get("choices") or (len(wins) > 1 or (wins and "?" in text)) and not agreed:
        return {"ok": False, "action_id": None,
                "message": "That only offers times, nothing is agreed yet. I'll suggest a time instead when Autopilot sees it."}
    if not r.get("date") or not title:
        return {"ok": False, "action_id": None, "message": "I couldn't find a date in that text."}
    who = str(r.get("with") or "").strip()
    if who and is_me(who):                                   # never "a meeting with yourself"
        who = ""
        title = re.sub(r"\s+(with|w/)\s+.*$", "", title, flags=re.I) or title
    if who and who.split()[0].lower() not in title.lower():  # "Call" -> "Call with Dana"
        title = f"{title} with {who}"[:150]
    z = zone(r.get("tz")) if r.get("tz") else zone_in(text)
    start, other, all_day = local_from(r["date"], r.get("time"), z)
    if not start:
        return {"ok": False, "action_id": None, "message": "I couldn't read that date."}
    end = None
    if not all_day:
        dur = max(15, min(600, int(r.get("duration_min") or 60)))
        end = start + timedelta(minutes=dur)
        if r.get("end_time"):
            e2, _, _ = local_from(r["date"], r["end_time"], z)
            if e2 and e2 > start:
                end = e2
    try:                                                     # already on the calendar? (cheap check, no AI)
        verdict, match = pings.same_thing(title, start, calendar_around(start), ask_ai=False)
    except Exception:
        verdict, match = "new", None
    if verdict == "same":
        return {"ok": True, "action_id": None, "message": f"Already on your calendar: {match[0]}"}
    when = start.strftime("%a %b %d").replace(" 0", " ") + ("" if all_day else ", " + both_times(start, other))
    desc = f"Added by Secretary from your selection: \"{text[:200]}\""
    if other and not all_day:
        desc += f"\nTime given as {start.astimezone(other).strftime('%I:%M %p').lstrip('0')} {zone_label(other)}."
    args = {"title": title, "start": start.isoformat(), "end": end.isoformat() if end else None, "all_day": all_day,
            "location": str(r.get("where") or "")[:150], "description": desc}
    row = db.add_action("calendar_add", args, f"Add event: {title}", f"{when}\nFrom your selection: \"{text[:160]}\"")
    details = {"kind": "event", "title": title, "date": r["date"], "time": r.get("time") or "", "tz": zone_label(other),
               "with": who, "quote": text[:80], "app": "Selection", "window": "", "action": row["id"], "manual": True}
    fid = db.run("INSERT INTO findings(ts, kind, title, details, key, status) VALUES(?,?,?,?,?,?)",
                 (config.now().strftime("%Y-%m-%d %H:%M"), "event", title, json.dumps(details, ensure_ascii=False),
                  f"manual|{row['id']}", "asked"))
    inbox.announce(fid, tg=False)                            # popup with Add to calendar / No; also in the Inbox
    return {"ok": True, "action_id": row["id"], "message": f"Add \"{title}\" on {when}? Press Add to calendar."}
