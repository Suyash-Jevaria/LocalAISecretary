"""Things the Secretary does on its own while the app runs:
- to-do reminders at the time the user picked (always sent, even in quiet hours)
- calendar reminders: one per event (meetings.py; this file only when meeting reminders are off)
- 9 AM briefing and 9 PM wrap-up (if the PC was off at that time, sent when it starts, up to 3 hours late)
Messages go to Telegram and into the chat. Quiet hours 11 PM - 8 AM: non-urgent messages wait until 8 AM."""
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from . import agent, canvas, config, db, google, llm, telegram

QUIET_START, QUIET_END = 23, 8
CHECKINS = {"morning": 9, "evening": 21}
LATE_LIMIT = timedelta(hours=3)


def is_quiet(now=None):
    h = (now or config.now()).hour
    return h >= QUIET_START or h < QUIET_END


def deliver(text, urgent=False, expires=None):
    """Into the chat right away; to Telegram now, or at 8 AM if it's quiet hours and not urgent."""
    db.add_message("assistant", text, "checkin")
    if not telegram.configured():
        return
    if is_quiet() and not urgent:
        held = db.kv_get("held", [])
        held.append({"text": text, "expires": expires.isoformat() if expires else None})
        db.kv_set("held", held)
        return
    telegram.send(text)


def flush_held():
    held = db.kv_get("held", [])
    if not held or is_quiet():
        return
    db.kv_set("held", [])
    now = config.now()
    keep = [h for h in held if not h.get("expires") or datetime.fromisoformat(h["expires"]) > now]
    if keep:
        telegram.send(f"🌙 {len(keep)} message(s) held during quiet hours:", silent=True)
        for h in keep:
            telegram.send(h["text"])


# ---------------------------------------------------------------- de-duplication (so nothing pings twice)
def _sent(key):
    return key in db.kv_get("sent_keys", {})


def _mark(*keys):
    d = db.kv_get("sent_keys", {})
    cutoff = time.time() - 3 * 86400
    d = {k: t for k, t in d.items() if t > cutoff}
    for k in keys:
        d[k] = time.time()
    db.kv_set("sent_keys", d)


# ---------------------------------------------------------------- reminders
def todo_reminders():
    now = config.now()
    for n in db.due_reminders():
        db.update_note(n["id"], reminded=1)
        late = now - n["when"] > timedelta(minutes=30)
        when = n["when"].strftime("%a %I:%M %p").replace(" 0", " ")
        deliver(f"🔔 Reminder{f' (from {when}, while I was off)' if late else ''}: {n['text']}\n"
                f"(Say \"done #{n['id']}\" to tick it off.)", urgent=True)


def event_reminders():
    """Fallback only: when meeting reminders (meetings.py) are off, ONE Telegram/chat reminder 30 minutes before each
    timed event. When they're on, meetings.py sends the one reminder and this does nothing (no more 60 + 30 + 15)."""
    from . import meetings, pings
    if meetings.settings()["on"] or not google.status()["connected"]:
        return
    now = config.now()
    raw = []
    for cal in google.calendars():
        try:
            items = google.api("GET", f"{google.CAL}/calendars/{urllib.parse.quote(cal['id'])}/events",
                               {"timeMin": now.isoformat(), "timeMax": (now + timedelta(minutes=35)).isoformat(),
                                "singleEvents": "true", "orderBy": "startTime"}).get("items", [])
        except Exception as e:
            config.log("event reminders: calendar failed:", type(e).__name__)
            continue
        raw += items
    for e in raw:
        st = (e.get("start") or {}).get("dateTime")
        if not st or e.get("status") == "cancelled":
            continue                                   # all-day events don't get minute reminders
        start = google._local(st)
        mins = (start - now).total_seconds() / 60
        if not 0 < mins <= 30:
            continue
        key = f"ev:{e['id']}:{st}:30"
        if _sent(key) or not pings.claim(e.get("summary", ""), "remind", start):
            continue
        _mark(key)
        line = f"⏰ In {round(mins)} min: {e.get('summary', '(no title)')} at {start.strftime('%I:%M %p').lstrip('0')}"
        if e.get("location"):
            line += f"\n📍 {e['location']}"
        deliver(line, urgent=True, expires=start)


# ---------------------------------------------------------------- weather (Open-Meteo: free, no account; only coordinates are sent)
WMO = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "foggy", 48: "foggy", 51: "light drizzle",
       53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 71: "light snow", 73: "snow",
       75: "heavy snow", 80: "rain showers", 81: "rain showers", 82: "heavy showers", 95: "thunderstorms",
       96: "thunderstorms", 99: "thunderstorms"}


def weather(day):
    out = []
    for place in (config.settings().get("weather_places") or "").split(";"):
        if ":" not in place:
            continue
        name, coords = place.split(":", 1)
        try:
            lat, lon = (x.strip() for x in coords.split(","))
            url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
                "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 3, "temperature_unit": "fahrenheit",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"})
            with urllib.request.urlopen(url, timeout=15) as r:
                d = json.loads(r.read())["daily"]
            rain = d["precipitation_probability_max"][day]
            out.append(f"{name.strip()}: {WMO.get(d['weather_code'][day], 'mixed')}, {round(d['temperature_2m_min'][day])}–"
                       f"{round(d['temperature_2m_max'][day])}°F, {rain}% chance of rain" + (" (umbrella)" if rain and rain >= 50 else ""))
        except Exception as e:
            config.log("weather failed:", type(e).__name__)
    return out


# ---------------------------------------------------------------- check-ins
def checkin_facts(kind):
    now = config.now()
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    facts = {"now": now.strftime("%A, %B %d, %I:%M %p").replace(" 0", " ")}
    if google.status()["connected"]:
        try:
            if kind == "morning":
                facts["calendar_today"] = google.list_events(now, day0 + timedelta(days=1))
            else:
                facts["calendar_tomorrow"] = google.list_events(day0 + timedelta(days=1), day0 + timedelta(days=2))
            facts["unread_email_last_day"] = [
                {"from": m["from"], "subject": m["subject"]}
                for m in google.search_mail("is:unread newer_than:1d -category:promotions -category:social -category:forums", 8)]
        except Exception as e:
            facts["google_note"] = f"calendar/email unavailable ({type(e).__name__})"
    else:
        facts["google_note"] = "Google not connected (calendar and email skipped)"
    if canvas.configured():
        try:
            due = [i for i in canvas.upcoming(2 if kind == "morning" else 3) if not i["submitted"]]
            facts["canvas_due_soon"] = [f"{i['title']} ({i['course']}), due {i['due']}" for i in due]
        except Exception as e:
            facts["canvas_note"] = f"Canvas unavailable ({type(e).__name__})"
    facts["open_todos"] =[f"#{n['id']} {n['text']}" + (f" (due {n['due']})" if n.get("due") else "") for n in db.notes("todo")]
    w = weather(0 if kind == "morning" else 1)
    if w:
        facts["weather_today" if kind == "morning" else "weather_tomorrow"] = w
    return facts


def write_checkin(kind, facts):
    what = ("their 9 AM morning briefing: today's schedule, anything to prepare, important unread email, to-dos, weather"
            if kind == "morning" else
            "their 9 PM wrap-up: a quick look at tomorrow (first event and when to start), loose ends, important unread "
            "email, to-dos, tomorrow's weather")
    prompt = (f"You are the user's personal secretary. Write {what}, for Telegram.\n"
              "Plain text, no markdown or headings. Warm, brief and practical: at most about 120 words, short lines, "
              "\"- \" bullets. Use ONLY the facts below; never invent events, emails or times. Skip empty sections. "
              "Start with a one-line greeting that fits the time of day.\n\n"
              f"About the user:\n{agent.profile_text()[:1500]}\n\nFacts:\n{json.dumps(facts, ensure_ascii=False, indent=1)}")
    r = llm.chat([{"role": "user", "content": prompt}], level="off", max_tokens=600, temperature=0.5, purpose="checkin")
    return r["content"]


def checkins():
    now = config.now()
    for kind, hour in CHECKINS.items():
        slot = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        if not (slot <= now < slot + LATE_LIMIT) or db.kv_get(f"checkin_{kind}") == now.date().isoformat():
            continue
        facts = checkin_facts(kind)
        try:
            text = write_checkin(kind, facts)
        except llm.Preempted:
            return                                   # the user is chatting; try again on the next tick
        except Exception as e:
            config.log("check-in writer failed:", type(e).__name__, e)
            text = ""
        if not text:
            text = ("☀️ Morning briefing" if kind == "morning" else "🌙 Evening wrap-up") + " (plain, the writer failed):\n" + \
                   json.dumps(facts, ensure_ascii=False, indent=1)[:3000]
        db.kv_set(f"checkin_{kind}", now.date().isoformat())
        deliver(text)
        if kind == "morning":                        # the briefing told them about these deadlines
            from . import pings
            pings.told(*[x.split(" (")[0] for x in facts.get("canvas_due_soon", [])],
                       *[e.get("title", "") for e in facts.get("calendar_today", []) if isinstance(e, dict)
                         and str(e.get("title", "")).lower().startswith("due")])
        config.log(f"check-in sent: {kind}")


def canvas_alerts():
    for m in canvas.alerts():
        deliver(m)


def worker():
    last_events, last_canvas = 0, 0
    while True:
        if time.time() - last_canvas > 1800:
            last_canvas = time.time()
            try:
                canvas_alerts()
            except Exception as e:
                config.log("scheduler: canvas alerts failed:", type(e).__name__, e)
        for job in (todo_reminders, flush_held, checkins):
            try:
                job()
            except Exception as e:
                config.log(f"scheduler: {job.__name__} failed:", type(e).__name__, e)
        if time.time() - last_events > 300:
            last_events = time.time()
            try:
                event_reminders()
            except Exception as e:
                config.log("scheduler: event reminders failed:", type(e).__name__, e)
        time.sleep(30)
