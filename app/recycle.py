"""Send files to the Windows Recycle Bin (so the user can still restore them), and clear chat / image-prompt history
by saving it to a file and recycling that file."""
import ctypes
import os
import time
from ctypes import wintypes

from . import config


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", ctypes.c_uint), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


def to_bin(path):
    """Move one file to the Recycle Bin. Raises if Windows couldn't."""
    FO_DELETE, FOF_ALLOWUNDO, FOF_NOCONFIRMATION, FOF_SILENT, FOF_NOERRORUI = 3, 0x40, 0x10, 0x4, 0x400
    path = os.path.abspath(path)
    op = _SHFILEOPSTRUCTW(None, FO_DELETE, path + chr(0), None,
                          FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI, False, None, None)
    if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) or os.path.exists(path):
        raise RuntimeError("Windows couldn't move it to the Recycle Bin.")


def _save_and_recycle(title, text):
    """Write the history to a text file in data\\ and send that file to the Recycle Bin."""
    name = f"{title} {time.strftime('%Y-%m-%d %H%M%S')}.txt"
    path = os.path.join(config.DATA, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    to_bin(path)
    return name


def chat_history():
    """Qwen4 chat: every message (app, Telegram, check-ins) goes to a file in the Recycle Bin, then out of the app.
    Notes, to-dos, memories, contacts and approvals are kept."""
    from . import db, hotkeys
    rows = db.q("SELECT session, role, source, ts, text FROM messages ORDER BY id")
    if not rows:
        return {"count": 0, "file": None}
    lines, sess = [], None
    for r in rows:
        if r["session"] != sess:
            sess = r["session"]
            lines.append(f"\n===== Conversation {sess} =====\n")
        lines.append(f"[{r['ts']}] {r['role']} ({r['source']}):\n{r['text']}\n")
    name = _save_and_recycle("Secretary chat history", "".join(lines).lstrip())
    db.run("DELETE FROM messages")
    db.run("INSERT INTO messages_fts(messages_fts) VALUES('rebuild')")
    db.kv_set("chat_titles", {})                           # names given to past chats
    db.kv_set("held", [])                                  # check-ins waiting for quiet hours to end
    db.new_session()
    hotkeys.QUICK.clear()                                  # popup answers kept in memory
    hotkeys.THREAD.update(last=None, feed=[])
    from . import llm
    llm.forget_saved()                                     # Qwen4's saved warm-up copy holds recent chat too
    _compact()
    config.log(f"chat history deleted ({len(rows)} messages, sent to the Recycle Bin)")
    return {"count": len(rows), "file": name}


def image_history():
    """Image maker: the prompt list goes to a file in the Recycle Bin; the list and the log lines about pictures are
    cleared. The pictures themselves are kept (delete those one by one in the Images window)."""
    from . import imagegen
    jobs = sorted(imagegen.JOBS.values(), key=lambda j: j["id"])
    log_path = os.path.join(config.LOGS, "app.log")
    keys = ("image made in", "image failed", "photo edit")
    try:
        with open(log_path, encoding="utf-8", errors="replace") as f:
            log_lines = f.readlines()
    except OSError:
        log_lines = []
    pic_lines = [ln for ln in log_lines if any(k in ln for k in keys)]
    if not jobs and not pic_lines:
        return {"count": 0, "file": None}
    out = ["Image maker prompts\n"]
    for j in jobs:
        out.append(f"\n[{time.strftime('%Y-%m-%d %H:%M', time.localtime(j['started']))}] "
                   f"{'EDIT' if j['edit'] else 'NEW'} {j['status']} {j.get('file') or ''}\n{j['prompt']}\n")
    if pic_lines:
        out.append("\nFrom the app log:\n" + "".join(pic_lines))
    name = _save_and_recycle("Secretary image prompts", "".join(out))
    for k, j in list(imagegen.JOBS.items()):
        if j["status"] not in ("queued", "generating"):
            imagegen.JOBS.pop(k, None)
    if pic_lines:
        with open(log_path, "w", encoding="utf-8") as f:
            f.writelines(ln for ln in log_lines if not any(k in ln for k in keys))
    config.log("image prompt history deleted (sent to the Recycle Bin)")
    return {"count": len(jobs) + len(pic_lines), "file": name}


def autopilot_history():
    """Autopilot: the screen notes and the app/window log go to a file in the Recycle Bin, then out of the app."""
    from . import db, watcher
    notes = db.q("SELECT ts, app, title, text FROM screen_notes ORDER BY id")
    acts = db.q("SELECT start, end, app, title, seconds FROM activity ORDER BY id")
    finds = db.q("SELECT ts, kind, title, details, status FROM findings ORDER BY id")
    habs = db.q("SELECT status, text, rule FROM habits ORDER BY id")
    if not notes and not acts and not finds and not habs:
        return {"count": 0, "file": None}
    out = ["Autopilot findings\n"] + [f"[{r['ts']}] {r['kind']} ({r['status']}): {r['title']}\n{r['details']}\n"
                                      for r in finds]
    out.append("\n\nLearned habits\n")
    out += [f"[{r['status']}] {r['text']}\n" for r in habs]
    out.append("\n\nAutopilot screen notes\n")
    for r in notes:
        out.append(f"\n[{r['ts']}] {r['app']} - {r['title']}\n{r['text']}\n")
    out.append("\n\nApps and windows\n")
    for r in acts:
        out.append(f"{r['start']} to {r['end'][11:]} ({r['seconds'] // 60} min) {r['app']} - {r['title']}\n")
    name = _save_and_recycle("Secretary autopilot notes", "".join(out))
    db.run("DELETE FROM screen_notes")
    db.run("INSERT INTO screen_fts(screen_fts) VALUES('rebuild')")
    db.run("DELETE FROM activity")
    db.run("DELETE FROM findings")
    db.run("DELETE FROM habits")                         # habits are learned from the same Autopilot history
    db.run("DELETE FROM kv WHERE key='work_logs'")        # daily work logs are built from the window history
    watcher.forget()
    _compact()
    config.log(f"autopilot notes deleted ({len(notes)} notes, {len(acts)} app stretches; sent to the Recycle Bin)")
    return {"count": len(notes) + len(acts) + len(finds) + len(habs), "file": name}


def _compact():
    """Rewrite the database so deleted messages don't linger inside the file."""
    from . import db
    try:
        db.run("PRAGMA wal_checkpoint(TRUNCATE)")
        db.run("VACUUM")
        db.run("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception as e:
        config.log("compact failed:", type(e).__name__, e)

