"""Chrome windows for the app (its own profile, GPU drawing off) and PDF printing with headless Chrome."""
import os
import subprocess
import tempfile

from . import config

CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
          r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
          os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")]
PROFILE = os.path.join(config.DATA, "window")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def chrome():
    return next((c for c in CHROME if os.path.exists(c)), None)


# One window per kind: opening one that's already open brings it to the front instead of making another.
TITLES = {"/": "Secretary", "/autopilot": "Autopilot", "/images": "Image maker", "/habits": "Habits",
          "/research": "Secretary: Research", "/about": "Secretary: About me", "/solve": "Screen Solve"}
SIZES = {"/": (1320, 880), "/autopilot": (760, 860), "/images": (900, 900), "/habits": (720, 860),
         "/research": (980, 860), "/about": (720, 720)}


def find(title):
    """Handle of a visible Chrome window with exactly this title (the Secretary's windows are titled by their page)."""
    import ctypes
    import ctypes.wintypes as wt
    from . import watcher
    user32 = ctypes.windll.user32
    found = []
    proc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and watcher._title(hwnd) == title and watcher._app(hwnd).lower() == "chrome.exe":
            found.append(hwnd)
        return True
    user32.EnumWindows(proc(cb), 0)
    return found


def focus(hwnd):
    """Bring a window to the front (Windows only allows that after a key press, so press-and-release Alt first)."""
    import ctypes
    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                      # SW_RESTORE
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)


def open_app(url, size=None):
    """An app-style window, or the one already open for that page. Qwen4 fills the graphics cards, so Chrome's GPU
    drawing is off (it flashed black)."""
    from urllib.parse import urlsplit
    path = urlsplit(url).path.rstrip("/") or "/"
    title = TITLES.get(path)
    if title:
        wins = find(title)
        if wins:
            focus(wins[0])
            return
    size = size or SIZES.get(path, (1000, 800))
    exe = chrome()
    if not exe:
        os.startfile(url)
        return
    subprocess.Popen([exe, f"--app={url}", f"--window-size={size[0]},{size[1]}", f"--user-data-dir={PROFILE}",
                      "--disable-gpu", "--disable-gpu-compositing", "--no-first-run", "--no-default-browser-check",
                      "--disable-extensions", "--disable-background-networking", "--disable-sync"], close_fds=True)


def print_pdf(url, out_path, timeout=90):
    exe = chrome()
    if not exe:
        raise RuntimeError("Chrome not found")
    with tempfile.TemporaryDirectory(prefix="secretary-pdf-") as prof:
        subprocess.run([exe, "--headless=new", "--disable-gpu", f"--user-data-dir={prof}", "--no-first-run",
                        "--no-pdf-header-footer", "--virtual-time-budget=4000", f"--print-to-pdf={out_path}", url],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout,
                       creationflags=NO_WINDOW)
    if not os.path.exists(out_path):
        raise RuntimeError("Chrome made no PDF")
