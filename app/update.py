"""New versions, in place. Once a day this asks GitHub which version is the newest. Nothing is downloaded or changed until
the user presses Update. Then only Orbitary's own code is replaced: the AI, chats, settings and Python stay where they are.

The swap itself is done by apply_update.py after Orbitary has closed. It keeps the old code and puts it back if the new
version doesn't start."""
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile

from . import config, jobs

LATEST = "https://api.github.com/repos/Suyash-Jevaria/Orbitary/releases/latest"
FOLDER = os.path.join(config.ROOT, "update")
KEEP = ("ai", "data", "demo-data", "logs", "runtime", "update")      # an update never touches these
STATE = {"status": "idle", "version": "", "error": ""}               # idle | checking | newest | available | installing | error
_asset = {}
_lock = threading.Lock()


def number(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "orbitary-update", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def check():
    """Ask GitHub. Sends nothing about this PC or its user."""
    if STATE["status"] == "installing":
        return
    STATE.update(status="checking", error="")
    try:
        d = json.loads(_get(LATEST))
        version = d["tag_name"].lstrip("v")
        a = next((a for a in d["assets"] if re.fullmatch(r"Orbitary-[\d.]+-update\.zip", a["name"])
                  and str(a.get("digest") or "").startswith("sha256:")), None)
        if a and number(version) > number(config.VERSION):
            _asset.update(url=a["browser_download_url"], sha=a["digest"][7:], size=a["size"], version=version)
            STATE.update(status="available", version=version)
        else:
            STATE.update(status="newest", version=config.VERSION)
    except Exception as e:
        from . import download
        config.log("update: couldn't check:", type(e).__name__, e)
        STATE.update(status="error", error=f"Couldn't check for updates: {download.why(e)}.")


def worker():
    time.sleep(60)
    while True:
        check()
        time.sleep(24 * 3600)


def unpack(zip_path, dest, version):
    """The new code into dest, after checking it's complete and touches nothing it shouldn't. Returns its file list."""
    shutil.rmtree(dest, ignore_errors=True)
    names = []
    with zipfile.ZipFile(zip_path) as z:
        for i in z.infolist():
            if i.is_dir():
                continue
            parts = i.filename.replace("\\", "/").split("/")
            if ":" in i.filename or "" in parts or ".." in parts or parts[0].lower() in KEEP:
                raise RuntimeError(f"The update has a file it shouldn't: {i.filename}")
            out = os.path.join(dest, *parts)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with z.open(i) as src, open(out, "wb") as f:
                shutil.copyfileobj(src, f)
            names.append("/".join(parts))
    for need in ("Orbitary.pyw", "app/config.py", "app/apply_update.py", "requirements.txt"):
        if need not in names:
            raise RuntimeError(f"The update isn't complete: {need} is missing.")
    for n in names:
        if n.endswith((".py", ".pyw")):
            with open(os.path.join(dest, n), encoding="utf-8-sig") as f:
                ast.parse(f.read(), n)
    with open(os.path.join(dest, "app", "config.py"), encoding="utf-8") as f:
        found = re.search(r'^VERSION = "([\d.]+)"', f.read(), re.M)
    if not found or found.group(1) != version:
        raise RuntimeError("The update says it's a different version.")
    return names


def install():
    """The Update button. Downloads, checks, then closes Orbitary; apply_update.py does the rest and opens it again."""
    with _lock:
        if STATE["status"] != "available":
            raise ValueError("There's no update to install.")
        STATE.update(status="installing", error="")
    threading.Thread(target=_install, daemon=True).start()


def _install():
    from . import server, setup
    try:
        if setup.STATE["status"] in ("downloading", "checking", "unpacking"):
            raise RuntimeError("The AI is still downloading. Update when it's done, or pause it first.")
        os.makedirs(FOLDER, exist_ok=True)
        data = _get(_asset["url"], 120)
        if len(data) != _asset["size"] or hashlib.sha256(data).hexdigest() != _asset["sha"]:
            raise RuntimeError("The update didn't download correctly. Try again.")
        z = os.path.join(FOLDER, "update.zip")
        with open(z, "wb") as f:
            f.write(data)
        unpack(z, os.path.join(FOLDER, "new"), _asset["version"])
        script = os.path.join(FOLDER, "apply_update.py")
        shutil.copyfile(os.path.join(FOLDER, "new", "app", "apply_update.py"), script)
        config.log("update: installing", _asset["version"])
        with jobs.outside():                               # it has to keep running after Orbitary closes
            subprocess.Popen([sys.executable, "-I", script, config.ROOT, str(os.getpid()), str(config.PORT)], cwd=FOLDER,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        server.request_quit()
    except Exception as e:
        config.log("update: failed:", type(e).__name__, e)
        STATE.update(status="error", error=str(e) if isinstance(e, RuntimeError) else f"The update didn't work: {e}. Nothing was changed.")
