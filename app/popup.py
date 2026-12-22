"""Orbitary's own popups: dark cards in the bottom-right corner, always on top, that never take the keyboard away
from what the user is typing. Runs as its own small process (started by the app) and asks the app every 0.25 s for
popups to show, update or close. Buttons call the app directly (/api/inbox/act).
    pythonw -I popup.py"""
import ctypes
import ctypes.wintypes as wt
import json
import time
import tkinter as tk
import tkinter.font as tkfont
import urllib.request

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)          # sharp text on scaled screens
except Exception:
    pass

import os
API = "http://127.0.0.1:" + os.environ.get("ORBITARY_PORT", "8195")
user32 = ctypes.windll.user32
GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TOPMOST = -20, 0x08000000, 0x00000080, 0x00000008
SW_SHOWNOACTIVATE, HWND_TOPMOST = 4, -1
SWP_NOACTIVATE, SWP_NOSIZE, SWP_NOMOVE, SWP_SHOWWINDOW = 0x10, 0x1, 0x2, 0x40
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
user32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]

BG, CARD, INK, MID, DIM, LINE = "#0b0b0b", "#141414", "#f2f2f2", "#a8a8a8", "#6a6a6a", "#2c2c2c"
ACCENT = {"blue": "#4da3ff", "amber": "#ffb84d", "green": "#5fd38d", "grey": "#5a5a5a", "pink": "#ff6b8b", "purple": "#b48cff"}
FADE_AFTER = 30


def api(path, body=None, timeout=5):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def work_area():
    r = wt.RECT()
    user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)       # SPI_GETWORKAREA (main screen, minus taskbar)
    return r.left, r.top, r.right, r.bottom


class Card:
    def __init__(self, app, p):
        self.app, self.key = app, p["key"]
        self.top = tk.Toplevel(app.root)
        self.top.withdraw()
        self.top.overrideredirect(True)
        self.top.configure(bg=ACCENT["blue"])
        self.hover, self.born, self.fading, self.alpha = False, time.time(), False, 1.0
        self.frame = tk.Frame(self.top, bg=CARD)
        self.frame.pack(fill="both", expand=True, padx=1, pady=1)
        self.bar = tk.Frame(self.frame, bg=ACCENT["blue"], width=app.s(8))
        self.bar.pack(side="left", fill="y")
        self.body = tk.Frame(self.frame, bg=CARD, padx=app.s(22), pady=app.s(18))
        self.body.pack(side="left", fill="both", expand=True)
        for w in (self.top, self.frame, self.body):
            w.bind("<Enter>", lambda e: self._hover(True))
            w.bind("<Leave>", lambda e: self._hover(False))
        self.fill(p)
        self.top.update_idletasks()
        self.hwnd = int(self.top.wm_frame(), 16)
        st = user32.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, st | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST)
        user32.SetWindowDisplayAffinity(wt.HWND(self.hwnd), 0x11)   # invisible to screen capture, so Autopilot never reads its own popups
        self.shown = False

    def _hover(self, on):
        self.hover = on
        if on:
            self.born = time.time()
            if self.fading:
                self.fading, self.alpha = False, 1.0
                self.top.attributes("-alpha", 1.0)

    def fill(self, p):
        self.p, self.spin = p, None
        for w in self.body.winfo_children():
            w.destroy()
        a = self.app
        tk.Frame(self.body, bg=CARD, width=a.s(620), height=1).pack()          # fixed card width
        self.bar.configure(bg=ACCENT.get(p.get("color") or "blue", ACCENT["blue"]))
        self.top.configure(bg=ACCENT.get(p.get("color") or "blue", ACCENT["blue"]))      # thin outline, same color
        head = tk.Frame(self.body, bg=CARD)
        head.pack(fill="x")
        tk.Label(head, text=p.get("label") or "ORBITARY", bg=CARD, fg=ACCENT.get(p.get("color") or "blue"),
                 font=a.f_small).pack(side="left")
        x = tk.Label(head, text="✕", bg=CARD, fg=DIM, font=a.f_small, cursor="hand2")
        x.pack(side="right")
        x.bind("<Button-1>", lambda e: self.close())
        t = tk.Label(self.body, text=p.get("title") or "", bg=CARD, fg=INK, font=a.f_title, justify="left",
                     anchor="w", wraplength=a.s(600), cursor="hand2")
        t.pack(fill="x", pady=(a.s(4), 0))
        t.bind("<Button-1>", lambda e: self.press("open"))
        for ln in (p.get("lines") or [])[:3]:
            tk.Label(self.body, text=ln, bg=CARD, fg=MID, font=a.f_text, justify="left", anchor="w",
                     wraplength=a.s(600)).pack(fill="x", pady=(a.s(4), 0))
        if p.get("note"):
            tk.Label(self.body, text=p["note"], bg=CARD, fg=ACCENT["green"], font=a.f_text, anchor="w", justify="left",
                     wraplength=a.s(600)).pack(fill="x", pady=(a.s(8), 0))
        btns = p.get("buttons") or []
        if btns and (not p.get("note") or p.get("note_keep")):
            row = tk.Frame(self.body, bg=CARD)
            row.pack(fill="x", pady=(a.s(10), 0))
            for b in btns[:6]:
                main = b.get("main")
                lb = tk.Label(row, text=b["label"], bg=INK if main else CARD, fg="#000" if main else INK,
                              font=a.f_btn, padx=a.s(16), pady=a.s(8), cursor="hand2",
                              highlightthickness=1, highlightbackground=INK if main else "#4a4a4a")
                lb.pack(side="left", padx=(0, a.s(6)), pady=(0, a.s(4)))
                lb.bind("<Button-1>", lambda e, act=b["action"]: self.press(act))
                lb.bind("<Enter>", lambda e, w=lb, m=main: w.configure(bg="#ffffff" if m else "#262626"))
                lb.bind("<Leave>", lambda e, w=lb, m=main: w.configure(bg=INK if m else CARD))
        if p.get("busy"):
            self.spin = tk.Label(self.body, text="", bg=CARD, fg=DIM, font=a.f_small, anchor="w")
            self.spin.pack(fill="x", pady=(a.s(6), 0))
            self._spin(0)

    def _spin(self, i):
        if getattr(self, "spin", None) and self.spin.winfo_exists() and self.p.get("busy"):
            self.spin.configure(text="Qwen4 is reading it " + "·" * (i % 4))
            self.top.after(300, self._spin, i + 1)

    def press(self, action):
        """Runs the button in the background (the popup stays responsive) and shows what happened."""
        import threading
        if action == "open":
            threading.Thread(target=lambda: api("/api/inbox/act", {"action": "open", "where": "popup"}), daemon=True).start()
            self.close()
            return
        before = self.p
        self.fill({**before, "note": "Working…", "color": before.get("color"), "busy": False})
        self.app.place()

        def go():
            try:
                r = api("/api/inbox/act", {"action": action, "where": "popup"}, timeout=60)
            except Exception:
                r = {"ok": False, "text": "Orbitary isn't answering."}
            self.app.results.append((self, action, before, r))
        threading.Thread(target=go, daemon=True).start()

    def done(self, action, before, r):
        if self.key not in self.app.cards:
            return
        if action.startswith("why:") and r.get("ok"):          # "Why?": show the reasons, keep the buttons
            self.fill({**before, "note": r.get("text") or "", "note_keep": True, "busy": False})
            self.app.place()
            return
        note = ("✓ " if r.get("ok") else "✕ ") + (r.get("text") or "Done")
        self.fill({**before, "note": note, "color": "green" if r.get("ok") else "amber", "busy": False})
        self.app.place()
        if action.split(":")[0] in ("copy", "up", "down"):     # small things: show it, then keep the buttons
            self.top.after(1600, lambda: (self.key in self.app.cards) and (self.fill(before), self.app.place()))
        else:
            self.top.after(2500, self.close)

    def show_at(self, x, y):
        w, h = self.top.winfo_reqwidth(), self.top.winfo_reqheight()
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, x, y, w, h, SWP_NOACTIVATE | SWP_SHOWWINDOW)
        if not self.shown:
            user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
            self.shown = True
        return h

    def tick(self, keep):
        if self.hover or self.p.get("busy") or keep:
            return
        if time.time() - self.born > FADE_AFTER:
            self.fading = True
            self.alpha -= 0.08
            if self.alpha <= 0.05:
                self.close()
            else:
                self.top.attributes("-alpha", self.alpha)

    def close(self):
        if self.key in self.app.cards:
            del self.app.cards[self.key]
            try:
                self.top.destroy()
            except tk.TclError:
                pass
            self.app.place()


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.scale = self.root.winfo_fpixels("1i") / 96.0
        fam = "Segoe UI Variable Text" if "Segoe UI Variable Text" in tkfont.families() else "Segoe UI"
        self.f_title = tkfont.Font(family=fam, size=17, weight="bold")
        self.f_text = tkfont.Font(family=fam, size=13)
        self.f_btn = tkfont.Font(family=fam, size=13, weight="bold")
        self.f_small = tkfont.Font(family="Cascadia Mono" if "Cascadia Mono" in tkfont.families() else "Consolas", size=10)
        self.cards, self.after, self.keep, self.misses = {}, -1, False, 0
        self.results = []                       # finished button presses (from background threads)
        self.root.after(200, self.poll)

    def s(self, px):
        return int(px * self.scale)

    def place(self):
        l, t, r, b = work_area()
        y = t + self.s(24)                                      # top-center of the screen, newest on top
        for c in list(self.cards.values())[::-1][:4]:
            h = c.show_at(l + (r - l - c.top.winfo_reqwidth()) // 2, y)
            y += h + self.s(12)

    def poll(self):
        try:
            d = api(f"/api/popups?after={self.after}", timeout=3)
            self.misses = 0
            self.keep = bool(d.get("keep"))
            if self.after < 0:
                self.after = d.get("seq", 0)
            for p in d.get("popups", []):
                self.after = max(self.after, p["seq"])
                c = self.cards.get(p["key"])
                if p.get("close"):
                    if c:
                        c.close()
                    continue
                if c:
                    c.fill(p)
                    c.born = time.time()
                else:
                    self.cards[p["key"]] = Card(self, p)
                self.place()
        except Exception:
            self.misses += 1
            if self.misses > 120:                 # the app has been gone for ~30 s: quit too
                self.root.destroy()
                return
        while self.results:
            c, act, before, r = self.results.pop(0)
            c.done(act, before, r)
        for c in list(self.cards.values()):
            c.tick(self.keep)
        self.root.after(250, self.poll)


if __name__ == "__main__":
    App().root.mainloop()
