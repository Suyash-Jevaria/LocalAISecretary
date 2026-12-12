"""Stage 4, Tracking. Read-only: nothing here touches the calendar or email.
- Work log: what you worked on each day (from the window-time Autopilot already records), saved at the end of the day.
- Deadline radar: a morning heads-up on deadlines in the next 3 days, and a nudge the day before.
- Subscriptions: recurring bills found in email, a monthly total, and a reminder 3 days before a renewal.
- Where was I?: after a break of 15+ minutes, what you were doing before it.
- To-do cleanup: once a week, to-dos older than 2 weeks get a "still need this?" card.
Alerts are green (tracking) popups + Telegram."""
import re
import time
from datetime import datetime, timedelta

from . import config, db, pings

BREAK_MIN = 15
STATE = {"away_since": None}


def _now():
    return config.now().replace(tzinfo=None)


def _once(key):
    if db.kv_get(key):
        return False
    db.kv_set(key, _now().strftime("%Y-%m-%d %H:%M"))
    return True


def _say(key, title, lines, buttons=(), label="TRACKING", color="green", telegram=True, icon="📈"):
    from . import notify
    notify.popup(key, title, lines, list(buttons), color=color, label=label)
    if telegram:
        from . import telegram as tg
        if tg.configured():
            tg.send(icon + " " + title + ("\n" + "\n".join(x for x in lines if x) if lines else ""),
                    buttons=[(b["label"][:30], "ibx:" + b["action"]) for b in buttons
                             if b["action"].startswith("trk:")][:4] or None)


# ---------------------------------------------------------------- work log
def _clean_title(app, title):
    t = re.sub(r"\s*[-|–—]\s*(Google Chrome|Microsoft Edge|Mozilla Firefox|Brave|Opera)$", "", title or "")
    t = re.sub(r"^\(\d+\)\s*", "", t)
    return (t or app)[:70]


def work_log(day=None):
    """Minutes per app and the main things you worked on (window titles), for one day."""
    day = day or _now().strftime("%Y-%m-%d")
    nxt = (datetime.strptime(day, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
    rows = db.q("SELECT app, title, SUM(seconds) s, MIN(start) first, MAX(end) last FROM activity "
                "WHERE start >= ? AND start < ? AND app != '(away)' GROUP BY app, title", (day, nxt))
    apps, things = {}, {}
    for r in rows:
        apps[r["app"]] = apps.get(r["app"], 0) + (r["s"] or 0)
        k = _clean_title(r["app"], r["title"])
        things[k] = things.get(k, 0) + (r["s"] or 0)
    total = sum(apps.values())
    first = min((r["first"] for r in rows), default="")
    last = max((r["last"] for r in rows), default="")
    return {"day": day, "minutes": round(total / 60), "first": first[11:16], "last": last[11:16],
            "apps": [{"app": a, "minutes": round(s / 60)} for a, s in sorted(apps.items(), key=lambda x: -x[1])[:8] if s >= 60],
            "top": [{"what": t, "minutes": round(s / 60)} for t, s in sorted(things.items(), key=lambda x: -x[1])[:8] if s >= 120]}


def _fmt_min(m):
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min"


def save_day_log(day):
    w = work_log(day)
    if w["minutes"] < 5:
        return None
    logs = db.kv_get("work_logs") or {}
    logs[day] = w
    for k in sorted(logs)[:-60]:                       # keep 60 days
        del logs[k]
    db.kv_set("work_logs", logs)
    return w


# ---------------------------------------------------------------- deadlines
_dl = {"t": 0.0, "items": []}


def _deadlines():
    """The same deadlines the Today page shows (calendar + Canvas), refreshed every 10 minutes."""
    from . import today
    if time.time() - _dl["t"] < 600:
        return _dl["items"]
    try:
        d = today.data()
        if not d.get("loading"):
            _dl.update(t=time.time(), items=d.get("deadlines", {}).get("items", []))
    except Exception as e:
        config.log("tracking: deadlines skipped:", type(e).__name__)
    return _dl["items"]


def deadline_radar(now):
    day = now.strftime("%Y-%m-%d")
    items = _deadlines()
    soon = [x for x in items if x.get("left") in ("today", "tomorrow", "2 days", "3 days")]
    # The summary comes after the 9 AM briefing (or from noon if there was none), and only lists deadlines
    # nobody mentioned in the last 4 hours (the ping center keeps track across briefing, radar and Canvas).
    briefed = db.kv_get("checkin_morning") == now.date().isoformat()
    if now.hour >= 8 and (briefed or now.hour >= 12) and soon and not db.kv_get("trk_radar_" + day):
        new = [x for x in soon if pings.should_ping(x["title"], "deadline")][:6]
        if new and _once("trk_radar_" + day):
            _say("trk-radar", f"{len(new)} deadline{'s' if len(new) > 1 else ''} in the next 3 days",
                 [f"{x['left'].upper()}: {x['title'].replace('Due: ', '')} ({x['from']})" for x in new],
                 [{"label": "Open Today", "action": "trk:today:0", "main": True}], "DEADLINE RADAR", color="amber", icon="🟠")
            pings.told(*[x["title"] for x in new])
        elif not new:
            _once("trk_radar_" + day)                  # everything was already mentioned today: no summary
    for x in items:                                    # the day before (afternoon), once per deadline
        if x.get("left") != "tomorrow" or now.hour < 16 or not pings.should_ping(x["title"], "deadline"):
            continue
        if _once("trk_due1_" + re.sub(r"\W", "", x["title"])[:40] + day):
            _say("trk-due1", f"Due tomorrow: {x['title'].replace('Due: ', '')}", [f"{x['when']} · {x['from']}"],
                 [{"label": "Open Today", "action": "trk:today:0", "main": True}], "DEADLINE RADAR", color="amber", icon="🟠")
            pings.told(x["title"])


# ---------------------------------------------------------------- subscriptions
def _money(a):
    m = re.search(r"(\d[\d,]*\.?\d*)", a or "")
    try:
        return float(m.group(1).replace(",", "")) if m else 0.0
    except ValueError:
        return 0.0


def subscriptions():
    rows = db.q("SELECT service, amount, due, recurring, ts FROM bills ORDER BY ts DESC") if db.q(
        "SELECT name FROM sqlite_master WHERE name='bills'") else []
    subs, bills = {}, []
    for r in rows:
        k = re.sub(r"[^a-z0-9]", "", (r["service"] or "").lower())[:30]
        if r["recurring"]:
            if k not in subs:
                subs[k] = {"service": r["service"], "amount": r["amount"], "due": r["due"], "seen": r["ts"][:10]}
        else:
            bills.append(dict(r))
    total = sum(_money(s["amount"]) for s in subs.values())
    return {"subscriptions": list(subs.values()), "monthly": round(total, 2), "bills": bills[:15]}


def renewal_check(now):
    today = now.date()
    for s in subscriptions()["subscriptions"]:
        try:
            d = datetime.strptime(s["due"], "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        n = (d - today).days
        if 0 <= n <= 3 and _once(f"trk_renew_{s['service']}_{s['due']}"):
            _say("trk-renew", f"{s['service']} renews {'today' if n == 0 else 'in %d day%s' % (n, 's' if n > 1 else '')}",
                 [f"{s['amount'] or 'Amount unknown'} · {d.strftime('%a %b %d')}", "Cancel on their site if you don't need it."],
                 label="SUBSCRIPTION", color="amber", icon="💳")


# ---------------------------------------------------------------- where was I?
def where_was_i(since):
    """What you were doing in the 30 minutes before the break started."""
    t0 = (since - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")
    rows = db.q("SELECT app, title, SUM(seconds) s, MAX(end) last FROM activity WHERE end >= ? AND start <= ? "
                "AND app != '(away)' GROUP BY app, title ORDER BY last DESC LIMIT 12",
                (t0, since.strftime("%Y-%m-%d %H:%M:%S")))
    seen, out = set(), []
    for r in rows:
        k = _clean_title(r["app"], r["title"])
        if k not in seen and (r["s"] or 0) >= 20 and not re.search(r"Secretary|Program Manager|Task Switching", k):
            seen.add(k)
            out.append(k)
    return out[:4]


def break_watch(now):
    from . import watcher
    try:
        idle = watcher.idle_seconds()
    except Exception:
        return
    if idle >= BREAK_MIN * 60:
        if not STATE["away_since"]:
            STATE["away_since"] = now - timedelta(seconds=idle)
        return
    since = STATE["away_since"]
    STATE["away_since"] = None
    if not since or not (db.kv_get("track_settings") or {}).get("where", True):
        return
    mins = round((now - since).total_seconds() / 60)
    was = where_was_i(since)
    if not was:
        return
    todos = [t["text"] for t in db.notes("todo") if not t.get("done")][:2]
    lines = ["Before the break you were in: " + " · ".join(was[:3])]
    if todos:
        lines.append("Open to-dos: " + "; ".join(todos))
    _say("trk-back", f"Welcome back ({_fmt_min(mins)} away)", lines, label="WHERE WAS I?", color="green", telegram=False)


# ---------------------------------------------------------------- to-do cleanup
def todo_cleanup(now):
    if now.weekday() != 5 or now.hour < 10 or not _once("trk_todo_" + now.strftime("%Y-%m-%d")):
        return
    old = (now - timedelta(days=14)).strftime("%Y-%m-%d")
    for t in [t for t in db.notes("todo") if not t.get("done") and (t.get("created") or "9") < old][:5]:
        _say(f"trk-todo{t['id']}", "Still need this to-do?", [t["text"], "Added " + t["created"][:10]],
             [{"label": "Keep", "action": f"trk:keep:{t['id']}"}, {"label": "Done", "action": f"trk:tdone:{t['id']}", "main": True},
              {"label": "Remove", "action": f"trk:tdel:{t['id']}"}], "TO-DO CLEANUP", telegram=True, icon="🟢")


# ---------------------------------------------------------------- buttons
def act(action, where="app"):
    from . import notify
    m = re.fullmatch(r"trk:(\w+):(\d+)", action or "")
    if not m:
        return False, "Unknown button."
    verb, n = m.group(1), int(m.group(2))
    if verb == "today":
        from . import inbox, window
        inbox.OPEN_REQ.update(t=time.time(), page="today")
        window.open_app(config.APP_URL + "/#today")
        return True, ""
    if verb == "keep":
        notify.close_popup(f"trk-todo{n}")
        return True, "Kept."
    if verb == "tdone":
        db.update_note(n, done=1, completed=_now().strftime("%Y-%m-%d %H:%M"))
        notify.close_popup(f"trk-todo{n}")
        return True, "Marked done."
    if verb == "tdel":                                   # the user pressed Remove on this one to-do
        db.delete_note(n)
        notify.close_popup(f"trk-todo{n}")
        return True, "Removed."
    return False, "Unknown button."


def data():
    logs = db.kv_get("work_logs") or {}
    week = [logs[k] for k in sorted(logs)[-7:]]
    return {"today": work_log(), "week": [{"day": w["day"], "minutes": w["minutes"]} for w in week],
            "deadlines": _deadlines(), **subscriptions()}


def worker():
    time.sleep(60)
    while True:
        try:
            now = _now()
            break_watch(now)
            deadline_radar(now)
            renewal_check(now)
            todo_cleanup(now)
            y = (now - timedelta(days=1)).strftime("%Y-%m-%d")
            if _once("trk_log_" + y):                    # yesterday's work log, saved once
                save_day_log(y)
            if now.hour >= 21 and _once("trk_daylog_" + now.strftime("%Y-%m-%d")):
                w = save_day_log(now.strftime("%Y-%m-%d"))
                if w and w["minutes"] >= 30:
                    _say("trk-log", f"Today: {_fmt_min(w['minutes'])} at the computer",
                         ["Mostly: " + ", ".join(f"{x['what']} ({_fmt_min(x['minutes'])})" for x in w["top"][:4])]
                         if w["top"] else [], label="WORK LOG", telegram=False)
        except Exception as e:
            config.log("tracking: worker error:", type(e).__name__, e)
        time.sleep(30)
