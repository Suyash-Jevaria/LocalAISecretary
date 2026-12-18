"""Shortcut Wheel: a round menu at the mouse cursor (Secretary v3.3).

Hold the wheel hotkey (default Ctrl+Alt+Space), move the mouse toward a choice, let go = run it.
Let go without moving = the wheel stays open for a click. Click a choice to run it. Click the middle or outside,
right-click or Esc to close. Keys 1-9 pick a choice directly.

Resource rules: it runs inside the Secretary's own process with plain Win32 (ctypes). It makes one layered GDI
window and two low-level input hooks when the hotkey is pressed and destroys them when the wheel closes. While it's
closed nothing exists: no window, hook, timer or thread. No GPU, no new process, no new package.
The highlighted text is grabbed once (by the caller's grab()) on a helper thread while the wheel is already showing.
The wheel never takes focus (WS_EX_NOACTIVATE), so the app in front keeps its focus and its selection.
"""
import ctypes
import ctypes.wintypes as wt
import math
import threading
import time

u32 = ctypes.WinDLL("user32", use_last_error=True)      # own copies: argtypes here don't touch other modules
g32 = ctypes.WinDLL("gdi32")
k32 = ctypes.WinDLL("kernel32")
H = ctypes.c_void_p
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, H, wt.UINT, wt.WPARAM, wt.LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)


def _f(dll, name, res, *args):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = res, list(args)
    return fn


class KBD(ctypes.Structure):
    _fields_ = [("vk", wt.DWORD), ("scan", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ctypes.c_size_t)]


class MSLL(ctypes.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG), ("data", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD),
                ("extra", ctypes.c_size_t)]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", H), ("hIcon", H), ("hCursor", H), ("hbrBackground", H),
                ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR), ("hIconSm", H)]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [("hdc", H), ("fErase", wt.BOOL), ("rcPaint", wt.RECT), ("fRestore", wt.BOOL), ("fIncUpdate", wt.BOOL),
                ("rgbReserved", ctypes.c_byte * 32)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


GetModuleHandleW = _f(k32, "GetModuleHandleW", H, wt.LPCWSTR)
GetCurrentThreadId = _f(k32, "GetCurrentThreadId", wt.DWORD)
RegisterClassExW = _f(u32, "RegisterClassExW", wt.ATOM, ctypes.POINTER(WNDCLASSEXW))
CreateWindowExW = _f(u32, "CreateWindowExW", H, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int,
                     ctypes.c_int, ctypes.c_int, ctypes.c_int, H, H, H, H)
DestroyWindow = _f(u32, "DestroyWindow", wt.BOOL, H)
DefWindowProcW = _f(u32, "DefWindowProcW", LRESULT, H, wt.UINT, wt.WPARAM, wt.LPARAM)
SetLayeredWindowAttributes = _f(u32, "SetLayeredWindowAttributes", wt.BOOL, H, wt.DWORD, ctypes.c_ubyte, wt.DWORD)
ShowWindow = _f(u32, "ShowWindow", wt.BOOL, H, ctypes.c_int)
UpdateWindow = _f(u32, "UpdateWindow", wt.BOOL, H)
InvalidateRect = _f(u32, "InvalidateRect", wt.BOOL, H, H, wt.BOOL)
BeginPaint = _f(u32, "BeginPaint", H, H, ctypes.POINTER(PAINTSTRUCT))
EndPaint = _f(u32, "EndPaint", wt.BOOL, H, ctypes.POINTER(PAINTSTRUCT))
FillRect = _f(u32, "FillRect", ctypes.c_int, H, ctypes.POINTER(wt.RECT), H)
DrawTextW = _f(u32, "DrawTextW", ctypes.c_int, H, wt.LPCWSTR, ctypes.c_int, ctypes.POINTER(wt.RECT), wt.UINT)
LoadCursorW = _f(u32, "LoadCursorW", H, H, H)
GetCursorPos = _f(u32, "GetCursorPos", wt.BOOL, ctypes.POINTER(wt.POINT))
MonitorFromPoint = _f(u32, "MonitorFromPoint", H, wt.POINT, wt.DWORD)
GetMonitorInfoW = _f(u32, "GetMonitorInfoW", wt.BOOL, H, ctypes.POINTER(MONITORINFO))
GetForegroundWindow = _f(u32, "GetForegroundWindow", H)
SetForegroundWindow = _f(u32, "SetForegroundWindow", wt.BOOL, H)
IsWindow = _f(u32, "IsWindow", wt.BOOL, H)
GetAsyncKeyState = _f(u32, "GetAsyncKeyState", ctypes.c_short, ctypes.c_int)
keybd_event = _f(u32, "keybd_event", None, ctypes.c_ubyte, ctypes.c_ubyte, wt.DWORD, ctypes.c_size_t)
SetWindowsHookExW = _f(u32, "SetWindowsHookExW", H, ctypes.c_int, HOOKPROC, H, wt.DWORD)
UnhookWindowsHookEx = _f(u32, "UnhookWindowsHookEx", wt.BOOL, H)
CallNextHookEx = _f(u32, "CallNextHookEx", LRESULT, H, ctypes.c_int, wt.WPARAM, wt.LPARAM)
GetMessageW = _f(u32, "GetMessageW", wt.BOOL, ctypes.POINTER(wt.MSG), H, wt.UINT, wt.UINT)
TranslateMessage = _f(u32, "TranslateMessage", wt.BOOL, ctypes.POINTER(wt.MSG))
DispatchMessageW = _f(u32, "DispatchMessageW", LRESULT, ctypes.POINTER(wt.MSG))
PostThreadMessageW = _f(u32, "PostThreadMessageW", wt.BOOL, wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM)
PostQuitMessage = _f(u32, "PostQuitMessage", None, ctypes.c_int)
SetTimer = _f(u32, "SetTimer", ctypes.c_size_t, H, ctypes.c_size_t, wt.UINT, H)
KillTimer = _f(u32, "KillTimer", wt.BOOL, H, ctypes.c_size_t)
SystemParametersInfoW = _f(u32, "SystemParametersInfoW", wt.BOOL, wt.UINT, wt.UINT, ctypes.c_void_p, wt.UINT)
try:
    SetThreadDpiAwarenessContext = _f(u32, "SetThreadDpiAwarenessContext", H, H)
    GetDpiForMonitor = _f(ctypes.WinDLL("shcore"), "GetDpiForMonitor", ctypes.c_long, H, ctypes.c_int,
                          ctypes.POINTER(wt.UINT), ctypes.POINTER(wt.UINT))
except (AttributeError, OSError):                       # very old Windows: no per-monitor DPI, draw at 100%
    SetThreadDpiAwarenessContext = GetDpiForMonitor = None

CreateCompatibleDC = _f(g32, "CreateCompatibleDC", H, H)
CreateCompatibleBitmap = _f(g32, "CreateCompatibleBitmap", H, H, ctypes.c_int, ctypes.c_int)
SelectObject = _f(g32, "SelectObject", H, H, H)
DeleteObject = _f(g32, "DeleteObject", wt.BOOL, H)
DeleteDC = _f(g32, "DeleteDC", wt.BOOL, H)
BitBlt = _f(g32, "BitBlt", wt.BOOL, H, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, H, ctypes.c_int,
            ctypes.c_int, wt.DWORD)
CreateSolidBrush = _f(g32, "CreateSolidBrush", H, wt.DWORD)
CreatePen = _f(g32, "CreatePen", H, ctypes.c_int, ctypes.c_int, wt.DWORD)
Pie = _f(g32, "Pie", wt.BOOL, H, *[ctypes.c_int] * 8)
Ellipse = _f(g32, "Ellipse", wt.BOOL, H, *[ctypes.c_int] * 4)
Arc = _f(g32, "Arc", wt.BOOL, H, *[ctypes.c_int] * 8)
GetStockObject = _f(g32, "GetStockObject", H, ctypes.c_int)
SetBkMode = _f(g32, "SetBkMode", ctypes.c_int, H, ctypes.c_int)
SetTextColor = _f(g32, "SetTextColor", wt.DWORD, H, wt.DWORD)
CreateFontW = _f(g32, "CreateFontW", H, *[ctypes.c_int] * 5, *[wt.DWORD] * 8, wt.LPCWSTR)

TAG = 0x5EC2E7A1          # dwExtraInfo on keys the Secretary presses itself (hotkeys.py uses the same); never "the user"
TEST_INJECTED = False     # test harness only: treat simulated keys/mouse as the user's
MEASURE = False           # test harness only: wait for the screen to show the wheel and time it (DwmFlush)

WM_APP, WM_TIMER = 0x8000, 0x0113
M_RELEASE, M_CANCEL, M_PICK, M_CLICK, M_GRAB, M_CHECK = range(WM_APP + 1, WM_APP + 7)
DT = 0x0001 | 0x0004 | 0x0020 | 0x0100                    # DT_CENTER | DT_VCENTER | DT_SINGLELINE | DT_NOCLIP
GENERIC = {0x10: 0xA0, 0x11: 0xA2, 0x12: 0xA4}            # Shift/Ctrl/Alt -> their left-hand codes
MODS = (0xA2, 0xA3, 0xA4, 0xA5, 0xA0, 0xA1, 0x5B, 0x5C)    # L/R Ctrl, L/R Alt, L/R Shift, L/R Win
EXTENDED = {0xA3, 0xA5, 0x5B, 0x5C}

# Icons from the "Segoe MDL2 Assets" font that ships with Windows 10/11 (no image files, nothing to load).
ICONS = {"summarize": "", "explain": "", "define": "", "chat": "", "event": "",
         "draft": "", "remember": "", "solve": "", "research": "", "watch": "",
         "person": ""}


def _rgb(hexcolor):
    h = hexcolor.lstrip("#")
    return int(h[0:2], 16) | int(h[2:4], 16) << 8 | int(h[4:6], 16) << 16


KEY = _rgb("#010203")                 # the see-through color (layered window color key)
# v4 look: solid near-black, hairlines, thin warm text, one small soft dot per action, gold only on the one you point at
PANEL, CENTER, INK, MID, DIM, DARK = (_rgb(c) for c in ("#08090b", "#08090b", "#f3ede4", "#b9b2a8", "#5d5852", "#000000"))
HAIR, EDGE, GOLD, GOLDBG, GOLDLINE, HOTINK, RING = (_rgb(c) for c in ("#1f1e1e", "#3a3631", "#ffd9a8", "#13100b", "#6b5432", "#fff0dc", "#f3dcb8"))
SOFT = {"summarize": "#a9b5ee", "explain": "#8fd0c8", "define": "#c9b0ea", "research": "#9fc0f0", "chat": "#ffd9a8", "person": "#c0abea",
        "event": "#8fb9ec", "draft": "#eba68f", "remember": "#92cfa8", "watch": "#b9b2a8", "solve": "#e6d48a"}

_lock = threading.Lock()              # one wheel at a time
_CUR = [None]                         # the open session (the window procedure looks here)
_CLASS = {"atom": 0}


def _wndproc(h, m, w, lp):
    s = _CUR[0]
    if m == 0x000F and s:                                   # WM_PAINT
        s.paint(h)
        return 0
    if m == 0x0014:                                         # WM_ERASEBKGND: painted in one go, no flicker
        return 1
    if m == 0x0021:                                         # WM_MOUSEACTIVATE: never take focus
        return 3                                            # MA_NOACTIVATE
    return DefWindowProcW(h, m, w, lp)


_WNDPROC = WNDPROC(_wndproc)


def _register():
    if not _CLASS["atom"]:
        wc = WNDCLASSEXW(cbSize=ctypes.sizeof(WNDCLASSEXW), lpfnWndProc=_WNDPROC, hInstance=GetModuleHandleW(None),
                         hCursor=LoadCursorW(None, H(32512)), lpszClassName="SecretaryWheel")
        _CLASS["atom"] = RegisterClassExW(ctypes.byref(wc))
    return _CLASS["atom"]


def run(items, grab=None, trigger_vk=0x20, on_done=None, timeout=20.0, scale=1.25):
    """Show the wheel at the mouse and block this thread until it closes (call it on a thread of its own).
    items: [{"id", "label", "icon", "color": "#rrggbb", "needs_text": bool}], 2-12 of them, clockwise from the top.
    scale: size (1.0 = 256 px across at 100% Windows scaling; 0.75-2.0).
    grab(): returns the highlighted text. It's called once on a helper thread while the wheel is showing, after the
    hotkey's held modifier keys are lifted (so a Ctrl+C it sends reaches the app as a plain Ctrl+C).
    on_done(id, text, source_hwnd): called on a new thread when a choice is made, after the grab has finished and
    focus is back on source_hwnd. Returns {"id": the choice or None, "text", "ms": timings}, or None if a wheel
    was already open."""
    if len(items) < 2 or not _lock.acquire(blocking=False):
        return None
    s = None
    try:
        s = _Session(list(items)[:12], grab, trigger_vk, on_done, timeout)
        s.scale = min(max(float(scale or 1.25), 0.75), 2.0)
        return s.loop()
    finally:
        if s:
            s.cleanup()
        _CUR[0] = None
        _lock.release()


class _Session:
    def __init__(s, items, grab, trigger, on_done, timeout):
        s.items, s.n, s.grab, s.trigger, s.on_done, s.timeout = items, len(items), grab, trigger, on_done, timeout
        s.t0 = time.perf_counter()
        s.ms = {}
        s.tid = GetCurrentThreadId()
        s.sel, s.moved, s.sticky, s.open, s.result = -1, False, False, False, None
        s.text, s.grabbed = "", threading.Event()
        s.trigger_held = True                 # the hotkey's key is down; its auto-repeats are swallowed
        s.trigger_seen, s.tap_timer = False, 0
        s.lifted = set()                      # modifier keys we released for the app; we eat their real key-ups
        s.swallow = set()                     # key-ups / button-ups to eat because we ate the key-down
        s.hooks, s.gdi, s.brushes = [], [], {}
        s.hwnd, s.timer, s.old_dpi, s.click = None, 0, None, (0, 0)

    # ------------------------------------------------------------ lifecycle
    def loop(s):
        _CUR[0] = s
        if SetThreadDpiAwarenessContext:
            s.old_dpi = SetThreadDpiAwarenessContext(H(-4))     # per-monitor v2: real pixels on every screen
        s.kproc, s.mproc = HOOKPROC(s._kb), HOOKPROC(s._ms)
        mod = GetModuleHandleW(None)
        s.hooks = [SetWindowsHookExW(13, s.kproc, mod, 0), SetWindowsHookExW(14, s.mproc, mod, 0)]
        s.source = GetForegroundWindow()
        if s.grab:
            s._lift_modifiers()
            threading.Thread(target=s._grab, daemon=True).start()
        else:
            s.grabbed.set()
        s._show()
        # Was the key let go before our hook was in? Windows' key state can't tell (the hotkey ate the key-down),
        # so watch for the key's own events: held = auto-repeats start after the keyboard delay; none = a tap.
        delay = ctypes.c_int(1)
        SystemParametersInfoW(0x16, 0, ctypes.byref(delay), 0)       # SPI_GETKEYBOARDDELAY: 0-3 = 250-1000 ms
        s.tap_timer = SetTimer(None, 0, 250 * (delay.value + 1) + 150, None)
        s.timer = SetTimer(None, 0, int(s.timeout * 1000), None)
        msg = wt.MSG()
        while GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if not msg.hWnd and (msg.message > WM_APP or msg.message == WM_TIMER):
                s._on(msg.message, msg.wParam)
                continue
            TranslateMessage(ctypes.byref(msg))
            DispatchMessageW(ctypes.byref(msg))
        s.grabbed.wait(2.0)
        return {"id": s.result, "text": s.text, "ms": s.ms}

    def cleanup(s):
        for h in s.hooks:
            if h:
                UnhookWindowsHookEx(h)
        s.hooks = []
        if s.hwnd:
            DestroyWindow(s.hwnd)
            s.hwnd = None
        for t in (s.timer, s.tap_timer):
            if t:
                KillTimer(None, t)
        for o in s.gdi:
            DeleteObject(o)
        s.gdi, s.brushes = [], {}
        if s.old_dpi and SetThreadDpiAwarenessContext:
            SetThreadDpiAwarenessContext(s.old_dpi)

    def _post(s, m, w=0):
        PostThreadMessageW(s.tid, m, w, 0)

    def _on(s, m, w):
        if m == M_RELEASE:
            if not s.open:
                return
            if s.sel >= 0:
                s._finish(s.sel)
            elif s.moved:                       # went out and came back to the middle: changed their mind
                s._finish(-1)
            elif not s.sticky:                  # let go without moving: stay open for a click
                s.sticky = True
                s._redraw()
        elif m == M_CANCEL and s.open:
            s._finish(-1)
        elif m == M_PICK and s.open and w < s.n:
            s._finish(w)
        elif m == M_CLICK and s.open:
            s._finish(s._index(*s.click, s.cx, s.cy, click=True))
        elif m == M_GRAB and s.open:
            s._redraw()
        elif m == WM_TIMER and w == s.tap_timer:
            KillTimer(None, s.tap_timer)
            s.tap_timer = 0
            if s.open and not s.trigger_seen and not s.sticky:       # no repeat, no key-up: it was a tap
                s.trigger_held, s.sticky = False, True
                s._redraw()
        elif m == WM_TIMER:
            if s.open:
                s._finish(-1)                   # forgotten wheel: close it
            else:
                s.lifted.clear()
                s.swallow.clear()
                PostQuitMessage(0)
        elif m == M_CHECK:
            s._maybe_quit()

    def _finish(s, idx):
        s.open = False
        s.ms["closed"] = round((time.perf_counter() - s.t0) * 1000, 1)
        if s.hwnd:
            DestroyWindow(s.hwnd)
            s.hwnd = None
        if idx is not None and idx >= 0:
            s.result = s.items[idx]["id"]
            threading.Thread(target=s._deliver, daemon=True).start()
        # Keep the hooks a moment longer (max 1.5 s) to eat the real key-ups of the keys we already lifted.
        if s.timer:
            KillTimer(None, s.timer)
        s.timer = SetTimer(None, 0, 1500, None)
        s._maybe_quit()

    def _maybe_quit(s):
        if not s.open and not s.lifted and not s.swallow and not s.trigger_held:
            PostQuitMessage(0)

    def _deliver(s):
        s.grabbed.wait(2.0)
        try:
            if s.source and IsWindow(s.source) and GetForegroundWindow() != s.source:
                SetForegroundWindow(s.source)
        except Exception:
            pass
        if s.on_done:
            s.on_done(s.result, s.text or "", s.source)

    # ------------------------------------------------------------ selection grab
    def _lift_modifiers(s):
        """Release (for the apps) the modifier keys the user is still holding, so the grab's Ctrl+C isn't seen as
        Ctrl+Alt+C. A harmless unused key goes first so letting go of Alt/Win doesn't open a menu or Start."""
        down = [vk for vk in MODS if GetAsyncKeyState(vk) & 0x8000]
        if not down:
            return
        if any(vk in (0xA4, 0xA5, 0x5B, 0x5C) for vk in down):
            keybd_event(0xE8, 0, 0, TAG)
            keybd_event(0xE8, 0, 2, TAG)
        for vk in down:
            s.lifted.add(vk)
            keybd_event(vk, 0, 2 | (1 if vk in EXTENDED else 0), TAG)

    def _grab(s):
        try:
            s.text = (s.grab() or "").strip()
        except Exception:
            s.text = ""
        finally:
            s.ms["grabbed"] = round((time.perf_counter() - s.t0) * 1000, 1)
            s.grabbed.set()
            s._post(M_GRAB)

    # ------------------------------------------------------------ input hooks (only while a wheel is up)
    def _kb(s, code, wp, lp):
        try:
            if code == 0:
                k = KBD.from_address(lp)
                if k.extra != TAG and (TEST_INJECTED or not k.flags & 0x10):
                    vk, up = GENERIC.get(k.vk, k.vk), wp in (0x101, 0x105)
                    if ("k", vk) in s.swallow and up:
                        s.swallow.discard(("k", vk))
                        s._post(M_CHECK)
                        return 1
                    if vk == s.trigger:
                        s.trigger_seen = True
                        if up:
                            s.trigger_held = False
                            s._post(M_RELEASE)              # the key-up goes on to Windows: no stuck key
                        elif s.trigger_held or s.open:
                            return 1                        # auto-repeat / press while open: never typed in the app
                    elif vk in s.lifted:
                        if up:
                            s.lifted.discard(vk)
                            s._post(M_CHECK)
                            return 1                        # already released for the apps
                    elif s.open and not up and (vk == 0x1B or 0x31 <= vk <= 0x39):
                        s.swallow.add(("k", vk))
                        s._post(M_CANCEL) if vk == 0x1B else s._post(M_PICK, vk - 0x31)
                        return 1
        except Exception:
            pass
        return CallNextHookEx(None, code, wp, lp)

    def _ms(s, code, wp, lp):
        try:
            if code == 0:
                m = MSLL.from_address(lp)
                if TEST_INJECTED or not m.flags & 1:
                    if ("m", wp) in s.swallow:
                        s.swallow.discard(("m", wp))
                        s._post(M_CHECK)
                        return 1
                    if s.open:
                        if wp == 0x0200:                    # move: highlight only changes when the choice does
                            i = s._index(m.x, m.y, s.ox, s.oy)
                            if i != s.sel:
                                s.sel = i
                                s.moved = s.moved or i >= 0
                                s._redraw()
                        elif wp in (0x0201, 0x0204, 0x0207, 0x020B):     # a button down: eat it and its up
                            s.swallow.add(("m", wp + 1))
                            if wp == 0x0201:
                                s.click = (m.x, m.y)
                                s._post(M_CLICK)
                            else:
                                s._post(M_CANCEL)
                            return 1
        except Exception:
            pass
        return CallNextHookEx(None, code, wp, lp)

    def _index(s, x, y, cx, cy, click=False):
        dx, dy = x - cx, y - cy
        d = math.hypot(dx, dy)
        if d < s.r0 or (click and d > s.R + s.pad):
            return -1
        step = 2 * math.pi / s.n
        return int(((math.atan2(dx, -dy) % (2 * math.pi)) + step / 2) / step) % s.n

    # ------------------------------------------------------------ window + drawing (GDI, CPU, only on change)
    def _show(s):
        pt = wt.POINT()
        GetCursorPos(ctypes.byref(pt))
        s.ox, s.oy = pt.x, pt.y
        mon = MonitorFromPoint(pt, 2)
        k = 1.0
        if GetDpiForMonitor and s.old_dpi:
            dx, dy = wt.UINT(), wt.UINT()
            if GetDpiForMonitor(mon, 0, ctypes.byref(dx), ctypes.byref(dy)) == 0 and dx.value:
                k = dx.value / 96
        s.k = k = k * s.scale
        grow = max(1.0, math.sqrt(s.n / 8))                     # more slices: a bit bigger so labels still fit
        s.R, s.r0, s.pad = round(128 * k * grow), round(34 * k), round(8 * k)
        s.W = 2 * (s.R + s.pad)
        mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        half = s.W // 2
        s.cx, s.cy = s.ox, s.oy
        if GetMonitorInfoW(mon, ctypes.byref(mi)):              # screen edges: keep the whole wheel on this screen
            r = mi.rcWork
            s.cx = min(max(s.ox, r.left + half), r.right - half)
            s.cy = min(max(s.oy, r.top + half), r.bottom - half)
        face = "Segoe UI Variable Display"                         # thin, like the app (Windows 11 font; Windows falls back to Segoe UI)
        s.f_label = s._obj(CreateFontW(-round(13 * k), 0, 0, 0, 300, 0, 0, 0, 1, 0, 0, 5, 0, face))
        s.f_hot = s._obj(CreateFontW(-round(13 * k), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, face))
        s.f_small = s._obj(CreateFontW(-round(11 * k), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, face))
        s.pen = s._obj(CreatePen(0, max(1, round(k)), HAIR))         # hairlines between slices
        s.pen_edge = s._obj(CreatePen(0, max(1, round(k)), EDGE))    # the outer edge
        s.pen_gold = s._obj(CreatePen(0, max(2, round(1.6 * k)), GOLD))   # the edge of the slice you point at
        s.pen_disk = s._obj(CreatePen(0, max(1, round(k)), GOLDLINE))    # the tiny black hole in the middle
        s.pen_ring = s._obj(CreatePen(0, max(1, round(1.2 * k)), RING))
        s.ms["setup"] = round((time.perf_counter() - s.t0) * 1000, 1)
        _register()
        s.hwnd = CreateWindowExW(0x00080000 | 0x8 | 0x80 | 0x08000000,  # LAYERED|TOPMOST|TOOLWINDOW|NOACTIVATE
                                 "SecretaryWheel", "Secretary wheel", 0x80000000,         # WS_POPUP
                                 s.cx - half, s.cy - half, s.W, s.W, None, None, GetModuleHandleW(None), None)
        if not s.hwnd:
            raise OSError(f"wheel window failed ({ctypes.get_last_error()})")
        SetLayeredWindowAttributes(s.hwnd, KEY, 255, 1)              # LWA_COLORKEY: solid, only the gaps see-through
        s.open = True
        ShowWindow(s.hwnd, 4)                                       # SW_SHOWNOACTIVATE
        UpdateWindow(s.hwnd)
        s.ms["shown"] = round((time.perf_counter() - s.t0) * 1000, 1)
        if MEASURE:
            try:
                ctypes.WinDLL("dwmapi").DwmFlush()
            except OSError:
                pass
            s.ms["on_screen"] = round((time.perf_counter() - s.t0) * 1000, 1)
            s.ms["at"] = time.perf_counter()

    def _obj(s, h):
        s.gdi.append(h)
        return h

    def _brush(s, color):
        if color not in s.brushes:
            s.brushes[color] = s._obj(CreateSolidBrush(color))
        return s.brushes[color]

    def _redraw(s):
        if s.hwnd:
            InvalidateRect(s.hwnd, None, False)

    def paint(s, h):
        ps = PAINTSTRUCT()
        hdc = BeginPaint(h, ctypes.byref(ps))
        try:
            mem = CreateCompatibleDC(hdc)
            bmp = CreateCompatibleBitmap(hdc, s.W, s.W)
            old = SelectObject(mem, bmp)
            try:
                s._draw(mem)
                BitBlt(hdc, 0, 0, s.W, s.W, mem, 0, 0, 0x00CC0020)     # SRCCOPY
            finally:
                SelectObject(mem, old)
                DeleteObject(bmp)
                DeleteDC(mem)
        finally:
            EndPaint(h, ctypes.byref(ps))

    def _draw(s, dc):
        W, R, r0, c, k = s.W, s.R, s.r0, s.W // 2, s.k
        FillRect(dc, ctypes.byref(wt.RECT(0, 0, W, W)), s._brush(KEY))
        old_pen, old_brush = SelectObject(dc, s.pen_edge), SelectObject(dc, s._brush(PANEL))
        Ellipse(dc, c - R, c - R, c + R, c + R)                     # solid black disc with a fine edge
        SelectObject(dc, s.pen)
        step = 2 * math.pi / s.n
        pt = lambda a, r: (c + round(r * math.sin(a)), c - round(r * math.cos(a)))    # clockwise from the top
        for i, it in enumerate(s.items):
            a = i * step
            SelectObject(dc, s._brush(GOLDBG if i == s.sel else PANEL))
            Pie(dc, c - R + 1, c - R + 1, c + R - 1, c + R - 1, *pt(a + step / 2, 2 * R), *pt(a - step / 2, 2 * R))
        if 0 <= s.sel < s.n:                                        # gold edge on the slice you point at
            a, g = s.sel * step, R - round(2 * k)
            SelectObject(dc, s.pen_gold)
            Arc(dc, c - g, c - g, c + g, c + g, *pt(a + step / 2 - .03, 2 * R), *pt(a - step / 2 + .03, 2 * R))
        SelectObject(dc, s.pen)
        SelectObject(dc, s._brush(CENTER))
        Ellipse(dc, c - r0, c - r0, c + r0, c + r0)
        SelectObject(dc, s.pen_disk)                                # tiny black hole: a thin gold disk and a dark core
        SelectObject(dc, GetStockObject(5))                         # NULL_BRUSH
        rx, ry = round(20 * k), round(5 * k)
        Ellipse(dc, c - rx, c - ry - round(3 * k), c + rx, c + ry - round(3 * k))
        SelectObject(dc, s.pen_ring)
        SelectObject(dc, s._brush(DARK))
        h = round(7 * k)
        Ellipse(dc, c - h, c - h - round(3 * k), c + h, c + h - round(3 * k))
        SetBkMode(dc, 1)                                            # TRANSPARENT
        rm = (r0 + R) / 2 + 4 * k
        lw = min(round(104 * k), round(2 * rm * math.sin(step / 2) + 26 * k))
        no_text = s.grabbed.is_set() and not s.text
        SelectObject(dc, GetStockObject(8))                         # NULL_PEN: the dots have no outline
        for i, it in enumerate(s.items):
            x, y = pt(i * step, rm)
            hi, dim = i == s.sel, no_text and it.get("needs_text")
            soft = SOFT.get(it.get("icon") or "") or it.get("color") or "#b9b2a8"
            d = round(3.4 * k)
            SelectObject(dc, s._brush(DIM if dim else _rgb(soft)))
            Ellipse(dc, x - d, y - round(13 * k) - d, x + d, y - round(13 * k) + d)
            SelectObject(dc, s.f_hot if hi else s.f_label)
            SetTextColor(dc, HOTINK if hi else DIM if dim else MID)
            top = y - round(3 * k)
            DrawTextW(dc, str(it.get("label") or it.get("id")), -1,
                      ctypes.byref(wt.RECT(x - lw // 2, top, x + lw // 2, top + round(18 * k))), DT | 0x8000)
        SelectObject(dc, s.f_small)
        SetTextColor(dc, MID)
        if s.sticky:
            mid = "Click"
        elif not s.grabbed.is_set():
            mid = ""
        else:
            n = len(s.text.split())
            mid = "No text" if not n else f"{n} word" + ("s" if n != 1 else "")
        DrawTextW(dc, mid, -1, ctypes.byref(wt.RECT(c - r0, c + round(6 * k), c + r0, c + r0 - round(4 * k))), DT)
        SelectObject(dc, old_pen)
        SelectObject(dc, old_brush)
