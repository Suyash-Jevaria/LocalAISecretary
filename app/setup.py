"""The Setup page: checks the PC, downloads the AI (with pause and resume), and connects Google and Telegram.
Every step after the AI can be skipped. Nothing is downloaded until the user presses Download."""
import hashlib
import json
import os
import re
import secrets
import shutil
import sys
import subprocess
import threading
import time
import urllib.error
import urllib.request
import zipfile

from . import config, engine, google, llm, telegram, vault
from . import download as download_file

STATE = {"status": "idle", "file": "", "done": 0, "total": 0, "speed": 0, "error": "", "note": ""}   # idle|downloading|checking|unpacking|paused|error|done
_stop = threading.Event()
_lock = threading.Lock()
TMP = os.path.join(config.AI, "download")
MIN_DRIVER = 551
SPARE = 3 * 10**9                       # disk space left free after everything
_seen = {"t": 0.0, "pc": None}
PAIR = {"token": "", "code": "", "bot": ""}


Paused = download_file.Paused


def files(model, vision):
    m = engine.MODELS[model]
    out = [] if engine.has_engine() and not engine.wrong_engine() else [{**f, "path": os.path.join(TMP, f["name"])} for f in engine.engine_files()]
    out += m["files"] + ([m["vision"]] if vision and m["vision"] else [])
    return out


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _got(f):
    return download_file.got(f["path"], f["size"])


def pc():
    """What this PC has (looked up at most every 10 seconds)."""
    if _seen["pc"] and time.time() - _seen["t"] < 10:
        return _seen["pc"]
    card, ram = engine.gpu(), engine.ram_gb()
    free = shutil.disk_usage(config.ROOT).free
    broken = bool(card and card.get("guess"))              # Windows has the card, but NVIDIA's driver doesn't answer
    small = bool(card and card["total"] < engine.SMALL_MIB)
    other = "" if card else engine.other_card()
    drv = int(re.match(r"\d+", card["driver"]).group()) if card and re.match(r"\d+", card["driver"]) else 0
    checks = [
        {"name": "Graphics card", "ok": bool(card and not small),
         "text": " + ".join(f"{c['name']}, {round(c['total'] / 1024)} GB" for c in (engine.pair() or [card])) + (". Works, but 6 GB or more is faster." if small else "") if card
         else (f"{other}. " if other else "") + "No NVIDIA card, so answers will be slow."},
        *([{"name": "NVIDIA driver", "ok": drv >= MIN_DRIVER and not broken,
            "text": "It isn't answering. Update it from nvidia.com, then restart your PC." if broken else
            f"Version {card['driver']}" + ("" if drv >= MIN_DRIVER else f". Update it: {MIN_DRIVER} or newer is needed.")}] if card else []),
        {"name": "Memory (RAM)", "ok": ram >= engine.MODELS["light"]["ram_gb"],
         "text": f"{ram:.0f} GB" + ("" if ram >= engine.MODELS["full"]["ram_gb"] else ". The Full model needs 16 GB.")},
        {"name": "Free disk space", "ok": free > 6 * 10**9, "text": f"{free / 1e9:.0f} GB"},
    ]
    _seen.update(t=time.time(), pc={"checks": checks, "recommended": engine.recommend(card, ram), "free": free,
                                       "warn": {k: engine.warning(k, card, ram) for k in engine.MODELS}})
    return _seen["pc"]


def state():
    p = pc()
    models = []
    for k, m in engine.MODELS.items():
        fs = files(k, False)
        models.append({"id": k, "title": m["title"], "model": m["model"], "about": m["about"], "license": m["license"],
                       "size": sum(f["size"] for f in fs), "left": sum(f["size"] - _got(f) for f in fs),
                       "have": engine.has_engine() and engine.has_model(k), "warn": p["warn"][k], "recommended": k == p["recommended"],
                       "vision": {"size": m["vision"]["size"], "have": engine._have(m["vision"])} if m["vision"] else None})
    return {"checks": p["checks"], "models": models, "chosen": engine.chosen(), "installed": engine.installed(), "job": dict(STATE),
            "ai": {"status": llm.STATE["status"], "detail": llm.STATE["detail"]}, "google": google.status(),
            "telegram": {"connected": telegram.configured(), "bot": PAIR["bot"], "code": PAIR["code"]}, "redirect": google.REDIRECT, "startup": startup(),
            "resume": bool(config.settings().get("download"))}


# ---------------------------------------------------------------- downloading
def _hash(path):
    h, n = hashlib.sha256(), 0
    size = _size(path) or 1
    with open(path, "rb") as f:
        while chunk := f.read(4 << 20):
            if _stop.is_set():
                raise Paused()
            h.update(chunk)
            n += len(chunk)
            STATE["speed"] = round(100 * n / size)         # while checking: percent checked
    return h.hexdigest()


def fetch(f, base=0):
    """One file into f['path']: carries on where it stopped, and only keeps it if the size and SHA-256 are right."""
    part = f["path"] + ".part"
    if _size(f["path"]) == f["size"]:
        return

    def report(done, speed, note):
        STATE.update(done=base + done, speed=speed, note=note)
    STATE.update(status="downloading", file=f["name"], done=base + download_file.got(f["path"], f["size"]))
    download_file.fetch(f["url"], f["size"], f["path"], _stop, report, config.log)
    STATE.update(status="checking", speed=0, note="")
    if _size(part) != f["size"] or _hash(part) != f["sha"]:
        download_file.forget(f["path"])
        raise RuntimeError(f"{f['name']} didn't match its checksum, so it was deleted. Press Download to get it again.")
    os.replace(part, f["path"])
    download_file.forget(f["path"])


def _unpack():
    """llama.cpp from its two zip files into ai\\llama, flat, programs and libraries only."""
    STATE.update(status="unpacking", file="llama.cpp")
    dest = os.path.dirname(config.LLAMA_EXE)
    os.makedirs(dest, exist_ok=True)
    zips = [os.path.join(TMP, f["name"]) for f in engine.engine_files()]
    if engine.wrong_engine():                                     # an NVIDIA card was added: the old engine makes room
        llm.stop()
    for z in zips:
        with zipfile.ZipFile(z) as zf:
            for i in zf.infolist():
                name = os.path.basename(i.filename)
                if name and (name.lower().endswith((".dll", ".exe")) or name.startswith("LICENSE")):
                    with zf.open(i) as src, open(os.path.join(dest, name), "wb") as out:
                        shutil.copyfileobj(src, out)
    shutil.copyfile(os.path.join(dest, "llama-server.exe"), config.LLAMA_EXE + ".tmp")
    os.replace(config.LLAMA_EXE + ".tmp", config.LLAMA_EXE)      # last, so a half-finished unpack never counts as installed
    for z in zips:
        os.remove(z)


def _run(model, vision):
    try:
        todo, base = files(model, vision), 0
        STATE.update(total=sum(f["size"] for f in todo), done=0, error="")
        for f in todo:
            fetch(f, base)
            base += f["size"]
            STATE["done"] = base
        if not engine.has_engine() or engine.wrong_engine():
            _unpack()
        STATE.update(status="done", file="", speed=0, note="")
        config.save_setting("download", None)
        config.log("setup: downloads finished")
        use(model)
    except Paused:
        STATE.update(status="paused", speed=0, note="")
    except Exception as e:
        config.log("setup: failed:", type(e).__name__, e)
        STATE.update(status="error", error=str(e) if isinstance(e, RuntimeError) else f"Something went wrong: {e}", speed=0, note="")


def download(model, vision=False):
    if model not in engine.MODELS:
        raise ValueError("Unknown model.")
    need = sum(f["size"] - _got(f) for f in files(model, vision))
    if shutil.disk_usage(config.ROOT).free < need + SPARE:
        raise ValueError(f"Not enough disk space. This needs {(need + SPARE) / 1e9:.0f} GB free.")
    with _lock:
        if STATE["status"] in ("downloading", "checking", "unpacking"):
            return
        _stop.clear()
        STATE.update(status="downloading", error="", file="", note="")
    config.save_setting("download", {"model": model, "vision": bool(vision), "paused": False})      # carries on after a restart
    threading.Thread(target=_run, args=(model, vision), daemon=True).start()


def carry_on():
    """At the start: a download that was running when Orbitary closed goes on by itself. A paused one stays paused."""
    job = config.settings().get("download")
    if not isinstance(job, dict) or job.get("model") not in engine.MODELS or config.DEMO:
        return
    model, vision = job["model"], bool(job.get("vision"))
    todo = files(model, vision)
    STATE.update(total=sum(f["size"] for f in todo), done=sum(_got(f) for f in todo))
    if job.get("paused"):
        STATE["status"] = "paused"
        return
    try:
        download(model, vision)
    except ValueError as e:
        STATE.update(status="error", error=str(e))


def use(model):
    """Switch to a downloaded model and (re)start the AI with fresh settings for this PC."""
    if not (engine.has_engine() and engine.has_model(model)):
        raise ValueError("That model isn't downloaded yet.")
    config.save_setting("model", model)
    config.save_setting("engine_step", 0)
    if not engine.vision_ready():
        config.save_setting("image_mode", False)
    llm.forget_saved()                          # the saved copy only fits the model that made it

    def restart():
        llm.stop()
        t = time.time()
        while llm.healthy(1) and time.time() - t < 20:
            time.sleep(0.5)
        llm.start()
    threading.Thread(target=restart, daemon=True).start()


# ---------------------------------------------------------------- Telegram: paste the bot's token, then send it a code
def _tg(method, **params):
    req = urllib.request.Request(f"https://api.telegram.org/bot{PAIR['token']}/{method}", data=json.dumps(params).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())["result"]
    except urllib.error.HTTPError:
        raise ValueError("Telegram didn't accept that token. Copy it again from @BotFather.") from None
    except OSError:
        raise ValueError("Couldn't reach Telegram. Check your internet.") from None


def telegram_token(token):
    token = token.strip()
    if not re.fullmatch(r"\d{5,}:[\w-]{20,}", token):
        raise ValueError("That doesn't look like a bot token. It looks like 123456789:ABC...")
    PAIR.update(token=token, bot="", code="")
    PAIR["bot"] = _tg("getMe")["username"]
    PAIR["code"] = f"{secrets.randbelow(10**6):06d}"       # only the person looking at this page can pair a phone


def telegram_pair():
    if not PAIR["code"]:
        raise ValueError("Paste the bot token first.")
    for u in _tg("getUpdates", timeout=0):
        m = u.get("message") or {}
        if (m.get("text") or "").strip() == PAIR["code"] and (m.get("chat") or {}).get("type") == "private":
            vault.put("telegram", {"token": PAIR["token"], "chat": str(m["chat"]["id"])})
            _tg("getUpdates", offset=u["update_id"] + 1, timeout=0)
            PAIR.update(token="", code="")
            if telegram.STATE["status"] == "off":
                threading.Thread(target=telegram.worker, daemon=True).start()
            telegram.send("Connected. You can chat with Orbitary here, and approve things from your phone.")
            return
    raise ValueError(f"No message with {PAIR['code']} yet. Send it to @{PAIR['bot']}, then press the button again.")


def _startup_link():
    return os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs", "Startup", "Orbitary.lnk")


def startup(on=None):
    """Start Orbitary when the user signs in to Windows. on: True/False to change it, None to only look."""
    link = _startup_link()
    if on is True:
        exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        env = {**os.environ, "ORB_LINK": link, "ORB_EXE": exe if os.path.exists(exe) else sys.executable, "ORB_DIR": config.ROOT,
               "ORB_ARGS": f'"{os.path.join(config.ROOT, "Orbitary.pyw")}" --minimized', "ORB_ICON": os.path.join(config.ROOT, "orbitary.ico")}
        ps = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:ORB_LINK); $s.TargetPath = $env:ORB_EXE; "
              "$s.Arguments = $env:ORB_ARGS; $s.WorkingDirectory = $env:ORB_DIR; $s.IconLocation = $env:ORB_ICON; $s.Save()")
        try:
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env, timeout=30, capture_output=True,
                           creationflags=engine.NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            pass
        if not os.path.exists(link):
            raise ValueError("Windows didn't let Orbitary add itself to your Startup folder.")
    elif on is False and os.path.exists(link):
        os.remove(link)
    return os.path.exists(link)


def act(body):
    """One button on the Setup page. Returns the new state, or raises ValueError with a plain sentence."""
    do = body.get("do")
    if do == "download":
        download(str(body.get("model")), bool(body.get("vision")))
    elif do == "resume":                                          # the same download as before, also after a restart
        job = config.settings().get("download") or {}
        download(str(job.get("model")), bool(job.get("vision")))
    elif do == "pause":
        _stop.set()
        job = config.settings().get("download")
        if job:
            config.save_setting("download", {**job, "paused": True})
    elif do == "use":
        use(str(body.get("model")))
    elif do == "google_key":
        google.set_client(str(body.get("json") or ""), str(body.get("id") or ""), str(body.get("secret") or ""))
    elif do == "tg_token":
        telegram_token(str(body.get("token") or ""))
    elif do == "tg_pair":
        telegram_pair()
    elif do == "startup":
        startup(bool(body.get("on")))
    else:
        raise ValueError("Unknown button.")
    return state()
