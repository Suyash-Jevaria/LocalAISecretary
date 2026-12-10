"""Autopilot screen capture. Run as its own process (DPI-aware, so it gets real pixels):
    python -I scan.py            (every monitor)
    python -I scan.py --front    (only the window in front: the tab/app the user is using)
Prints one JSON line: {"screens": [{"png": "<base64>", "x":.., "y":.., "w":.., "h":..}, ...]}. Nothing is written to disk."""
import base64
import ctypes
import ctypes.wintypes as wt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from snip import capture  # noqa: E402  (also makes this process DPI-aware)

user32 = ctypes.windll.user32
user32.GetForegroundWindow.restype = wt.HWND
MONITORENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)


def monitors():
    rects = []

    def cb(hmon, hdc, rect, data):
        r = rect.contents
        rects.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
        return True
    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
    return rects


def front_rect():
    """The window in front, as drawn on screen (without the invisible resize border), clipped to its monitor."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd or user32.IsIconic(hwnd):
        return None
    r = wt.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:   # extended frame
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    best = None
    for mx, my, mw, mh in monitors():
        x1, y1 = max(r.left, mx), max(r.top, my)
        x2, y2 = min(r.right, mx + mw), min(r.bottom, my + mh)
        if x2 - x1 > 50 and y2 - y1 > 50 and (not best or (x2 - x1) * (y2 - y1) > best[2] * best[3]):
            best = (x1, y1, x2 - x1, y2 - y1)
    return best


def main():
    rects = monitors()
    if "--front" in sys.argv:
        r = front_rect()
        rects = [r] if r else []
    out = []
    for x, y, w, h in rects:
        png, W, H = capture(x, y, w, h)
        out.append({"png": base64.b64encode(png).decode("ascii"), "x": x, "y": y, "w": W, "h": H})
    print(json.dumps({"screens": out}))


if __name__ == "__main__":
    main()
