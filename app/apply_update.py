"""Puts a downloaded update in place, after Orbitary has closed. Runs from the update folder, on its own (no other Orbitary file).
Usage: apply_update.py <Orbitary's folder> <process to wait for> <port>
The old code goes to update\\old first. If anything goes wrong, or the new version doesn't start, the old code comes back."""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT, PID, PORT = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
UPDATE = os.path.join(ROOT, "update")
NEW, OLD = os.path.join(UPDATE, "new"), os.path.join(UPDATE, "old")
KEEP = ("ai", "data", "demo-data", "logs", "runtime", "update")
NO_WINDOW = 0x08000000


def log(*parts):
    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
    with open(os.path.join(ROOT, "logs", "update.log"), "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(p) for p in parts) + "\n")


def wait_closed(pid, seconds):
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    h = k.OpenProcess(0x00100000, False, pid)              # SYNCHRONIZE
    return not h or k.WaitForSingleObject(h, seconds * 1000) == 0


def listing(folder):
    out = []
    for d, _, files in os.walk(folder):
        for f in files:
            out.append(os.path.relpath(os.path.join(d, f), folder))
    return out


def copy(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    for n in range(20):                                    # an antivirus can hold a file for a moment
        try:
            shutil.copyfile(src, dst + ".new~")
            os.replace(dst + ".new~", dst)
            return
        except PermissionError:
            if n == 19:
                raise
            time.sleep(0.5)


def python(windowless):
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe" if windowless else "python.exe")
    return exe if os.path.exists(exe) else sys.executable


def packages():
    r = subprocess.run([python(False), "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location", "-q",
                        "-r", os.path.join(ROOT, "requirements.txt")], capture_output=True, text=True, creationflags=NO_WINDOW)
    if r.returncode:
        raise RuntimeError("pip: " + r.stderr[-400:])


def start():
    return subprocess.Popen([python(True), os.path.join(ROOT, "Orbitary.pyw")], cwd=ROOT, close_fds=True)


def answers(p, seconds):
    t = time.time()
    while time.time() - t < seconds and p.poll() is None:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/ping", timeout=2) as r:
                if json.loads(r.read()).get("app") == "orbitary":
                    return True
        except Exception:
            time.sleep(1)
    return False


def restore(added):
    for f in listing(OLD):
        copy(os.path.join(OLD, f), os.path.join(ROOT, f))
    for f in added:
        if os.path.exists(os.path.join(ROOT, f)):
            os.remove(os.path.join(ROOT, f))


def main():
    if not wait_closed(PID, 90):
        log("Orbitary didn't close, so nothing was changed")
        return 1
    files = listing(NEW)
    if not files or any(f.replace("\\", "/").split("/")[0].lower() in KEEP for f in files):
        log("the update isn't usable, so nothing was changed")
        start()
        return 1
    same = os.path.join(ROOT, "requirements.txt")
    new_packages = not os.path.exists(same) or open(same, "rb").read() != open(os.path.join(NEW, "requirements.txt"), "rb").read()
    shutil.rmtree(OLD, ignore_errors=True)
    os.makedirs(OLD)
    added = [f for f in files if not os.path.exists(os.path.join(ROOT, f))]
    try:
        for f in files:
            if f not in added:
                copy(os.path.join(ROOT, f), os.path.join(OLD, f))
        for f in files:
            copy(os.path.join(NEW, f), os.path.join(ROOT, f))
        if new_packages:
            packages()
        p = start()
        if not answers(p, 90):
            if p.poll() is None:
                p.kill()
                p.wait(20)
            raise RuntimeError("the new version didn't start")
    except Exception as e:                                 # noqa: BLE001 - whatever happened, the old version comes back
        log("going back to the old version:", type(e).__name__, e)
        restore(added)
        start()
        return 1
    shutil.rmtree(NEW, ignore_errors=True)
    log(f"updated: {len(files)} files, {len(added)} new")
    return 0


if __name__ == "__main__":
    sys.exit(main())
