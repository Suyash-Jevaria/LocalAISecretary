"""Telegram: chat with the Secretary from the phone, get reminders and check-ins, approve actions with buttons.
Only the user's own chat id (from the vault) is answered. The bot token is never logged."""
import json
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

from . import agent, config, db, vault

HELP = ("I'm your Secretary, running on your PC. Ask about your calendar, email, notes and to-dos, have me text someone, "
        "or look things up.\n\n/new - start a fresh conversation\n/memory - what I remember about you")
STATE = {"status": "off", "detail": ""}   # off | on | error


def _cfg():
    return vault.get("telegram") or {}


def configured():
    c = _cfg()
    return bool(c.get("token") and c.get("chat"))


def api(method, timeout=70, **params):
    req = urllib.request.Request(f"https://api.telegram.org/bot{_cfg()['token']}/{method}",
                                 data=json.dumps(params).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def clean(text):
    """Telegram plain text shows markdown symbols literally."""
    text = (text or "").strip()
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?m)^#{1,6}\s*", "", text)
    text = re.sub(r"(?m)^(\s*)[*•]\s+", r"\1- ", text)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
                  lambda m: m.group(2) if m.group(1) in m.group(2) else f"{m.group(1)}: {m.group(2)}", text)


def send(text, buttons=None, chat=None, silent=False):
    """Send a message (split at 4000 chars). buttons: [(label, callback_data), ...] on the last part. Returns message id."""
    if not configured():
        return None
    chat = chat or _cfg()["chat"]
    text = clean(text) or "(empty)"
    parts = []
    while text:
        if len(text) <= 4000:
            parts.append(text)
            break
        cut = text.rfind("\n", 0, 4000)
        cut = cut if cut > 1000 else 4000
        parts.append(text[:cut])
        text = text[cut:].lstrip()
    mid = None
    for i, p in enumerate(parts):
        params = {"chat_id": chat, "text": p, "disable_web_page_preview": True, "disable_notification": silent}
        if buttons and i == len(parts) - 1:
            params["reply_markup"] = {"inline_keyboard": [[{"text": b, "callback_data": d} for b, d in buttons]]}
        try:
            mid = api("sendMessage", **params)["result"]["message_id"]
        except Exception as e:
            config.log("telegram send failed:", type(e).__name__)
    return mid


def send_action(a):
    """An Approve / Cancel card for a prepared action."""
    mid = send(f"Needs your approval:\n{a['summary']}\n\n{a.get('details') or ''}".strip(),
               buttons=[("✓ Approve", f"act:{a['id']}:approve"), ("✕ Cancel", f"act:{a['id']}:cancel")])
    if mid:
        db.kv_set(f"tg_card_{a['id']}", mid)


def decide(aid, decision, where):
    """Approve / Cancel from the window or Telegram (whichever comes first). Returns (ok, text)."""
    from . import tools
    row = db.action(aid)
    if not row or row["status"] != "waiting":
        return False, "That was already handled."
    if decision == "approve":
        ok, text = tools.execute(aid)
        text = ("✓ " if ok else "✕ ") + text
        db.add_message("assistant", text, where, tools=["✅ Approved"])
    else:
        db.set_action(aid, "cancelled")
        ok, text = True, "Cancelled: " + row["summary"]
        db.add_message("assistant", text, where, tools=["✕ Cancelled"])
    card = db.kv_get(f"tg_card_{aid}")
    if card and configured():        # take the buttons off the Telegram card and say what happened
        try:
            api("editMessageText", chat_id=_cfg()["chat"], message_id=card,
                text=f"{row['summary']}\n\n{text}" + ("" if where == "telegram" else " (from the app)"))
        except Exception:
            pass
    return ok, text


def _chat(text, sent_at):
    if sent_at and time.time() - sent_at > 300:
        when = datetime.fromtimestamp(sent_at).strftime("%a %I:%M %p").replace(" 0", " ")
        send(f"↩️ You sent this at {when}, while I was off. Answering now:\n\"{text[:200]}\"", silent=True)
    before = db.q("SELECT COALESCE(MAX(id), 0) AS m FROM actions", one=True)["m"]
    job = agent.new_job(text, "telegram")
    result = {}
    worker_t = threading.Thread(target=lambda: result.update(reply=agent.handle(text, "telegram", job)), daemon=True)
    worker_t.start()
    # One live message: a moving bar with what it's doing, then the reply streaming in, edited about once a second
    # (Telegram's limit for edits), and finally replaced by the full answer.
    chat, mid, shown, tick = _cfg()["chat"], None, "", 0
    while worker_t.is_alive():
        worker_t.join(1.1)
        if not worker_t.is_alive():
            break
        tick += 1
        el = int(time.time() - job["started"])
        head = f"{job['now']}… {el}s"             # e.g. "🧠 Thinking… 3s", then the reply streams in
        partial = clean(job["partial"])
        body = (partial[-3500:] + " ▍") if partial else head
        if body == shown:
            continue
        try:
            if mid is None:
                mid = api("sendMessage", timeout=15, chat_id=chat, text=body, disable_web_page_preview=True,
                          disable_notification=True)["result"]["message_id"]
            else:
                api("editMessageText", timeout=15, chat_id=chat, message_id=mid, text=body, disable_web_page_preview=True)
            shown = body
        except Exception:
            pass
    reply = clean(result.get("reply") or job.get("reply") or "(no answer)")
    if mid is not None and len(reply) <= 4000:
        try:
            api("editMessageText", timeout=15, chat_id=chat, message_id=mid, text=reply, disable_web_page_preview=True)
        except Exception:
            send(reply)
    else:
        if mid is not None:
            try:
                api("deleteMessage", timeout=15, chat_id=chat, message_id=mid)
            except Exception:
                pass
        send(reply)
    for a in db.waiting_actions():    # anything this message prepared gets its buttons here
        if a["id"] > before:
            send_action(a)


def _handle(upd):
    chat = _cfg()["chat"]
    cb = upd.get("callback_query")
    if cb:
        if str((cb.get("message") or {}).get("chat", {}).get("id")) != chat:
            return
        m = re.fullmatch(r"act:(\d+):(approve|cancel)", cb.get("data") or "")
        note = ""
        if m:
            ok, note = decide(int(m.group(1)), m.group(2), "telegram")
        try:
            api("answerCallbackQuery", timeout=10, callback_query_id=cb["id"], text=note[:190])
        except Exception:
            pass
        return
    msg = upd.get("message") or {}
    if str((msg.get("chat") or {}).get("id", "")) != chat:
        if msg:
            config.log("telegram: ignored a message from another chat")
        return
    text = (msg.get("text") or msg.get("caption") or "").strip()
    if not text:
        send("I can only read text messages for now.")
        return
    if text in ("/start", "/help"):
        send(HELP)
    elif text == "/new":
        db.new_session()
        send("Started a fresh conversation. Your notes, to-dos and memories are kept.")
    elif text == "/memory":
        facts = db.notes("profile")
        send(("What I remember about you:\n" + "\n".join(f"#{f['id']} {f['text']}" for f in facts)
              + "\n\nSay \"forget #N\" to remove one.") if facts else "I haven't saved anything about you yet.")
    else:
        threading.Thread(target=_chat, args=(text, msg.get("date")), daemon=True).start()


def worker():
    if not configured():
        STATE.update(status="off", detail="not set up")
        return
    STATE.update(status="on", detail="")
    config.log("telegram: listening")
    while True:
        try:
            res = api("getUpdates", offset=db.kv_get("tg_offset", 0), timeout=50,
                      allowed_updates=["message", "callback_query"])
            for upd in res.get("result", []):
                db.kv_set("tg_offset", upd["update_id"] + 1)
                try:
                    _handle(upd)
                except Exception as e:
                    config.log("telegram: message failed:", type(e).__name__, e)
            STATE.update(status="on", detail="")
        except urllib.error.HTTPError as e:
            if e.code == 401:
                STATE.update(status="error", detail="the bot token was rejected")
                config.log("telegram: token rejected (401), stopping")
                return
            STATE.update(status="error", detail="another program is using this bot" if e.code == 409 else f"HTTP {e.code}")
            config.log("telegram: HTTP", e.code)
            time.sleep(30 if e.code == 409 else 10)
        except Exception as e:
            STATE.update(status="error", detail="offline")
            config.log("telegram: loop error:", type(e).__name__)
            time.sleep(10)
