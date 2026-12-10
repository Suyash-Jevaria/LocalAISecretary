"""Secretary notifications: Windows notifications that show as "Secretary" (its own name and icon), with buttons that
work right from the notification (Hold a time, Add to calendar, Copy reply, Not now...). They never steal focus, fade by
themselves and wait in the Windows notification panel if missed.

How the buttons work: each one opens a secretary: link, which Windows hands to app/act.py (no window), which tells the
running app. Every link carries a secret only this PC knows, so a web page can't press a button for the user."""
import json
import os
import secrets
import subprocess
import sys
import threading
import winreg

from . import config, db

AUMID = "LocalSecretary.Secretary"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_lock = threading.Lock()


def token():
    t = db.kv_get("notify_token")
    if not t:
        t = secrets.token_urlsafe(24)
        db.kv_set("notify_token", t)
    return t


def _pythonw():
    exe = sys.executable
    w = os.path.join(os.path.dirname(exe), "pythonw.exe")
    return w if os.path.exists(w) else exe


def setup():
    """Registers (for this Windows user only) the "Secretary" name/icon for notifications and the secretary: link."""
    icon = os.path.join(config.ROOT, "secretary.ico")
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{AUMID}") as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "Secretary")
            if os.path.exists(icon):
                winreg.SetValueEx(k, "IconUri", 0, winreg.REG_SZ, icon)
            winreg.SetValueEx(k, "ShowInSettings", 0, winreg.REG_DWORD, 1)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\secretary") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:Secretary")
            winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\secretary\shell\open\command") as k:
            act = os.path.join(config.ROOT, "app", "act.py")
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f'"{_pythonw()}" -I "{act}" "%1"')
    except OSError as e:
        config.log("notifications: setup failed:", e)


# ---------------------------------------------------------------- the Secretary's own popups (app/popup.py)
_pops = []                               # [{seq, key, ...}] newest last; popup.py asks for the ones after its last seq
_seq = [0]
_poll = {"t": 0.0, "proc": None}
_plock = threading.Lock()


def popup(key, title, lines=(), buttons=(), color="blue", label="SECRETARY · AUTOPILOT", busy=False):
    """Show (or update, same key) a popup. buttons: [{"label", "action", "main"}]. Falls back to a Windows
    notification if the popup helper isn't running."""
    with _plock:
        _seq[0] += 1
        _pops.append({"seq": _seq[0], "key": key, "title": str(title)[:160], "lines": [str(x)[:260] for x in lines if x][:3],
                      "buttons": list(buttons)[:6], "color": color, "label": label, "busy": busy})
        del _pops[:-60]
    if not popups_running() and not busy:
        show(title, lines, [(b["label"], b["action"]) for b in buttons][:5], tag=key[:60])


def close_popup(key):
    with _plock:
        _seq[0] += 1
        _pops.append({"seq": _seq[0], "key": key, "close": True})


def popups_after(seq):
    import time
    _poll["t"] = time.time()
    with _plock:
        if seq < 0:                      # the popup helper just started: don't replay old popups
            return [], _seq[0]
        return [p for p in _pops if p["seq"] > seq], _seq[0]


def popups_running():
    import time
    return time.time() - _poll["t"] < 5


def start_popups():
    """Starts app/popup.py (and starts it again if it ever stops)."""
    import time

    def keep():
        while True:
            p = _poll["proc"]
            if not p or p.poll() is not None:
                _poll["proc"] = subprocess.Popen([_pythonw(), "-I", os.path.join(config.ROOT, "app", "popup.py")],
                                                 creationflags=NO_WINDOW)
            time.sleep(10)
    threading.Thread(target=keep, daemon=True).start()


def stop_popups():
    p = _poll["proc"]
    if p and p.poll() is None:
        p.kill()


def link(action):
    return f"secretary:{action}?t={token()}"


def show(title, lines=(), buttons=(), tag=None, sticky=False):
    """title: first line. lines: up to 2 more. buttons: [(label, action)] (max 5), where action is what /api/toast does:
    hold:<finding>:<i> | approve:<action id> | cancel:<action id> | ignore:<finding> | copy:<finding> | open.
    Clicking the notification itself opens the Inbox. Runs in the background; never raises."""
    data = {"aumid": AUMID, "title": str(title)[:120], "lines": [str(x)[:220] for x in lines if x][:2],
            "launch": link("open"), "buttons": [{"label": str(lb)[:40], "url": link(a)} for lb, a in buttons][:5],
            "tag": (tag or "")[:60], "sticky": bool(sticky)}

    def run():
        with _lock:
            try:
                r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                    os.path.join(config.ROOT, "app", "toast.ps1")],
                                   input=json.dumps(data).encode("utf-8"), capture_output=True, timeout=30,
                                   creationflags=NO_WINDOW)
                if r.returncode:
                    config.log("notification failed:", r.stderr.decode("utf-8", "replace")[-300:])
            except Exception as e:
                config.log("notification failed:", type(e).__name__, e)
    threading.Thread(target=run, daemon=True).start()
