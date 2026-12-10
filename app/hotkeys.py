"""Global hotkeys on highlighted text (any app):
  Ctrl+Alt+S  summarize      Ctrl+Alt+E  explain      Ctrl+Alt+D  define      Ctrl+Alt+R  research brief
  Ctrl+Alt+A  Screen Solve: drag a box on the screen (Enter = whole screen); Qwen4 answers what's in it.
  Ctrl+Alt+W  Autopilot: read the window in front right now (plans, deadlines, promises), even when it's off.
The text is copied with a simulated Ctrl+C; whatever was on the clipboard before is put back afterwards."""
import ctypes
import ctypes.wintypes as wt
import itertools
import json
import os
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

KEYS = {ord("S"): "summarize", ord("E"): "explain", ord("D"): "define", ord("R"): "research", ord("A"): "solve", ord("W"): "watch", ord("P"): "person"}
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


def _key(vk, up=False):
    user32.keybd_event(vk, 0, KEYUP if up else 0, 0)


def copy_selection():
    """Ctrl+C in the app in front, read the new clipboard text, then put the old clipboard back."""
    deadline = time.time() + 1.5                       # wait until the hotkey's Ctrl/Alt are released
    while time.time() < deadline and any(user32.GetAsyncKeyState(k) & 0x8000 for k in (VK_CONTROL, VK_MENU, VK_SHIFT)):
        time.sleep(0.03)
    old = _get_clip()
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
        threading.Timer(0.6, _set_clip, args=(old,)).start()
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


def _on_hotkey(kind):
    if kind == "solve":
        return screen_solve()
    if kind == "watch":                       # Autopilot: read the window in front right now
        from . import watcher
        return watcher.read_now()
    text = copy_selection()
    if kind == "person":                      # People: "who is this?" for the highlighted name
        from . import people
        return people.who_is(text)
    if kind == "research":
        window.open_app(f"{config.APP_URL}/research/new" + (f"?id={stash(text[:4000])}" if text else ""), (640, 520))
        return
    qid = start_quick(kind, text)
    window.open_app(f"{config.APP_URL}/quick?id={qid}", (640, 620))


def worker():
    """Registers the hotkeys and waits for them (a Windows message loop on this thread)."""
    ok = []
    for i, (vk, kind) in enumerate(KEYS.items(), start=1):
        if user32.RegisterHotKey(None, i, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, vk):
            ok.append(chr(vk))
        else:
            config.log(f"hotkeys: Ctrl+Alt+{chr(vk)} is taken by another program")
    STATE.update(status="on" if ok else "error", detail="Ctrl+Alt+" + "/".join(ok) if ok else "no hotkeys available")
    config.log("hotkeys:", STATE["detail"])
    ids = {i: kind for i, kind in enumerate(KEYS.values(), start=1)}
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == WM_HOTKEY and msg.wParam in ids:
            threading.Thread(target=_on_hotkey, args=(ids[msg.wParam],), daemon=True).start()
