"""Global hotkeys on highlighted text (any app):
  Ctrl+Alt+S  summarize      Ctrl+Alt+E  explain      Ctrl+Alt+D  define      Ctrl+Alt+R  research brief
  Ctrl+Alt+A  Screen Solve: drag a box on the screen (Enter = whole screen); Qwen4 answers what's in it.
  Ctrl+Alt+W  Autopilot: read the window in front right now (plans, deadlines, promises), even when it's off.
  Ctrl+Alt+C  calendar event from the highlighted text (Approve card)
  Ctrl+Alt+G  reply draft for the email that's open or highlighted (Approve card, never sent)
  Ctrl+Alt+Space (setting "wheel_hotkey")  Shortcut Wheel: every action in one round menu at the mouse (app/wheel.py).
The text is copied with a simulated Ctrl+C; whatever was on the clipboard before is put back afterwards."""
import ctypes
import ctypes.wintypes as wt
import importlib
import itertools
import json
import os
import re
import subprocess
import sys
import threading
import time

from . import config, llm, window

user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
WM_HOTKEY, CF_UNICODETEXT, GMEM_MOVEABLE = 0x0312, 13, 0x0002
VK_CONTROL, VK_MENU, VK_SHIFT, VK_C = 0x11, 0x12, 0x10, 0x43
KEYUP = 0x0002

user32.OpenClipboard.argtypes = [wt.HWND]
user32.GetClipboardData.restype = wt.HANDLE
user32.GetClipboardData.argtypes = [wt.UINT]
user32.SetClipboardData.restype = wt.HANDLE
user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
user32.GetClipboardSequenceNumber.restype = wt.DWORD
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
kernel32.GlobalAlloc.restype = wt.HGLOBAL
kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, wt.DWORD, ctypes.c_size_t]
user32.EnumClipboardFormats.restype = wt.UINT
user32.EnumClipboardFormats.argtypes = [wt.UINT]
user32.RegisterClipboardFormatW.restype = wt.UINT
user32.RegisterClipboardFormatW.argtypes = [wt.LPCWSTR]
kernel32.GlobalSize.restype = ctypes.c_size_t
kernel32.GlobalSize.argtypes = [wt.HGLOBAL]
kernel32.GlobalFree.argtypes = [wt.HGLOBAL]
TAG = 0x5EC2E7A1                     # marks keys the Secretary presses itself (the wheel's key hook ignores them)

KEYS = {ord("S"): "summarize", ord("E"): "explain", ord("D"): "define", ord("R"): "research", ord("A"): "solve", ord("W"): "watch",
        ord("P"): "person", ord("C"): "event", ord("G"): "draft"}
# Every action a hotkey or the Shortcut Wheel can run: id -> (label on the wheel, icon, color, needs highlighted text)
ACTIONS = {
    "summarize": ("Summarize", "summarize", "#8c9eff", True),
    "explain": ("Explain", "explain", "#5fd3c8", True),
    "define": ("Define", "define", "#e0a3ff", True),
    "chat": ("Ask", "chat", "#ff6b8b", False),
    "event": ("Event", "event", "#4da3ff", True),
    "draft": ("Reply", "draft", "#ff8f6b", True),
    "remember": ("Remember", "remember", "#5fd38d", True),
    "solve": ("Solve", "solve", "#f5d547", False),
    "research": ("Research", "research", "#7fb2ff", False),
    "watch": ("Read screen", "watch", "#9aa4b0", False),
    "person": ("Who is this", "person", "#b48cff", True),
}
DEFAULT_WHEEL = ["summarize", "explain", "define", "research", "chat", "person", "event", "draft", "remember", "watch",
                 "solve"]                                     # every hotkey's action + Ask and Remember (user's pick)
DEFAULT_WHEEL_KEY = "Ctrl+Alt+Space"
MAIL_TITLE = re.compile(r"gmail|outlook|\bmail\b|inbox|thunderbird", re.I)
TITLES = {"summarize": "Summary", "explain": "Explanation", "define": "Definition"}
PROMPTS = {
    "summarize": "Summarize this text for a student: the main point first, then 3-6 short '- ' bullets with the key details. "
                 "Plain text, no markdown headings.",
    "explain": "Explain this text simply and clearly for a university student: what it means, any jargon, and why it "
               "matters. Use a short example if it helps. Plain text, short paragraphs.",
    "define": "Define the term or phrase below: a clear one-sentence definition, then how it's used (an example sentence), "
              "and the field it comes from if relevant. If it's longer text, define its key terms. Plain text, brief.",
}
QUICK = {}
_ids = itertools.count(1)
STATE = {"status": "off", "detail": ""}


# ---------------------------------------------------------------- clipboard
def _get_clip():
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return None
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p) if p else None
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def _set_clip(text):
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return
    try:
        user32.EmptyClipboard()
        if text is None:
            return
        data = ctypes.create_unicode_buffer(text)
        size = ctypes.sizeof(data)
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, size)
        kernel32.GlobalUnlock(h)
        user32.SetClipboardData(CF_UNICODETEXT, h)
    finally:
        user32.CloseClipboard()


CLIP_LIMIT = 64 << 20                 # bytes kept in memory (for under a second) to put the old clipboard back


def _clip_formats(present):
    """The clipboard formats worth putting back: text, HTML/rich text, pictures, copied files. Others are skipped
    (app-private formats can be huge or not even memory)."""
    pic = next((f for f in present if f in (8, 17)), 8)              # the picture as the app put it (the other is made from it)
    want = [CF_UNICODETEXT, pic, 15]                                  # text, picture (DIB/DIBV5), files (HDROP)
    want += [user32.RegisterClipboardFormatW(n) for n in ("HTML Format", "Rich Text Format", "PNG", "Preferred DropEffect")]
    return [f for f in want if f in present]


def _snapshot_clip():
    """A copy of what's on the clipboard now, as [(format, bytes)], to put back later."""
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return None
    try:
        present, f = [], 0                           # in Windows' order: the app's own formats come first
        while True:
            f = user32.EnumClipboardFormats(f)
            if not f:
                break
            present.append(f)
        out, total = [], 0
        for fmt in _clip_formats(present):
            h = user32.GetClipboardData(fmt)
            size = kernel32.GlobalSize(h) if h else 0
            if not size or total + size > CLIP_LIMIT:
                continue
            p = kernel32.GlobalLock(h)
            if not p:
                continue
            try:
                out.append((fmt, ctypes.string_at(p, size)))
                total += size
            finally:
                kernel32.GlobalUnlock(h)
        return out
    finally:
        user32.CloseClipboard()


def _put_clip(items):
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return
    try:
        user32.EmptyClipboard()
        for fmt, data in items or []:
            h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not h:
                continue
            p = kernel32.GlobalLock(h)
            ctypes.memmove(p, data, len(data))
            kernel32.GlobalUnlock(h)
            if not user32.SetClipboardData(fmt, h):
                kernel32.GlobalFree(h)
    finally:
        user32.CloseClipboard()


def _restore_clip(old, copied, seq):
    """Put the old clipboard back, unless the user copied something new in the meantime."""
    if user32.GetClipboardSequenceNumber() != seq and _get_clip() != copied:
        return
    _put_clip(old)


def _key(vk, up=False):
    user32.keybd_event(vk, 0, KEYUP if up else 0, TAG)


def copy_selection(wait_keys=True):
    """Ctrl+C in the app in front, read the new clipboard text, then put the old clipboard back (text, rich text,
    pictures and copied files). wait_keys=False: the caller (the Shortcut Wheel) has already released the hotkey's
    keys for the apps, so don't wait for the user to let go of them."""
    deadline = time.time() + 1.5                       # wait until the hotkey's Ctrl/Alt are released
    while wait_keys and time.time() < deadline and any(user32.GetAsyncKeyState(k) & 0x8000 for k in (VK_CONTROL, VK_MENU, VK_SHIFT)):
        time.sleep(0.03)
    old = _snapshot_clip()
    seq = user32.GetClipboardSequenceNumber()
    _key(VK_CONTROL)
    _key(VK_C)
    _key(VK_C, True)
    _key(VK_CONTROL, True)
    text = None
    t = time.time()
    while time.time() - t < 0.8:
        time.sleep(0.05)
        if user32.GetClipboardSequenceNumber() != seq:
            time.sleep(0.05)
            text = _get_clip()
            break
    if text is not None:
        if old is None:                                 # couldn't read the old clipboard: keep the old behavior
            old = []
        threading.Timer(0.6, _restore_clip, args=(old, text, user32.GetClipboardSequenceNumber())).start()
    return (text or "").strip()


# ---------------------------------------------------------------- quick answers
def _new_job(title, text, messages, level="off", max_tokens=900, solve=False, empty_msg=None):
    qid = next(_ids)
    job = {"title": title, "text": text, "out": [], "done": False, "error": None, "meta": "", "started": time.time(),
           "messages": messages, "solve": solve}
    QUICK[qid] = job
    for k in sorted(QUICK)[:-30]:
        QUICK.pop(k, None)

    def run():
        try:
            if not messages:
                raise ValueError(empty_msg or "Highlight some text first, then press the hotkey.")
            r = llm.chat(messages, level=level, max_tokens=max_tokens, temperature=0.3, purpose="quick",
                         on_text=job["out"].append)
            job["messages"] = messages + [{"role": "assistant", "content": r.get("content") or "".join(job["out"])}]
            t = r.get("timings") or {}
            job["meta"] = f"{time.time() - job['started']:.1f}s" + (f" · {t.get('predicted_per_second', 0):.1f} tok/s"
                                                                    if t.get("predicted_per_second") else "")
        except Exception as e:
            job["error"] = str(e) if isinstance(e, ValueError) else f"Sorry, that failed: {e}"
        finally:
            job["done"] = True

    threading.Thread(target=run, daemon=True).start()
    return qid


def start_quick(kind, text):
    msgs = [{"role": "user", "content": f"{PROMPTS[kind]}\n\nTEXT:\n{text[:12000]}"}] if text else []
    return _new_job(TITLES[kind], text, msgs)


# ---------------------------------------------------------------- Screen Solve (Ctrl+Alt+A)
SOLVE_PROMPT = (
    "Solve what's on the user's screen below (a quiz, homework or practice question, a problem, or a question to "
    "answer). Put the answer FIRST, on its own line, starting 'Answer:'. Multiple choice: the letter and the option "
    "text. Several questions: number each answer. Then give the reason or the key steps briefly (at most about 8 "
    "short lines; show the working for math). If something is unclear or cut off, say what you assumed. If it isn't "
    "a question, say in one line what it is and give the most useful help. Plain text, no markdown headings.")
OCR_NOTE = "The text was read from a screenshot by OCR, so expect small reading errors (symbols, exponents, layout)."


def _python():
    """python.exe beside the running pythonw.exe (the picker needs a stdout)."""
    exe = sys.executable
    alt = os.path.join(os.path.dirname(exe), "python.exe")
    return alt if os.path.isfile(alt) else exe


def grab_screen(label):
    r = subprocess.run([_python(), "-I", os.path.join(config.ROOT, "app", "snip.py"), "--label", label],
                       capture_output=True, timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        return json.loads(r.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
    except (ValueError, IndexError):
        config.log("screen solve: picker failed:", r.stderr.decode("utf-8", "replace")[-300:])
        return {"cancel": True}


def read_text(png_b64):
    """Windows' built-in OCR (in memory)."""
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        os.path.join(config.ROOT, "app", "ocr.ps1")], input=png_b64.encode("ascii"),
                       capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        config.log("screen solve: OCR failed:", r.stderr.decode("utf-8", "replace")[-300:])
    return r.stdout.decode("utf-8", "replace").strip()


MODES = {"ocr": "Text only (OCR)", "image": "Image model"}


def image_ready():
    return bool(llm.STATE.get("vision")) and llm.STATE.get("status") == "ready"


# The one Screen Solve window: every Ctrl+Alt+A adds to the same conversation while it's open.
THREAD = {"last": None, "feed": [], "seen": 0.0}


def window_open():
    return time.time() - THREAD["seen"] < 5          # the window's live feed checks in every second


def _keep_last_image(msgs):
    """Only the newest screenshot is sent as a picture; older ones keep just their words (keeps it fast)."""
    seen, out = False, []
    for m in reversed(msgs):
        c = m.get("content")
        if isinstance(c, list):
            if not seen and llm.STATE.get("vision"):
                seen = True
                out.append(m)
                continue
            m = {**m, "content": "[earlier screenshot] " + " ".join(p.get("text", "") for p in c if p.get("type") == "text")}
        out.append(m)
    return out[::-1]


def _history():
    last = QUICK.get(THREAD["last"]) if THREAD["last"] else None
    return list((last or {}).get("messages") or [])[-10:]


def solve(text, png_b64, mode, hist=None):
    """mode "ocr": Qwen4 gets only the text Windows read. mode "image": Qwen4 also looks at the screenshot itself.
    hist: the earlier screenshots and answers in this window. The screenshot stays in memory (never saved)."""
    level = config.settings().get("reasoning", "low")
    hist = list(hist or [])
    prompt = SOLVE_PROMPT + ("\nThis is a NEW screenshot in the same session; earlier ones are above for context."
                             if hist else "")
    if mode == "image" and not image_ready():
        new, empty = None, ("The image model isn't on. Pick Image model to turn it on (Qwen4 restarts, about a "
                            "minute), or use Text only.")
    elif mode == "image":
        new = {"role": "user", "content": [
            {"type": "text", "text": prompt + ("\n\nOCR of the same screenshot (may have errors):\n" + text[:6000] if text else "")},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + png_b64}}]}
        empty = None
    else:
        new = {"role": "user", "content": f"{prompt}\n{OCR_NOTE}\n\nSCREEN TEXT:\n{text[:12000]}"} if text else None
        empty = "Couldn't read any text there. Try a bigger box, or switch to Image model for pictures, graphs and math."
    msgs = _keep_last_image(hist + [new]) if new else []
    qid = _new_job("Screen Solve", text, msgs, level=level, max_tokens=1500, solve=True, empty_msg=empty)
    QUICK[qid].update(png=png_b64, mode=mode, hist=hist)
    if new:
        THREAD["last"] = qid
    return qid


def resolve(qid, text, mode=None):
    """'Solve again' with corrected text, or the same capture in the other mode (same place in the conversation)."""
    old = QUICK.get(qid) or {}
    mode = mode if mode in MODES else old.get("mode", "ocr")
    if mode == "image" and not old.get("png"):
        mode = "ocr"
    return solve(text.strip(), old.get("png"), mode, old.get("hist"))


def new_thread():
    THREAD.update(last=None)


def _focus(title):
    """Bring the Screen Solve window to the front (a hotkey press lets this app do that)."""
    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def each(h, _):
        n = user32.GetWindowTextLengthW(h)
        if n and user32.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(h, b, n + 1)
            if b.value.startswith(title):
                found.append(h)
                return False
        return True
    user32.EnumWindows(WNDENUMPROC(each), 0)
    for h in found[:1]:
        user32.ShowWindow(h, 9)                          # SW_RESTORE
        user32.SetForegroundWindow(h)
    return bool(found)


def screen_solve():
    mode = "image" if image_ready() else "ocr"
    shot = grab_screen("Mode: " + ("IMAGE MODEL - Qwen4 looks at the picture (slower)" if mode == "image" else
                                   "TEXT ONLY (OCR) - reads the words, can't see pictures (fast)"))
    if shot.get("cancel"):
        return
    text = read_text(shot.get("ocr") or shot["png"])
    is_open = window_open()
    if not is_open:                                       # a new window starts a fresh conversation
        THREAD.update(last=None, feed=[])
    qid = solve(text, shot["png"], mode, _history())
    THREAD["feed"].append(qid)
    if not (is_open and _focus("Screen Solve")):
        window.open_app(f"{config.APP_URL}/solve", (760, 900))


def follow_up(qid, question):
    """Another question about the same highlighted text, keeping the earlier answer as context."""
    old = QUICK.get(qid)
    if not old:
        return _new_job("Follow-up", "", [])
    msgs = _keep_last_image((old.get("messages") or [])[-10:] + [{"role": "user", "content": question[:2000]}])
    qid2 = _new_job(old["title"], old["text"], msgs, level=config.settings().get("reasoning", "low") if old.get("solve")
                    else "off", max_tokens=1500 if old.get("solve") else 900, solve=old.get("solve"))
    if old.get("solve"):
        QUICK[qid2].update(png=old.get("png"), mode="ocr" if not llm.STATE.get("vision") else old.get("mode", "ocr"))
        THREAD["last"] = qid2
    return qid2


def stash(text):
    """Keep highlighted text for the research window (it's opened by URL, and the text can be long)."""
    qid = next(_ids)
    QUICK[qid] = {"title": "Research", "text": text, "out": [], "done": True, "error": None, "meta": "", "messages": []}
    return qid


# ---------------------------------------------------------------- actions (hotkeys and the Shortcut Wheel)
def _popup(key, title, lines, buttons=(), busy=False, color="blue"):
    from . import notify
    notify.popup("wheel-" + key, title, lines, list(buttons), color=color, label="SECRETARY", busy=busy)


def _window_text():
    """The words in the window in front (Windows OCR), for 'reply to the open email' with nothing highlighted."""
    try:
        from . import capture
        rect = capture.window_rect()
        return capture.ocr(capture.grab_bmp(rect)).strip() if rect else ""
    except Exception as e:
        config.log("hotkeys: reading the window failed:", type(e).__name__, e)
        return ""


# Built by the Email & Calendar chat (CONTRACTS.md). Until they exist the wheel says "coming soon".
FROM_TEXT = {"event": ("planner", "event_from_text", "Calendar event", "Reading the date and time…", "blue"),
             "draft": ("mail", "draft_for_text", "Reply draft", "Reading the email thread and writing a draft…", "amber")}


def from_text(kind, text):
    mod, fn, title, busy, color = FROM_TEXT[kind]
    try:
        func = getattr(importlib.import_module("." + mod, __package__), fn)
    except (ImportError, AttributeError):
        return _popup(kind, title, ["Coming soon: this arrives with the next update."], color="grey")
    if not text:
        return _popup(kind, title, ["Highlight the text first (an email, a message, a date), then try again."], color="grey")
    _popup(kind, title, [busy], busy=True, color=color)
    try:
        r = func(text) or {}
    except Exception as e:
        config.log(f"hotkeys: {fn} failed:", type(e).__name__, e)
        r = {"ok": False, "message": "Sorry, that didn't work. Please try again."}
    if r.get("ok") and r.get("action_id"):          # they show their own Approve popup: just close "working…"
        from . import notify
        return notify.close_popup("wheel-" + kind)
    msg = r.get("message") or ("Done." if r.get("ok") else "Couldn't do that.")
    _popup(kind, title, [msg], color=color if r.get("ok") else "grey")


def ask(text):
    """Ask about the highlighted text: the quick window with the text loaded, waiting for a question (no AI call
    until one is typed). Nothing highlighted: the Chat page."""
    if not text:
        from . import inbox
        inbox.OPEN_REQ.update(t=time.time(), page="chat")
        return window.open_app(config.APP_URL + "/#chat")
    qid = next(_ids)
    QUICK[qid] = {"title": "Ask", "text": text, "out": ["Ask anything about this text below."], "done": True, "error": None,
                  "meta": "", "started": time.time(), "solve": False,
                  "messages": [{"role": "user", "content": "Here is some text I highlighted. I'll ask about it next.\n\nTEXT:\n"
                                + text[:12000]},
                               {"role": "assistant", "content": "Got it. What would you like to know about it?"}]}
    window.open_app(f"{config.APP_URL}/quick?id={qid}", (640, 620))


def remember(text):
    """Save the highlighted text: short = a memory (like the ones Chat learns), long = a note."""
    from . import agent, db
    t = " ".join((text or "").split())
    if not t:
        return _popup("remember", "Remember", ["Highlight what to remember, then try again."], color="grey")
    if agent.SENSITIVE.search(t):
        return _popup("remember", "Not saved", ["That looks like a password or an ID/card number, so I didn't keep it."],
                      color="grey")
    if len(t) <= 200:
        db.add_note("profile", t)
        msg = "Saved to your memories."
    else:
        db.add_note("note", t[:4000])
        msg = "Saved as a note (too long for a memory)."
    _popup("remember", "Remembered", [msg, f"“{t[:120]}”"], color="green")


def run_action(kind, text):
    """Run one action on text that's already been grabbed (plain hotkeys and the wheel both end here)."""
    if kind == "solve":
        return screen_solve()
    if kind == "watch":                       # Autopilot: read the window in front right now
        from . import watcher
        return watcher.read_now()
    if kind == "person":                      # People: "who is this?" for the highlighted name
        from . import people
        return people.who_is(text)
    if kind == "research":
        window.open_app(f"{config.APP_URL}/research/new" + (f"?id={stash(text[:4000])}" if text else ""), (640, 520))
        return
    if kind in FROM_TEXT:
        return from_text(kind, text)
    if kind == "chat":
        return ask(text)
    if kind == "remember":
        return remember(text)
    qid = start_quick(kind, text)
    window.open_app(f"{config.APP_URL}/quick?id={qid}", (640, 620))


def _on_hotkey(kind):
    if kind in ("solve", "watch"):
        return run_action(kind, "")
    text = copy_selection()
    if kind == "draft" and not text:          # nothing highlighted: read the email that's open
        text = _window_text()
    run_action(kind, text)


# ---------------------------------------------------------------- Shortcut Wheel
def wheel_items():
    """The wheel's choices from settings "wheel_items": ["summarize", ...] or [{"id", "label", "icon"}, ...]
    (2-12, clockwise from the top). Unknown ids are skipped; a bad list falls back to the default 11."""
    raw = config.settings().get("wheel_items")
    out = []
    for x in raw if isinstance(raw, list) else []:
        d = {"id": x} if isinstance(x, str) else x if isinstance(x, dict) else {}
        a = ACTIONS.get(d.get("id"))
        if a and not any(o["id"] == d["id"] for o in out):
            out.append({"id": d["id"], "label": str(d.get("label") or a[0])[:16], "icon": str(d.get("icon") or a[1]),
                        "color": a[2], "needs_text": a[3]})
    if len(out) < 2:
        out = [{"id": i, "label": ACTIONS[i][0], "icon": ACTIONS[i][1], "color": ACTIONS[i][2], "needs_text": ACTIONS[i][3]}
               for i in DEFAULT_WHEEL]
    return out[:12]


def wheel_catalog():
    """For a settings page: every action the wheel can hold, the current list and hotkey."""
    return {"actions": [{"id": k, "label": v[0], "needs_text": v[3]} for k, v in ACTIONS.items()],
            "items": [i["id"] for i in wheel_items()], "hotkey": config.settings().get("wheel_hotkey") or DEFAULT_WHEEL_KEY,
            "active": STATE.get("wheel")}                      # the hotkey actually in use (None = none free)


VK_NAMES = {"SPACE": 0x20, "TAB": 0x09, "`": 0xC0, "BACKQUOTE": 0xC0, "/": 0xBF, ";": 0xBA, ".": 0xBE, ",": 0xBC}


def parse_hotkey(s):
    """'Ctrl+Alt+Space' -> (modifier flags, virtual key), or None. Needs at least one of Ctrl/Alt/Win."""
    mods, vk = 0, None
    for p in [p.strip().upper() for p in str(s or "").split("+") if p.strip()]:
        if p in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif p == "ALT":
            mods |= MOD_ALT
        elif p == "SHIFT":
            mods |= 0x4
        elif p in ("WIN", "WINDOWS"):
            mods |= 0x8
        elif len(p) == 1 and p.isalnum():
            vk = ord(p)
        elif re.fullmatch(r"F([1-9]|1\d|2[0-4])", p):
            vk = 0x6F + int(p[1:])
        elif p in VK_NAMES:
            vk = VK_NAMES[p]
        else:
            return None
    return (mods, vk) if vk and mods & (MOD_CONTROL | MOD_ALT | 0x8) else None


def _title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    b = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, b, n + 1)
    return b.value


def _on_wheel(trigger_vk):
    from . import wheel
    items = wheel_items()
    if MAIL_TITLE.search(_title(user32.GetForegroundWindow())):    # an email is open: Reply works with no selection
        for it in items:
            if it["id"] == "draft":
                it["needs_text"] = False

    def done(kind, text, _source):
        try:
            if kind == "draft" and not text:
                text = _window_text()
            run_action(kind, text)
        except Exception as e:
            config.log("wheel: action failed:", kind, type(e).__name__, e)
    try:
        size = config.settings().get("wheel_size", 1.25)          # 1.25 = the user's pick (Dec 2026)
        wheel.run(items, grab=lambda: copy_selection(wait_keys=False), trigger_vk=trigger_vk, on_done=done,
                  scale=size if isinstance(size, (int, float)) else 1.25)
    except Exception as e:
        config.log("wheel failed:", type(e).__name__, e)


WHEEL_ID = 100
WHEEL_FALLBACKS = [DEFAULT_WHEEL_KEY, "Alt+`", "Ctrl+Alt+Q"]     # Ctrl+Alt+Space is often taken (e.g. Claude's quick entry)


def register_wheel(hid=WHEEL_ID):
    """Register the wheel's hotkey on this thread: the "wheel_hotkey" setting, else the first free of
    WHEEL_FALLBACKS. Returns (name, virtual key) or None."""
    names = [config.settings().get("wheel_hotkey") or DEFAULT_WHEEL_KEY] + WHEEL_FALLBACKS
    for name in dict.fromkeys(names):
        hk = parse_hotkey(name)
        if not hk:
            config.log(f"hotkeys: wheel_hotkey {name!r} isn't a hotkey I can use")
        elif user32.RegisterHotKey(None, hid, hk[0] | MOD_NOREPEAT, hk[1]):
            return name, hk[1]
        else:
            config.log(f"hotkeys: {name} is taken by another program; trying the next one for the wheel")
    return None


def worker():
    """Registers the hotkeys and waits for them (a Windows message loop on this thread)."""
    ok = []
    for i, (vk, kind) in enumerate(KEYS.items(), start=1):
        if user32.RegisterHotKey(None, i, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, vk):
            ok.append(chr(vk))
        else:
            config.log(f"hotkeys: Ctrl+Alt+{chr(vk)} is taken by another program")
    detail = "Ctrl+Alt+" + "/".join(ok) if ok else ""
    wh = register_wheel()
    wheel_vk = wh[1] if wh else None
    STATE["wheel"] = wh[0] if wh else None
    if wh:
        detail += f"; wheel {wh[0]}"
    STATE.update(status="on" if detail else "error", detail=detail.strip("; ") or "no hotkeys available")
    config.log("hotkeys:", STATE["detail"])
    ids = {i: kind for i, kind in enumerate(KEYS.values(), start=1)}
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == WM_HOTKEY and msg.wParam == WHEEL_ID:
            threading.Thread(target=_on_wheel, args=(wheel_vk,), daemon=True).start()
        elif msg.message == WM_HOTKEY and msg.wParam in ids:
            threading.Thread(target=_on_hotkey, args=(ids[msg.wParam],), daemon=True).start()
