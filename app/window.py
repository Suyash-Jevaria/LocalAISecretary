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


EDGE = [os.path.join(os.environ.get(v, ""), r"Microsoft\Edge\Application\msedge.exe") for v in ("ProgramFiles(x86)", "ProgramFiles")]


def chrome():
    """Chrome, or Edge, which comes with Windows and takes the same options."""
    return next((c for c in CHROME + EDGE if os.path.exists(c)), None)


# One window per kind: opening one that's already open brings it to the front instead of making another.
TITLES = {"/": "Orbitary", "/autopilot": "Autopilot", "/images": "Image maker", "/habits": "Habits",
          "/research": "Orbitary: Research", "/about": "Orbitary: About me", "/instructions": "Orbitary: Instructions", "/solve": "Screen Solve"}
SIZES = {"/": (1320, 880), "/autopilot": (760, 860), "/images": (900, 900), "/habits": (720, 860),
         "/research": (980, 860), "/about": (720, 720), "/instructions": (980, 860)}


def find(title):
    """Handle of a visible Chrome window with exactly this title (Orbitary's windows are titled by their page)."""
    import ctypes
    import ctypes.wintypes as wt
    from . import watcher
    user32 = ctypes.windll.user32
    found = []
    proc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and watcher._title(hwnd) == title and watcher._app(hwnd).lower() in ("chrome.exe", "msedge.exe"):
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
    """Show a page. With the app window (below) everything opens inside it; without it, a Chrome window as before."""
    import time
    t = time.time()
    while MAIN["win"] is None and MAIN["starting"] and time.time() - t < 45:       # it's still opening: wait for it
        time.sleep(0.2)
    if MAIN["win"] is not None:
        return show_in_app(url)
    return _open_chrome(url, size)


def _open_chrome(url, size=None):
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
        raise RuntimeError("Saving a PDF needs Chrome or Edge")
    with tempfile.TemporaryDirectory(prefix="orbitary-pdf-") as prof:
        subprocess.run([exe, "--headless=new", "--disable-gpu", f"--user-data-dir={prof}", "--no-first-run",
                        "--no-pdf-header-footer", "--virtual-time-budget=4000", f"--print-to-pdf={out_path}", url],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout,
                       creationflags=NO_WINDOW)
    if not os.path.exists(out_path):
        raise RuntimeError("Chrome made no PDF")


# ================================================================ the app window (one window, one taskbar icon)
# A real window in Orbitary's own process (Windows' built-in Edge engine, through pywebview), instead of a separate
# Chrome window. Hotkey results (Explain, Define, Research, Screen Solve) open inside it. Closing it with X turns
# the whole Orbitary off (Qwen4, Autopilot, hotkeys, Telegram, everything it started), the same as Turn off.
MAIN = {"win": None, "hwnd": None, "quitting": False, "starting": False}
APP_ID = "Orbitary.App"          # the taskbar groups the window (and a pin of it) under this id


def webview_ok():
    try:
        import webview  # noqa: F401
        return True
    except Exception:
        return False


def route(url):
    """(page, src) inside the app for any Orbitary URL. src: a URL to load in that page's frame (None = as it is)."""
    from urllib.parse import urlsplit
    u = urlsplit(url)
    path, full = u.path.rstrip("/") or "/", u.path + (("?" + u.query) if u.query else "")
    if path == "/":
        return (u.fragment or "today"), None
    if path == "/solve":
        return "solve", None
    if path.startswith("/research"):
        return "research", full
    inside = {"/autopilot": "settings", "/settings": "settings", "/habits": "habits", "/images": "images",
              "/inbox": "inbox", "/people": "people", "/email": "email", "/track": "track", "/today": "today", "/chat": "chat"}
    if path in inside:
        return inside[path], None
    return "quick", full                 # Explain / Define answers, About me...: a panel over the current page


def show_in_app(url):
    import json
    import time
    from . import inbox
    page, src = route(url)
    t = time.time()
    inbox.OPEN_REQ.update(t=t, page=page, src=src)
    show()
    # Tell the page at once. run_js doesn't wait for pywebview's page bridge (evaluate_js did, and hung forever); it
    # runs on its own thread so nothing here can block. If it fails, the page's own 1-second check picks up OPEN_REQ.
    import threading
    js = f"window.appOpen && appOpen({json.dumps(page)}, {json.dumps(src)}, {t})"

    def run():
        try:
            MAIN["win"].run_js(js)
        except Exception as e:
            config.log("window: open in app failed:", type(e).__name__)
    threading.Thread(target=run, daemon=True).start()


def show():
    w = MAIN["win"]
    if w is None:
        return
    import threading

    def unhide():
        try:
            w.show()
        except Exception:
            pass
    t = threading.Thread(target=unhide, daemon=True)
    t.start()
    t.join(3)                       # never let a stuck window call hold up the caller
    h = MAIN["hwnd"] or _own_hwnd()
    if h:
        focus(h)


def _own_hwnd():
    """The app window's handle (a visible top-level window of this process titled Orbitary)."""
    import ctypes
    import ctypes.wintypes as wt
    user32, me, found = ctypes.windll.user32, os.getpid(), []
    proc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(h, _):
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value == me:
            n = user32.GetWindowTextLengthW(h)
            b = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(h, b, n + 1)
            if b.value == "Orbitary":
                found.append(h)
                return False
        return True
    user32.EnumWindows(proc(cb), 0)
    if found:
        MAIN["hwnd"] = found[0]
    return MAIN["hwnd"]


def minimized():
    """True while the app window is minimized (the Brain panel stops drawing then)."""
    import ctypes
    return bool(MAIN["hwnd"]) and bool(ctypes.windll.user32.IsIconic(MAIN["hwnd"]))


def covered():
    """True while other windows hide the whole app window (the black hole draws slowly then). Looks at 40 spots on it."""
    import ctypes
    import ctypes.wintypes as wt
    hwnd = MAIN["hwnd"]
    if not hwnd:
        return False
    user32 = ctypes.WinDLL("user32")               # its own copy, so these types don't change anyone else's calls
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wt.POINT], wt.HWND
    user32.GetAncestor.argtypes, user32.GetAncestor.restype = [wt.HWND, wt.UINT], wt.HWND
    user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    r = wt.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return False
    w, h = r.right - r.left, r.bottom - r.top
    for i in range(8):
        for j in range(5):
            top = user32.WindowFromPoint(wt.POINT(r.left + int(w * (i + .5) / 8), r.top + int(h * (j + .5) / 5)))
            if top and user32.GetAncestor(top, 2) == hwnd:
                return False
    return True


def _taskbar_identity(hwnd):
    """Give the window Orbitary icon and a taskbar id, and say how to start it again, so "Pin to taskbar" on it
    makes one pinned icon that opens Orbitary (instead of a generic Python one)."""
    import ctypes
    import ctypes.wintypes as wt
    import sys
    import uuid
    ico = os.path.join(config.ROOT, "orbitary.ico")
    user32 = ctypes.windll.user32
    user32.LoadImageW.restype = wt.HANDLE
    user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
    user32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    if os.path.isfile(ico):
        scale = (user32.GetDpiForWindow(hwnd) or 96) / 96            # the size this screen uses, so it stays sharp
        for kind, size in ((1, 32), (0, 16)):                       # ICON_BIG, ICON_SMALL
            px = round(size * scale)
            h = user32.LoadImageW(None, ico, 1, px, px, 0x10)       # LR_LOADFROMFILE
            if h:
                user32.SendMessageW(hwnd, 0x80, kind, h)            # WM_SETICON

    class GUID(ctypes.Structure):
        _fields_ = [("b", ctypes.c_ubyte * 16)]

    class PKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", wt.DWORD)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                    ("p", ctypes.c_void_p), ("p2", ctypes.c_void_p)]

    def guid(s):
        g = GUID()
        ctypes.memmove(g.b, uuid.UUID(s).bytes_le, 16)
        return g
    ctypes.windll.ole32.CoInitialize(None)
    store = ctypes.c_void_p()
    shell32 = ctypes.windll.shell32
    shell32.SHGetPropertyStoreForWindow.argtypes = [wt.HWND, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
    iid = guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")              # IPropertyStore
    if shell32.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(iid), ctypes.byref(store)) or not store.value:
        config.log("window: no taskbar property store")
        return
    vtbl = ctypes.cast(ctypes.cast(store, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    set_value = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(PKEY), ctypes.POINTER(PROPVARIANT))(vtbl[6])
    commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl[7])
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
    fmt = guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3")               # PKEY_AppUserModel_*
    exe = sys.executable if sys.executable.lower().endswith("pythonw.exe") else \
        os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    keep = []
    for pid, text in ((5, APP_ID),                                                    # ID
                      (4, "Orbitary"),                                               # RelaunchDisplayNameResource
                      (3, ico + ",0"),                                                # RelaunchIconResource
                      (2, f'"{exe}" "{os.path.join(config.ROOT, "Orbitary.pyw")}"')):   # RelaunchCommand
        buf = ctypes.create_unicode_buffer(text)
        keep.append(buf)
        pv = PROPVARIANT(vt=31, p=ctypes.cast(buf, ctypes.c_void_p))                 # VT_LPWSTR
        hr = set_value(store, ctypes.byref(PKEY(fmt, pid)), ctypes.byref(pv))
        if hr:
            config.log(f"window: taskbar property {pid} failed {hr & 0xFFFFFFFF:#x}")
    commit(store)
    release(store)


def _open_size():
    """Big enough that nothing needs scrolling, and never bigger than the screen (without the taskbar)."""
    import ctypes
    import ctypes.wintypes as wt
    r = wt.RECT()
    try:
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)       # SPI_GETWORKAREA
        scale = ctypes.windll.user32.GetDpiForSystem() / 96
        w, h = int((r.right - r.left) / scale), int((r.bottom - r.top) / scale)
    except (AttributeError, OSError):
        w = h = 0
    if w < 640 or h < 480:
        return 1320, 880
    return min(1520, w - 40), min(1040, h - 40)


def run_main(url, hidden=False, minimized=False):
    """Runs the app window on this (the main) thread until Quit. Returns when the window is gone."""
    import threading
    import webview
    # Qwen4 fills both graphics cards: draw the window on the CPU (GPU drawing flashed black in Chrome before).
    os.environ.setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--disable-gpu --disable-gpu-compositing")
    width, height = _open_size()
    w = webview.create_window("Orbitary", url, width=width, height=height, min_size=(min(900, width), min(600, height)), hidden=hidden, minimized=minimized, maximized=not (hidden or minimized),
                              background_color="#0e1116", text_select=True)
    MAIN["win"] = w

    def closing():
        if not MAIN["quitting"]:                                     # X turns the whole Orbitary off, Qwen4 too
            MAIN["quitting"] = True
            MAIN["x_closed"] = True                                  # it's closing itself: close_main must not close it again
            config.log("window: closed with X, turning off")
            from app import server
            server.request_quit()
        return True

    def shown():
        h = _own_hwnd()
        if h:
            try:
                _taskbar_identity(h)
            except Exception as e:
                config.log("window: taskbar identity failed:", type(e).__name__, e)
    w.events.closing += closing
    w.events.shown += shown
    webview.start(gui="edgechromium", private_mode=False, storage_path=os.path.join(config.DATA, "webview"))
    MAIN.update(win=None, starting=False)


def close_main():
    """Quit: close the window for real (run_main returns)."""
    MAIN["quitting"] = True
    w = MAIN["win"]
    # Closed with X: the window is already closing. A second close at the same time makes pywebview
    # remove it twice and show an "Unhandled exception ... 'master'" box, which stops the shutdown.
    if w is not None and not MAIN.get("x_closed"):
        try:
            w.destroy()
        except Exception:
            pass
