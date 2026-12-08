"""Global hotkeys on highlighted text (any app):
  Ctrl+Alt+S  summarize      Ctrl+Alt+E  explain      Ctrl+Alt+D  define      Ctrl+Alt+R  research brief
The text is copied with a simulated Ctrl+C; whatever was on the clipboard before is put back afterwards."""
import ctypes
import ctypes.wintypes as wt
import itertools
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

KEYS = {ord("S"): "summarize", ord("E"): "explain", ord("D"): "define", ord("R"): "research"}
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
def _new_job(title, text, messages):
    qid = next(_ids)
    job = {"title": title, "text": text, "out": [], "done": False, "error": None, "meta": "", "started": time.time(),
           "messages": messages}
    QUICK[qid] = job
    for k in sorted(QUICK)[:-30]:
        QUICK.pop(k, None)

    def run():
        try:
            if not text:
                raise ValueError("Highlight some text first, then press the hotkey.")
            r = llm.chat(messages, level="off", max_tokens=900, temperature=0.3, purpose="quick", on_text=job["out"].append)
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
    return _new_job(TITLES[kind], text, [{"role": "user", "content": f"{PROMPTS[kind]}\n\nTEXT:\n{text[:12000]}"}])


def follow_up(qid, question):
    """Another question about the same highlighted text, keeping the earlier answer as context."""
    old = QUICK.get(qid)
    if not old:
        return _new_job("Follow-up", "", [])
    msgs = (old.get("messages") or [])[-8:] + [{"role": "user", "content": question[:2000]}]
    return _new_job(old["title"], old["text"], msgs)


def stash(text):
    """Keep highlighted text for the research window (it's opened by URL, and the text can be long)."""
    qid = next(_ids)
    QUICK[qid] = {"title": "Research", "text": text, "out": [], "done": True, "error": None, "meta": "", "messages": []}
    return qid


def _on_hotkey(kind):
    text = copy_selection()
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
