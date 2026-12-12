"""The Inbox: everything Autopilot found, as plain cards, in one place.
Each finding is announced ONCE: a Secretary notification on the PC (with buttons) and ONE Telegram message (with the same
buttons). The same buttons are on the Inbox cards in the main window. Whichever is pressed first wins; the others update.

Buttons ("actions"):
  hold:<finding>:<i>  put that suggested time on the calendar (the press is the approval; locked path)
  approve:<finding>   add the event / deadline / to-do it found (locked path: telegram.decide -> tools.execute)
  no:<finding>        not now (cancels the waiting approval)
  copy:<finding>      copy the suggested reply
  why:<finding>       one short reason per suggested time (read-only; shown only when pressed)
  up:<finding> / down:<finding>   good / bad times (habit learning)
  open                open the Inbox
Nothing touches the calendar or to-dos except hold and approve."""
import hmac
import json
import re

from . import config, db

OPEN_REQ = {"t": 0, "page": "inbox"}
# One color per kind, the same in the app, the popups and Telegram
KIND_COLOR = {"schedule_request": "pink", "event": "blue", "deadline": "amber", "task": "green"}
KIND_DOT = {"schedule_request": "🗓", "event": "🔵", "deadline": "🟠", "task": "🟢"}                      # bumped when a notification asks to show the Inbox (the window watches it)
KIND_LABEL = {"schedule_request": "Find a time", "event": "Event", "deadline": "Deadline", "task": "To-do"}


def _finding(fid):
    r = db.q("SELECT * FROM findings WHERE id=?", (int(fid),), one=True)
    if r:
        r["details"] = json.loads(r["details"] or "{}")
    return r


def card(r):
    """A finding as a plain card: who/what, one sentence, and its buttons."""
    d, fid = r["details"], r["id"]
    src = (d.get("app") or "").replace(".exe", "").title()
    seen = f"Seen in {src}" + (f": “{d['quote'][:110]}”" if d.get("quote") else "")
    a = db.action(d["action"]) if d.get("action") else None
    astatus = a["status"] if a else None
    c = {"id": fid, "kind": r["kind"], "label": KIND_LABEL.get(r["kind"], r["kind"]), "ts": r["ts"], "seen": seen,
         "unsure": d.get("sure") is False, "buttons": [], "done": "", "reply": d.get("reply") or ""}
    if r["kind"] == "schedule_request":
        who = d.get("with") or "Someone"
        c["title"] = f"{who} wants to meet: {r['title']}"
        times = d.get("times") or []
        if d.get("held") is not None and d["held"] < len(times):
            c["done"] = f"✓ On your calendar: {times[d['held']]['label']}"
        elif r["status"] == "dismissed":
            c["done"] = "Skipped"
        else:
            c["text"] = "Free times that fit your habits. Pick one to put it on your calendar:"
            c["buttons"] = [{"label": t["short"], "action": f"hold:{fid}:{i}", "main": True} for i, t in enumerate(times)]
            c["buttons"] += [{"label": "Copy reply", "action": f"copy:{fid}"}]
            if d.get("why"):                                   # reasons stay hidden until this is pressed
                c["buttons"] += [{"label": "Why?", "action": f"why:{fid}"}]
            c["buttons"] += [{"label": "Not now", "action": f"no:{fid}"}]
        c["thumb"] = d.get("thumb")
    else:
        what = (a or {}).get("details", "").split("\n")[0] if a else ""
        if r["kind"] == "task":
            c["title"] = f"To-do: {r['title']}"
            c["text"] = (what + ". " if what.startswith("Due") else "") + "Add it to your to-do list?"
            yes = "Add to-do"
        else:
            c["title"] = r["title"] if r["kind"] == "event" else f"Due: {r['title']}"
            c["text"] = (what + ". " if what else "") + "Add it to your calendar?"
            yes = "Add to calendar"
        if astatus == "waiting" and r["status"] != "dismissed":
            c["buttons"] = [{"label": yes, "action": f"approve:{fid}", "main": True}, {"label": "No", "action": f"no:{fid}"}]
        else:
            c["done"] = {"done": "✓ Added", "cancelled": "Skipped", "expired": "Expired"}.get(astatus, "Skipped")
    c["waiting"] = bool(c["buttons"])
    return c


def items(limit=40):
    return [card(r) for r in _rows(limit)]


def _rows(limit):
    rows = db.q("SELECT * FROM findings ORDER BY id DESC LIMIT ?", (limit,))
    for r in rows:
        r["details"] = json.loads(r["details"] or "{}")
    return rows


def waiting_count():
    return sum(1 for r in _rows(60) if card(r)["waiting"])


# ---------------------------------------------------------------- announcing (once per finding)
def popup(fid, key=None):
    """Show (or update) this finding's popup in the corner. key: the "checking…" popup it replaces."""
    from . import notify
    r = _finding(fid)
    if not r:
        return
    c = card(r)
    if not c["waiting"]:
        return
    key = key or r["details"].get("pkey") or f"f{fid}"
    if r["details"].get("pkey") != key:
        db.run("UPDATE findings SET details=json_set(details, '$.pkey', ?) WHERE id=?", (key, fid))
    lines = [c["text"]] if c.get("text") else []
    if r["kind"] == "schedule_request" and c["reply"]:
        lines.append(f"Reply: “{c['reply']}”")
    lines.append(c["seen"])
    notify.popup(key, c["title"], lines, c["buttons"], color=KIND_COLOR.get(r["kind"], "blue"),
                 label=("NOT SURE · " if c["unsure"] else "") + c["label"].upper())


def announce(fid, key=None, tg=True):
    popup(fid, key)
    if tg:
        announce_telegram(fid)


def announce_telegram(fid):
    from . import telegram
    r = _finding(fid)
    if not r:
        return
    c = card(r)
    if not c["waiting"]:
        return
    tag = "Not sure: " if c["unsure"] else ""
    if telegram.configured():
        text = f"{KIND_DOT.get(r['kind'], '📌')} {tag}{c['title']}\n{c.get('text', '')}\n{c['seen']}"
        if r["kind"] == "schedule_request":
            text += "\n\n" + "\n".join(f"• {t['label']}" for t in r["details"].get("times") or [])
            if c["reply"]:
                text += f"\n\nReply you can copy:\n{c['reply']}"
        buttons = [(("🗓 " if b.get("main") and r["kind"] == "schedule_request" else "✓ " if b.get("main") else "")
                    + b["label"], f"ibx:{b['action']}") for b in c["buttons"] if not b["action"].startswith("copy:")]
        if r["kind"] == "schedule_request":
            buttons += [("👍", f"ibx:up:{fid}"), ("👎", f"ibx:down:{fid}")]
        mid = telegram.send(text, buttons=buttons, silent=False)
        if mid:
            db.kv_set(f"tg_find_{fid}", mid)
            if r["details"].get("action"):
                db.kv_set(f"tg_card_{r['details']['action']}", mid)


def _update_telegram(fid, note):
    from . import telegram
    mid = db.kv_get(f"tg_find_{fid}")
    if not (mid and telegram.configured()):
        return
    r = _finding(fid)
    try:
        telegram.api("editMessageText", chat_id=telegram._cfg()["chat"], message_id=mid,
                     text=f"{card(r)['title']}\n\n{note}" if r else note)
    except Exception:
        pass


def _clear_notification(fid):
    import subprocess
    subprocess.Popen(["powershell", "-NoProfile", "-Command",
                      "$null=[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime];"
                      f"[Windows.UI.Notifications.ToastNotificationManager]::History.Remove('f{int(fid)}','secretary','LocalSecretary.Secretary')"],
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# ---------------------------------------------------------------- buttons
def do(action, where):
    """Run one button. Returns (ok, text)."""
    from . import habits, spotter, telegram
    if (action or "").startswith("ppl:"):           # People buttons (saved / same person? / follow-ups / dates)
        from . import people
        return people.act(action, where)
    if (action or "").startswith("trk:"):           # Tracking buttons (to-do cleanup, open Today)
        from . import tracking
        return tracking.act(action, where)
    if (action or "").startswith("meet:"):          # Meeting buttons (join link, directions)
        from . import meetings
        return meetings.act(action, where)
    if (action or "").startswith("mail:"):          # Email buttons (open / done / thumbs / tidy-up). Never sends.
        from . import mail
        return mail.act(action, where)
    m = re.fullmatch(r"(hold):(\d+):(\d)|(approve|no|copy|up|down|why):(\d+)|(open)", action or "")
    if not m:
        return False, "Unknown button."
    if m.group(6):                       # open the Secretary (or bring it to the front) with the Inbox showing
        import time
        from . import window
        OPEN_REQ.update(t=time.time(), page="inbox")
        window.open_app(config.APP_URL + "/#inbox")
        return True, ""
    if m.group(1):
        fid, i = int(m.group(2)), int(m.group(3))
        ok, text = spotter.hold(fid, i, where)
        note = text
    else:
        verb, fid = m.group(4), int(m.group(5))
        r = _finding(fid)
        if not r:
            return False, "That's gone."
        if verb == "approve":
            aid = r["details"].get("action")
            if not aid:
                return False, "Nothing to add."
            ok, text = telegram.decide(int(aid), "approve", where)
        elif verb == "no":
            spotter.dismiss(fid)
            ok, text = True, "Skipped."
        elif verb == "why":                             # read-only: one short reason per offered time
            return True, why_text(r)
        elif verb == "copy":
            from . import hotkeys
            hotkeys._set_clip(r["details"].get("reply") or "")
            return True, "Reply copied. Paste it in the chat."
        else:
            habits.thumbs(fid, verb == "up")
            return True, "Thanks, I'll learn from that."
        note = text
    if ok and (m.group(1) or m.group(4) == "approve"):
        from . import planner
        planner.forget_calendar()                       # the calendar changed: read it fresh next time
    if where != "telegram":
        _update_telegram(fid, note)
    _clear_notification(fid)
    r = _finding(fid)
    if r and where != "popup":                          # pressed elsewhere: take the popup away
        from . import notify
        notify.close_popup(r["details"].get("pkey") or f"f{fid}")
    return ok, text


def why_text(r):
    """"Tue 3pm: Inside Sam's 2pm–4pm window; before your 5pm class" (one line per offered time)."""
    d = r["details"]
    times, why = d.get("times") or [], d.get("why") or []
    lines = [f"{t.get('short') or t.get('label')}: {w}" for t, w in zip(times, why) if w]
    if not lines:
        return "No reasons saved for these times."
    if d.get("why_by") == "code":                          # Qwen4 is still choosing: these are the quick code reasons
        lines.append("(quick reasons; Qwen4 is still choosing)")
    elif d.get("why_by") == "code_only":                   # Qwen4 couldn't answer this time
        lines.append("(quick reasons)")
    return "\n".join(lines)


def from_notification(link):
    """secretary:<action>?t=<secret> from a notification button. The secret stops web pages pressing buttons."""
    from . import notify
    m = re.fullmatch(r"secretary:([a-z]+(?::\d+){0,2})/?\?t=([A-Za-z0-9_\-]+)/?", link.strip(), re.I)
    if not m or not hmac.compare_digest(m.group(2), notify.token()):
        config.log("notification button refused (bad link)")
        return False, "refused"
    ok, text = do(m.group(1).lower(), "notification")
    if text and not m.group(1).startswith("open"):
        notify.show(("✓ " if ok else "✕ ") + text[:110], tag="result")
    return ok, text
