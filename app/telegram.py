"""Telegram: chat with the Secretary from the phone, get reminders and check-ins, approve actions with buttons.
Only the user's own chat id (from the vault) is answered. The bot token is never logged."""
import json
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

from . import agent, config, db, monitor, vault

HELP = ("I'm your Secretary, running on your PC. Ask about your calendar, email, notes and to-dos, have me text someone, "
        "or look things up.\n\n/new - start a fresh conversation\n/memory - what I remember about you\n"
        "/images on, /images off - the Image maker\n\nPhotos: add a caption to say what to do. \"Add this to my calendar\" "
        "or a question reads the photo; \"make it night time\" edits it; no caption saves a business card to People.")
STATE = {"status": "off", "detail": ""}   # off | on | error


def _cfg():
    return vault.get("telegram") or {}


def configured():
    c = _cfg()
    return bool(c.get("token") and c.get("chat"))


def api(method, timeout=70, **params):
    """timeout = how long this PC waits. poll = how long Telegram holds getUpdates open (long polling)."""
    if "poll" in params:
        params["timeout"] = params.pop("poll")
    req = urllib.request.Request(f"https://api.telegram.org/bot{_cfg()['token']}/{method}",
                                 data=json.dumps(params).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        res = json.loads(r.read())
    if method in ("sendMessage", "editMessageText"):
        monitor.phone("out")
    return res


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
        for attempt in range(3):                          # a dropped connection shouldn't lose an alert
            try:
                mid = api("sendMessage", timeout=20, **params)["result"]["message_id"]
                break
            except urllib.error.HTTPError as e:
                config.log("telegram send failed: HTTP", e.code)
                if e.code != 429:
                    break
                time.sleep(5)
            except Exception as e:
                config.log("telegram send failed:", type(e).__name__, "(try", attempt + 1, "of 3)")
                time.sleep(3)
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
    try:                             # Autopilot learns from Approve / Cancel on the cards it made
        from . import spotter
        spotter.on_decided(aid, decision)
    except Exception as e:
        config.log("habit feedback failed:", type(e).__name__, e)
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


# ---------------------------------------------------------------- photo editing from the phone
PENDING_EDIT = {}       # short key -> (file_id, caption) while the user decides to turn on the Image maker


def _bar(frac, width=16):
    n = max(0, min(width, round(frac * width)))
    return "█" * n + "░" * (width - n)


def _download(file_id):
    """Fetch a photo the user sent (kept in memory only; it isn't saved unless the edit result is)."""
    path = api("getFile", timeout=30, file_id=file_id)["result"]["file_path"]
    with urllib.request.urlopen(f"https://api.telegram.org/file/bot{_cfg()['token']}/{path}", timeout=60) as r:
        return r.read()


def send_photo(file_path, caption=""):
    import uuid
    boundary = uuid.uuid4().hex
    with open(file_path, "rb") as f:
        img = f.read()
    crlf = bytes([13, 10])
    parts = []
    for k, v in (("chat_id", _cfg()["chat"]), ("caption", clean(caption)[:1000])):
        parts += [b"--" + boundary.encode(), f'Content-Disposition: form-data; name="{k}"'.encode(), b"", str(v).encode("utf-8")]
    parts += [b"--" + boundary.encode(), b'Content-Disposition: form-data; name="document"; filename="edited.png"',
              b"Content-Type: image/png", b"", img, b"--" + boundary.encode() + b"--", b""]
    req = urllib.request.Request(f"https://api.telegram.org/bot{_cfg()['token']}/sendDocument", data=crlf.join(parts),
                                 method="POST", headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
    with urllib.request.urlopen(req, timeout=120) as r:
        res = json.loads(r.read())
    monitor.phone("out")
    return res


def _status_msg(mid, text):
    try:
        if mid:
            api("editMessageText", timeout=15, chat_id=_cfg()["chat"], message_id=mid, text=text)
            return mid
    except Exception:
        return mid
    try:
        return api("sendMessage", timeout=15, chat_id=_cfg()["chat"], text=text)["result"]["message_id"]
    except Exception:
        return None


def _edit_photo(file_id, caption, turn_on=False):
    import base64
    from . import imagegen
    if not caption:
        send("Got the photo. Send it again with a caption saying what to change, e.g. \"make it night time\".")
        return
    st = imagegen.STATE["status"]
    if st != "ready" and not turn_on:
        if not imagegen.status()["can_edit"] or not imagegen.available():
            send("Photo editing isn't set up on the PC yet.")
            return
        key = str(int(time.time() * 1000))[-9:]
        PENDING_EDIT.clear()
        PENDING_EDIT[key] = (file_id, caption)
        send("The Image maker is off. Turn it on to edit this? Qwen4 pauses while it's on (send /images off after).",
             buttons=[("🎨 Turn on and edit", "img:" + key)])
        return
    mid = None
    try:
        if st != "ready":
            imagegen.turn_on()
            t = time.time()
            while imagegen.STATE["status"] == "starting" and time.time() - t < 240:
                mid = _status_msg(mid, f"Turning on the Image maker…\n{_bar(min(.95, (time.time() - t) / 40))}  "
                                       f"{int(time.time() - t)}s")
                time.sleep(4)
            if imagegen.STATE["status"] != "ready":
                send("Couldn't turn on the Image maker: " + (imagegen.STATE["detail"] or imagegen.STATE["status"]))
                return
        ref = base64.b64encode(_download(file_id)).decode("ascii")
        jid = imagegen.generate(caption, ref_b64=ref)
        t = time.time()
        while True:
            j = imagegen.JOBS.get(jid) or {}
            if j.get("status") in ("completed", "failed", "cancelled"):
                break
            pr = j.get("progress") or {}
            frac = (.15 + .75 * (pr.get("completed") or 0) / pr["total"]) if pr.get("stage") == "sampling" and pr.get("total") \
                else .93 if pr.get("stage") in ("vae_decode", "encoding", "tiling") else .05
            mid = _status_msg(mid, f"🎨 Editing: {caption[:60]}\n{_bar(frac)} {int(frac * 100)}%  {int(time.time() - t)}s")
            time.sleep(4)
        if j.get("status") != "completed":
            _status_msg(mid, f"✕ Edit {j.get('status')}: {j.get('error') or ''}")
            return
        _status_msg(mid, f"✓ Edited in {int(time.time() - t)}s\n{_bar(1)} 100%")
        send_photo(imagegen.file_path(j["file"]), caption)
        config.log("telegram: photo edit sent")
    except Exception as e:
        config.log("telegram: photo edit failed:", type(e).__name__, e)
        send(f"Couldn't edit the photo: {e}")


PEOPLE_WORDS = re.compile(r"\b(met|meet|card|contact|person|people|save|business|name ?tag|linkedin)\b", re.I)
# a photo whose caption asks about what's IN it (a flyer, a syllabus, an invite): read it and pass it to chat
ASK_WORDS = re.compile(r"\b(calendar|event|schedul\w*|remind\w*|deadline|due|to-?dos?|tasks?|appointment|meeting|invite|"
                       r"rsvp|flyer|poster|syllabus|exam|quiz|class|what|when|where|who|why|how|read|summar\w*|explain|"
                       r"translate|text|solve|answer|notes?)\b|\?", re.I)
# a caption that asks to change the picture itself: the Image maker
EDIT_WORDS = re.compile(r"\b(make|turn|change|edit|remove|replace|add|put|draw|paint|style|colou?r|background|cartoon|"
                        r"anime|brighter|darker|night|sunset|blur|restore|upscale)\b", re.I)


def photo_route(caption):
    """chat | edit | people, for a photo sent with this caption (no caption = People, e.g. a business card)."""
    if not caption:
        return "people"
    if ASK_WORDS.search(caption):
        return "chat"
    if EDIT_WORDS.search(caption):
        return "edit"
    if PEOPLE_WORDS.search(caption):
        return "people"
    return "chat"


def _photo_chat(file_id, caption, sent_at):
    """Read the text in the photo (Windows OCR, on this PC) and send it to chat with the caption, so "add this to my
    calendar" makes the usual Approve card. The photo is kept in memory only."""
    import base64
    from . import hotkeys
    send("📷 Reading the photo on your PC…", silent=True)
    try:
        text = hotkeys.read_text(base64.b64encode(_download(file_id)).decode("ascii"))
    except Exception as e:
        config.log("telegram: photo read failed:", type(e).__name__, e)
        send(f"Couldn't read that photo: {type(e).__name__}")
        return
    if not text:
        send("I couldn't find any text in that photo. Type the details, or send a clearer photo.")
        return
    _chat(f"{caption}\n\n[Photo sent from Telegram. Text read from it:]\n{text[:4000]}", sent_at)


def _people_photo(file_id, caption):
    from . import people
    send("👤 Reading the card on your PC…", silent=True)
    try:
        res, _ = people.add_photo(_download(file_id), caption, "photo")
        if not res:
            send("I couldn't find a name in that photo. Add a caption like \"met her at the career fair\" or type the name.")
    except Exception as e:
        config.log("telegram: people photo failed:", type(e).__name__, e)
        send(f"Couldn't read that photo: {type(e).__name__}")


def _people_vcf(file_id):
    from . import people
    try:
        r = people.import_vcf(_download(file_id).decode("utf-8", "replace"))
        send(f"👤 Imported {r['saved']} contacts into People."
             + (f" {r['duplicates']} have the same name as someone saved: check them on the People page." if r["duplicates"] else ""))
    except Exception as e:
        config.log("telegram: vcf import failed:", type(e).__name__, e)
        send(f"Couldn't import that file: {type(e).__name__}")


def _handle(upd):
    chat = _cfg()["chat"]
    cb = upd.get("callback_query")
    if cb:
        if str((cb.get("message") or {}).get("chat", {}).get("id")) != chat:
            return
        monitor.phone("in")
        if (cb.get("data") or "").startswith("img:"):      # "Turn on Image maker" for a waiting photo edit
            pend = PENDING_EDIT.pop(cb["data"][4:], None)
            try:
                api("answerCallbackQuery", timeout=10, callback_query_id=cb["id"],
                    text="Turning on the Image maker…" if pend else "That photo expired; send it again.")
            except Exception:
                pass
            if pend:
                threading.Thread(target=_edit_photo, args=(pend[0], pend[1], True), daemon=True).start()
            return
        m = re.fullmatch(r"act:(\d+):(approve|cancel)", cb.get("data") or "")
        h = re.fullmatch(r"hold:(\d+):(\d)", cb.get("data") or "")
        hk = re.fullmatch(r"hab([kx]):([\d,]+)", cb.get("data") or "")
        if hk:                                               # Keep all / Skip all new habits
            from . import habits
            for hid in hk.group(2).split(","):
                habits.decide(int(hid), hk.group(1) == "k")
            note = "Kept ✓" if hk.group(1) == "k" else "Skipped ✕"
            try:
                api("editMessageText", timeout=15, chat_id=chat, message_id=cb["message"]["message_id"],
                    text=(cb["message"].get("text") or "") + "\n\n" + note)
                api("answerCallbackQuery", timeout=15, callback_query_id=cb["id"], text=note)
            except Exception:
                pass
            return
        ib = re.fullmatch(r"ibx:(.+)", cb.get("data") or "")
        if ib:                                               # an Autopilot card (same buttons as the PC notification)
            from . import inbox
            ok, note = inbox.do(ib.group(1), "telegram")
            if ib.group(1).startswith(("hold:", "approve:", "no:")):
                try:
                    fid = int(ib.group(1).split(":")[1])
                    api("editMessageText", timeout=15, chat_id=chat, message_id=cb["message"]["message_id"],
                        text=(inbox.card(inbox._finding(fid))["title"] if inbox._finding(fid) else "") + "\n\n" + note)
                except Exception:
                    pass
            try:
                api("answerCallbackQuery", timeout=15, callback_query_id=cb["id"], text=note[:190])
            except Exception:
                pass
            return
        hb = re.fullmatch(r"hab:(\d+):(yes|no)", cb.get("data") or "")
        fb = re.fullmatch(r"fb:(\d+):(up|down)", cb.get("data") or "")
        note = ""
        if hb or fb:                                         # keep / wrong on a habit, or 👍 / 👎 on a suggestion
            from . import habits
            if hb:
                habits.decide(int(hb.group(1)), hb.group(2) == "yes")
                note = "Kept ✓" if hb.group(2) == "yes" else "Got it, I won't use that ✕"
            else:
                habits.thumbs(int(fb.group(1)), fb.group(2) == "up")
                note = "Thanks, I'll learn from that"
            try:
                api("editMessageReplyMarkup", timeout=15, chat_id=chat, message_id=cb["message"]["message_id"],
                    reply_markup={"inline_keyboard": []})
                if hb:
                    api("editMessageText", timeout=15, chat_id=chat, message_id=cb["message"]["message_id"],
                        text=(cb["message"].get("text") or "") + "\n\n" + note)
            except Exception:
                pass
        elif m:
            ok, note = decide(int(m.group(1)), m.group(2), "telegram")
        elif h:                                              # Autopilot: "Hold Thu 4pm" for a scheduling question
            from . import spotter
            ok, note = spotter.hold(int(h.group(1)), int(h.group(2)), "telegram")
            try:
                api("editMessageReplyMarkup", timeout=15, chat_id=chat, message_id=cb["message"]["message_id"],
                    reply_markup={"inline_keyboard": []})
            except Exception:
                pass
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
    monitor.phone("in")
    text = (msg.get("text") or msg.get("caption") or "").strip()
    doc = msg.get("document") or {}
    photo = (msg.get("photo") or [None])[-1] or (doc if str(doc.get("mime_type", "")).startswith("image/") else None)
    if doc and (str(doc.get("file_name", "")).lower().endswith(".vcf") or "vcard" in str(doc.get("mime_type", ""))):
        threading.Thread(target=_people_vcf, args=(doc["file_id"],), daemon=True).start()     # iPhone contacts export
        return
    if photo:
        route = photo_route(text)
        if route == "people":                             # a business card / name tag: People
            threading.Thread(target=_people_photo, args=(photo["file_id"], text), daemon=True).start()
        elif route == "edit":                             # "make it night time": edit it with the Image maker
            threading.Thread(target=_edit_photo, args=(photo["file_id"], text), daemon=True).start()
        else:                                             # "add this to my calendar": read it, then chat
            threading.Thread(target=_photo_chat, args=(photo["file_id"], text, msg.get("date")), daemon=True).start()
        return
    if text.lower() in ("/images on", "/images off"):
        from . import imagegen
        try:
            imagegen.turn_on() if text.lower().endswith("on") else imagegen.turn_off()
            send("Turning the Image maker " + ("on (Qwen4 pauses; about 30 s)." if text.lower().endswith("on")
                                              else "off. Qwen4 will be back in about 1-2 minutes."))
        except ValueError as e:
            send(str(e))
        return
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
            res = api("getUpdates", offset=db.kv_get("tg_offset", 0), timeout=65, poll=50,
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
