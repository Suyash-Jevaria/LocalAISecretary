"""The Today page: what's on the calendar, what's due, to-dos, and what needs the user. Read-only: it never changes the
calendar, email or Canvas. Uses the planner's calendar copy (refreshed in the background) so it loads instantly."""
import re
import threading
import time
from datetime import datetime, timedelta

from . import config, db

DUE_WORDS = re.compile(r"\b(due|deadline|exam|midterm|final|quiz|test|submit|submission)\b", re.I)
_canvas = {"t": 0.0, "items": [], "busy": False}
_busy = [False]


def _canvas_items():
    """Canvas assignments due in the next 7 days (read-only), refreshed in the background every 10 minutes."""
    from . import canvas
    if not canvas.configured():
        return []
    if time.time() - _canvas["t"] > 600 and not _canvas["busy"]:
        _canvas["busy"] = True

        def go():
            try:
                _canvas["items"] = [i for i in canvas.upcoming(7) if not i.get("submitted")]
            except Exception as e:
                config.log("today: canvas read failed:", type(e).__name__)
            _canvas.update(t=time.time(), busy=False)
        threading.Thread(target=go, daemon=True).start()
    return _canvas["items"]


def _hm(d):
    return d.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def _calendar():
    from . import google, planner
    if not google.status()["connected"]:
        return None, []
    now = config.now()
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if time.time() - planner._cal["t"] > planner.CAL_FRESH and not _busy[0]:     # stale: read again in the background
        _busy[0] = True

        def go():
            try:
                planner.refresh_calendar()
            except Exception as e:
                config.log("today: calendar read failed:", type(e).__name__)
            _busy[0] = False
        threading.Thread(target=go, daemon=True).start()
    if not planner._cal["start"]:
        return "loading", []
    return planner._cal["timed"], planner._cal.get("all_day") or []


def data():
    from . import inbox
    now = config.now()
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_end = day0 + timedelta(days=7)
    timed, all_day = _calendar()
    connected = timed is not None
    loading = timed == "loading"
    timed = [] if loading or not timed else timed

    seen, uniq = set(), []
    for s, e, title in timed:                      # the same event on two calendars shows once
        if (s, title) not in seen:
            seen.add((s, title))
            uniq.append((s, e, title))
    timed = uniq
    today = []
    for s, e, title in timed:
        if day0 <= s < day0 + timedelta(days=1):
            today.append({"time": _hm(s), "end": _hm(e), "title": title or "(busy)", "past": e < now,
                          "now": s <= now < e, "kind": "due" if DUE_WORDS.search(title or "") else "cal",
                          "mins": int((s - now).total_seconds() // 60)})
    for d, title in all_day:
        if d == day0.strftime("%Y-%m-%d"):
            today.insert(0, {"time": "All day", "end": "", "title": title, "past": False, "now": False,
                             "kind": "due" if DUE_WORDS.search(title or "") else "cal", "mins": None})
    week = sum(1 for s, e, t in timed if day0 <= s < week_end)

    deadlines = []
    for s, e, title in timed:
        if now <= s < week_end and DUE_WORDS.search(title or ""):
            deadlines.append({"title": title, "when": s.strftime("%a ") + _hm(s), "ts": s.isoformat(), "from": "Calendar"})
    for d, title in all_day:
        if day0.strftime("%Y-%m-%d") <= d < week_end.strftime("%Y-%m-%d") and DUE_WORDS.search(title or ""):
            deadlines.append({"title": title, "when": datetime.strptime(d, "%Y-%m-%d").strftime("%a %b %d"),
                              "ts": d, "from": "Calendar"})
    for c in _canvas_items():
        deadlines.append({"title": c["title"], "when": c.get("due") or "", "ts": c.get("due_iso") or "9999",
                          "from": c.get("course") or "Canvas"})
    deadlines.sort(key=lambda x: x["ts"])
    for x in deadlines:
        try:
            t = datetime.fromisoformat(x["ts"].replace("Z", "+00:00"))
            t = t.astimezone(now.tzinfo) if t.tzinfo and now.tzinfo else t.replace(tzinfo=None)
            n = (t.date() - now.date()).days
            x["left"] = "today" if n <= 0 else "tomorrow" if n == 1 else f"{n} days"
        except ValueError:
            x["left"] = ""

    todos = db.notes("todo")
    due_today = [t for t in todos if t.get("due") and now.strftime("%a %b %d").replace(" 0", " ") in t["due"]]

    try:
        items = [i for i in inbox.items() if i.get("waiting")]
    except Exception:
        items = []
    actions = db.q("SELECT id, summary, details FROM actions WHERE status='waiting' ORDER BY id") \
        if _has_actions() else []
    habits = db.q("SELECT id, text FROM habits WHERE status='proposed'")
    try:
        from . import people
        items = items + people.needs()                 # "same person?" and follow-ups (purple)
        from . import mail
        items = mail.needs() + items                   # urgent emails still waiting (orange)
    except Exception as e:
        config.log("today: people skipped:", type(e).__name__)
    nxt = next((x for x in today if not x["past"] and x["time"] != "All day"), None)
    return {
        "date": now.strftime("%A"), "date_long": now.strftime("%B ") + str(now.day),
        "connected": connected, "loading": loading,
        "needs": {"n": len(items) + len(habits), "items": items[:8], "habits": habits,
                  "times": sum(1 for i in items if i.get("kind") == "schedule_request")},
        "calendar": {"n": len(today), "week": week, "today": today, "next": nxt},
        "deadlines": {"n": len(deadlines), "items": deadlines[:8]},
        "todos": {"n": len(todos), "due_today": len(due_today),
                  "items": [{"id": t["id"], "text": t["text"], "due": t.get("due") or ""} for t in todos[:8]]},
        "approvals": len(actions),
    }


def _has_actions():
    try:
        db.q("SELECT 1 FROM actions LIMIT 1")
        return True
    except Exception:
        return False
