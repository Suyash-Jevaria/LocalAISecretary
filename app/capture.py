"""Fast, in-app screen reading for Autopilot.
- window_rect(): where the window in front is, in real pixels.
- fingerprint(rect): a tiny 64x36 copy of it, to notice in ~1 ms whether anything on it changed.
- grab_bmp(rect): the window's pixels as a BMP (for OCR). Nothing is written to disk.
- OCR: one Windows OCR helper (PowerShell) stays running, so reading text takes a fraction of a second instead of
  starting PowerShell every time.
DPI: the calls switch only this thread to per-monitor DPI awareness, so the app's own windows aren't affected."""
import base64
import ctypes
import ctypes.wintypes as wt
import hashlib
import os
import struct
import subprocess
import threading

from . import config

user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
user32.GetDC.restype = wt.HDC
user32.GetDC.argtypes = [wt.HWND]
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.GetForegroundWindow.restype = wt.HWND
user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.StretchBlt.argtypes = [wt.HDC] + [ctypes.c_int] * 4 + [wt.HDC] + [ctypes.c_int] * 4 + [wt.DWORD]
gdi32.BitBlt.argtypes = [wt.HDC] + [ctypes.c_int] * 4 + [wt.HDC] + [ctypes.c_int] * 2 + [wt.DWORD]
gdi32.SetStretchBltMode.argtypes = [wt.HDC, ctypes.c_int]
gdi32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT]
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]
SRCCOPY, CAPTUREBLT, HALFTONE = 0x00CC0020, 0x40000000, 4
PER_MONITOR_V2 = ctypes.c_void_p(-4)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class BIH(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def _dpi():
    try:
        user32.SetThreadDpiAwarenessContext(PER_MONITOR_V2)
    except Exception:
        pass


def window_rect(hwnd=None):
    """(x, y, w, h) of the front window as drawn (no invisible border), clipped to its monitor; None if minimized."""
    _dpi()
    hwnd = hwnd or user32.GetForegroundWindow()
    if not hwnd or user32.IsIconic(hwnd):
        return None
    r = wt.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
    user32.MonitorFromRect.restype = wt.HANDLE
    mon = user32.MonitorFromRect(ctypes.byref(r), 2)
    mi = MONITORINFO(ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    m = mi.rcMonitor
    x1, y1, x2, y2 = max(r.left, m.left), max(r.top, m.top), min(r.right, m.right), min(r.bottom, m.bottom)
    if x2 - x1 < 50 or y2 - y1 < 50:
        return None
    return x1, y1, x2 - x1, y2 - y1


def _grab(x, y, w, h, W, H):
    _dpi()
    sdc = user32.GetDC(None)
    mdc = gdi32.CreateCompatibleDC(sdc)
    bmp = gdi32.CreateCompatibleBitmap(sdc, W, H)
    old = gdi32.SelectObject(mdc, bmp)
    if (W, H) == (w, h):
        gdi32.BitBlt(mdc, 0, 0, W, H, sdc, x, y, SRCCOPY | CAPTUREBLT)
    else:
        gdi32.SetStretchBltMode(mdc, HALFTONE)
        gdi32.StretchBlt(mdc, 0, 0, W, H, sdc, x, y, w, h, SRCCOPY | CAPTUREBLT)
    bih = BIH(ctypes.sizeof(BIH), W, -H, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(W * H * 4)
    gdi32.GetDIBits(mdc, bmp, 0, H, buf, ctypes.byref(bih), 0)
    gdi32.SelectObject(mdc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(None, sdc)
    return buf.raw


def fingerprint(rect):
    """A hash of a 64x36 copy of the window. Changes when what's shown changes (a new message, a new tab...)."""
    x, y, w, h = rect
    return hashlib.sha1(_grab(x, y, w, h, 64, 36) + struct.pack("4i", *rect)).hexdigest()


def grab_bmp(rect):
    """The window's real pixels as a 32-bit BMP file (in memory)."""
    x, y, w, h = rect
    px = _grab(x, y, w, h, w, h)
    info = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, len(px), 2835, 2835, 0, 0)
    head = struct.pack("<2sIHHI", b"BM", 14 + len(info) + len(px), 0, 0, 14 + len(info))
    return head + info + px


# ---------------------------------------------------------------- OCR helper that stays running
_ocr = {"proc": None}
_ocr_lock = threading.Lock()
END = "<<END-OF-TEXT>>"


def _start_ocr():
    p = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                          os.path.join(config.ROOT, "app", "ocr_server.ps1")],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         creationflags=NO_WINDOW)
    _ocr["proc"] = p
    return p


def ocr(image_bytes):
    """Text in a BMP/PNG image (Windows OCR). The helper is started once and reused."""
    with _ocr_lock:
        for attempt in range(2):
            p = _ocr["proc"]
            if not p or p.poll() is not None:
                p = _start_ocr()
            try:
                p.stdin.write(base64.b64encode(image_bytes) + b"\n")
                p.stdin.flush()
                lines = []
                while True:
                    ln = p.stdout.readline()
                    if not ln:
                        raise OSError("OCR helper stopped")
                    ln = ln.decode("utf-8", "replace").rstrip("\r\n")
                    if ln == END:
                        return "\n".join(lines)
                    lines.append(ln)
            except OSError:
                try:
                    p.kill()
                except Exception:
                    pass
                _ocr["proc"] = None
        return ""


def stop():
    p = _ocr["proc"]
    if p and p.poll() is None:
        p.kill()
