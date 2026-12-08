"""Screen Solve picker. Run as its own process (so it can be DPI-aware without touching the app's windows):
    python snip.py [--scale 2]
Dims the screen; drag a box (or Enter = the whole monitor under the mouse, Esc = cancel). Prints one JSON line:
{"png": "<base64>", "w": .., "h": ..} or {"cancel": true}. Nothing is written to disk."""
import base64
import ctypes
import ctypes.wintypes as wt
import json
import struct
import sys
import time
import zlib

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)          # per-monitor: Tk and GDI both use real pixels
except Exception:
    ctypes.windll.user32.SetProcessDPIAware()

import tkinter as tk  # noqa: E402

user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
for f, r in (("GetDC", wt.HDC), ("CreateCompatibleDC", wt.HDC), ("CreateCompatibleBitmap", wt.HBITMAP),
             ("SelectObject", wt.HGDIOBJ)):
    (user32 if f == "GetDC" else gdi32).__getattr__(f).restype = r
user32.GetDC.argtypes = [wt.HWND]
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.StretchBlt.argtypes = [wt.HDC] + [ctypes.c_int] * 4 + [wt.HDC] + [ctypes.c_int] * 4 + [wt.DWORD]
gdi32.SetStretchBltMode.argtypes = [wt.HDC, ctypes.c_int]
gdi32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT]
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]
SRCCOPY, CAPTUREBLT, HALFTONE = 0x00CC0020, 0x40000000, 4


class BIH(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def capture(x, y, w, h, scale=1.0):
    """Screen pixels -> PNG bytes (RGB). scale > 1 enlarges small text so Windows OCR reads it better."""
    W, H = max(1, int(w * scale)), max(1, int(h * scale))
    sdc = user32.GetDC(None)
    mdc = gdi32.CreateCompatibleDC(sdc)
    bmp = gdi32.CreateCompatibleBitmap(sdc, W, H)
    old = gdi32.SelectObject(mdc, bmp)
    gdi32.SetStretchBltMode(mdc, HALFTONE)
    gdi32.StretchBlt(mdc, 0, 0, W, H, sdc, x, y, w, h, SRCCOPY | CAPTUREBLT)
    bih = BIH(ctypes.sizeof(BIH), W, -H, 1, 32, 0, 0, 0, 0, 0, 0)     # negative height: rows top to bottom
    buf = ctypes.create_string_buffer(W * H * 4)
    gdi32.GetDIBits(mdc, bmp, 0, H, buf, ctypes.byref(bih), 0)
    gdi32.SelectObject(mdc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(None, sdc)
    bgra = buf.raw
    rgb = bytearray(W * H * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    stride = W * 3
    raw = b"".join(b"\x00" + bytes(rgb[i * stride:(i + 1) * stride]) for i in range(H))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    return png, W, H


def monitor_under_mouse():
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    user32.MonitorFromPoint.restype = wt.HANDLE
    hmon = user32.MonitorFromPoint(pt, 2)
    mi = MONITORINFO(ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(hmon, ctypes.byref(mi))
    r = mi.rcMonitor
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def pick(label=""):
    """Returns (x, y, w, h) in screen pixels, or None if cancelled."""
    vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
    vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
    out = {}
    root = tk.Tk()
    root.overrideredirect(True)
    root.geometry(f"{vw}x{vh}+{vx}+{vy}")
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.35)
    c = tk.Canvas(root, bg="black", highlightthickness=0, cursor="crosshair")
    c.pack(fill="both", expand=True)
    mx, my, mw, _ = monitor_under_mouse()
    c.create_text(mx - vx + mw // 2, my - vy + 40, fill="white", font=("Segoe UI", 16, "bold"),
                  text="Drag a box around the question   ·   Enter = whole screen   ·   Esc = cancel")
    if label:
        c.create_text(mx - vx + mw // 2, my - vy + 76, fill="#4da3ff", font=("Segoe UI", 13, "bold"), text=label)
    box = {"id": None, "x": 0, "y": 0}

    def down(e):
        box.update(x=e.x, y=e.y)
        if box["id"]:
            c.delete(box["id"])
        box["id"] = c.create_rectangle(e.x, e.y, e.x, e.y, outline="#4da3ff", width=3, fill="#9a9a9a")

    def drag(e):
        if box["id"]:
            c.coords(box["id"], box["x"], box["y"], e.x, e.y)

    def up(e):
        x0, x1 = sorted((box["x"], e.x))
        y0, y1 = sorted((box["y"], e.y))
        if x1 - x0 < 8 or y1 - y0 < 8:                      # a click, not a box: keep waiting
            if box["id"]:
                c.delete(box["id"])
                box["id"] = None
            return
        out["r"] = (x0 + vx, y0 + vy, x1 - x0, y1 - y0)
        root.destroy()

    def whole(_e=None):
        out["r"] = monitor_under_mouse()
        root.destroy()

    c.bind("<ButtonPress-1>", down)
    c.bind("<B1-Motion>", drag)
    c.bind("<ButtonRelease-1>", up)
    root.bind("<Return>", whole)
    root.bind("<Escape>", lambda e: root.destroy())
    root.bind("<ButtonPress-3>", lambda e: root.destroy())
    root.after(50, lambda: (root.focus_force(), c.focus_set()))
    root.after(120000, root.destroy)                          # never leave the screen dimmed
    root.mainloop()
    return out.get("r")


def main():
    """Prints the screenshot twice: "png" as is (for the image model) and "ocr" enlarged when the box is small (Windows
    OCR reads small text better that way)."""
    scale = float(sys.argv[sys.argv.index("--scale") + 1]) if "--scale" in sys.argv else 2.0
    label = sys.argv[sys.argv.index("--label") + 1] if "--label" in sys.argv else ""
    r = pick(label)
    if not r:
        print(json.dumps({"cancel": True}))
        return
    time.sleep(0.2)                                           # let the dim layer disappear before capturing
    x, y, w, h = r
    png, W, H = capture(x, y, w, h, 1.0)
    scale = min(scale, max(1.0, 2400 / max(w, 1)))            # enlarge small boxes only
    ocr = capture(x, y, w, h, scale)[0] if scale > 1.0 else png
    print(json.dumps({"png": base64.b64encode(png).decode("ascii"), "ocr": base64.b64encode(ocr).decode("ascii"),
                      "w": W, "h": H}))


if __name__ == "__main__":
    main()
