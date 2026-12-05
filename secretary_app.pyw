"""
Secretary - the Windows app for Local Secretary.

Launch it (desktop shortcut "Secretary"):  starts Ollama, Docker Desktop and the secretary containers,
warms up the fast model, opens the chat window, and turns on the research hotkey.
Ctrl+Alt+R anywhere: sends the text you highlighted (Google Docs, Notepad, anything) to the Research desk.
Turn off (or close this window): stops the containers, unloads the models from both GPUs, closes the chat
window, and (optionally) quits Docker Desktop to free memory.

Standard library only (tkinter + ctypes). Run with:  pythonw -I tools\\secretary_app.pyw
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
import winsound
from tkinter import messagebox, ttk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESEARCH_DIR = os.path.join(os.path.dirname(ROOT), "Secretary Research")
SETTINGS_FILE = os.path.join(ROOT, "data", "app_settings.json")
ICON = os.path.join(ROOT, "tools", "secretary.ico")
HELPER = "http://127.0.0.1:8090"
OLLAMA = "http://127.0.0.1:11434"
TITLE = "Secretary (running)"
NO_WINDOW = 0x08000000
FAST_CTX = 65536  # same num_ctx as n8n and the helper, so the warm-up load is reused

user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
user32.FindWindowW.restype = wt.HWND
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
user32.GetClipboardData.restype = ctypes.c_void_p
MODES = [("sources", "Sources and evidence"), ("evidence", "Evidence for a claim"), ("counter", "Counter-arguments"),
         ("stats", "Statistics and data"), ("overview", "Background overview")]


# ---------------------------------------------------------------- small helpers
def env_value(key, default=""):
    try:
        for line in open(os.path.join(ROOT, ".env"), encoding="utf-8"):
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip() or default
    except OSError:
        pass
    return default


def get_json(url, timeout=3):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read() or b"null")
    except Exception:
        return None


def post_json(url, body, timeout=10):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"null")


def run(cmd, timeout=120):
    try:
        return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(cmd, 1, "", str(e))


def load_settings():
    try:
        return json.load(open(SETTINGS_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        return {"quit_docker": True}


def save_settings(s):
    os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
    json.dump(s, open(SETTINGS_FILE, "w", encoding="utf-8"), indent=1)


def find_browser():
    for browser in (r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe", r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
                    r"%ProgramFiles%\Google\Chrome\Application\chrome.exe", r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
                    r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"):
        browser = os.path.expandvars(browser)
        if os.path.exists(browser):
            return browser
    return None


def open_app_window(url, size="1100,800"):
    """Edge or Chrome "app mode": its own window, no tabs or address bar."""
    browser = find_browser()
    if browser:
        subprocess.Popen([browser, f"--app={url}", f"--window-size={size}"], creationflags=NO_WINDOW)
    else:
        os.startfile(url)


def open_chat():
    open_app_window(f"{HELPER}/")


def open_doc(rid, v=None):
    open_app_window(f"{HELPER}/research/doc?id={rid}" + (f"&v={v}" if v else ""), "1000,1000")


def print_pdf(url, out_path):
    """Chrome's built-in print-to-PDF, headless, with its own profile so it never touches your normal Chrome."""
    browser = find_browser()
    if not browser:
        return False
    profile = os.path.join(os.environ.get("TEMP", ROOT), "secretary-pdf-profile")
    r = run([browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-pdf-header-footer", f"--user-data-dir={profile}",
             "--virtual-time-budget=4000", f"--print-to-pdf={out_path}", url], 90)
    return os.path.exists(out_path)


# ---------------------------------------------------------------- backups (encrypted, on this PC)
BACKUP_DIR = os.path.join(os.path.dirname(ROOT), "Secretary Backups")
BACKUP_KEEP = 14
PW_FILE = os.path.join(os.environ.get("APPDATA", ROOT), "LocalSecretary", "backup-password.bin")


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def dpapi(data, protect=True):
    """Windows DPAPI: only your Windows account on this PC can unlock what it protects."""
    buf = ctypes.create_string_buffer(data, len(data))
    inp, out = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), DATA_BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("Windows could not protect/unprotect the backup password")
    res = ctypes.string_at(out.pbData, out.cbData)
    kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
    return res


def backup_password():
    try:
        return dpapi(open(PW_FILE, "rb").read(), protect=False).decode("utf-8")
    except OSError:
        return None


def save_backup_password(pw):
    os.makedirs(os.path.dirname(PW_FILE), exist_ok=True)
    with open(PW_FILE, "wb") as f:
        f.write(dpapi(pw.encode("utf-8")))


def make_backup():
    """Zip data + .env + your Secretary folders, encrypt with tools/backup_crypto.ps1, keep the newest 14. Returns (ok, message)."""
    import zipfile
    pw = backup_password()
    if not pw:
        return False, "no backup password set"
    docs = os.path.dirname(ROOT)
    sources = [(os.path.join(ROOT, "data"), "data"), (os.path.join(docs, "Secretary Research"), "Secretary Research"),
               (os.path.join(docs, "Secretary Notes"), "Secretary Notes"), (os.path.join(docs, "Secretary Library"), "Secretary Library")]
    tmp = os.path.join(os.environ.get("TEMP", ROOT), f"secretary-backup-{os.getpid()}.zip")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            if os.path.exists(os.path.join(ROOT, ".env")):
                z.write(os.path.join(ROOT, ".env"), ".env")
            for folder, arc in sources:
                for base, dirs, files in os.walk(folder):
                    dirs[:] = [d for d in dirs if d != "library_cache"]
                    for f in files:
                        full = os.path.join(base, f)
                        z.write(full, os.path.join(arc, os.path.relpath(full, folder)))
        os.makedirs(BACKUP_DIR, exist_ok=True)
        out = os.path.join(BACKUP_DIR, f"Secretary backup {time.strftime('%Y-%m-%d %H%M')}.ssbak")
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(ROOT, "tools", "backup_crypto.ps1"),
                            "-Mode", "encrypt", "-In", tmp, "-Out", out], input=pw + "\n", text=True, capture_output=True,
                           timeout=900, creationflags=NO_WINDOW)
        if r.returncode != 0 or not os.path.exists(out):
            return False, (r.stderr or r.stdout or "encryption failed").strip()[-200:]
        olds = sorted((f for f in os.listdir(BACKUP_DIR) if f.endswith(".ssbak")), reverse=True)[BACKUP_KEEP:]
        for f in olds:
            os.remove(os.path.join(BACKUP_DIR, f))
        return True, f"{os.path.basename(out)} ({os.path.getsize(out) / 1e6:.1f} MB)"
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# ---------------------------------------------------------------- Phone Link (only for texts you approved with YES)
def phonelink_send(number, body, name=""):
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(ROOT, "tools", "phonelink_send.ps1")],
                           input=json.dumps({"number": number, "body": body, "name": name}), text=True, capture_output=True, timeout=90,
                           creationflags=NO_WINDOW, encoding="utf-8")
        return json.loads((r.stdout or "").strip().splitlines()[-1])
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


# ---------------------------------------------------------------- screenshot for Ctrl+Alt+V
SCREENSHOT_PS = r"""
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -Namespace W -Name D -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();'
[W.D]::SetProcessDPIAware() | Out-Null
$s = [System.Windows.Forms.Screen]::FromPoint([System.Windows.Forms.Cursor]::Position).Bounds
$bmp = New-Object System.Drawing.Bitmap $s.Width, $s.Height
$g = [System.Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen($s.Location, [System.Drawing.Point]::Empty, $s.Size); $g.Dispose()
$max = 1600
if ($bmp.Width -gt $max) { $h = [int]($bmp.Height * $max / $bmp.Width); $small = New-Object System.Drawing.Bitmap $bmp, $max, $h; $bmp.Dispose(); $bmp = $small }
$ms = New-Object IO.MemoryStream; $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png); [Convert]::ToBase64String($ms.ToArray())
"""


def screenshot_b64():
    r = subprocess.run(["powershell", "-NoProfile", "-Command", SCREENSHOT_PS], capture_output=True, text=True, timeout=30,
                       creationflags=NO_WINDOW)
    return (r.stdout or "").strip()


def close_chat_windows():
    for _ in range(4):
        hwnd = user32.FindWindowW(None, "Secretary")
        if not hwnd:
            return
        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        time.sleep(0.4)


def clipboard_text():
    if not user32.OpenClipboard(None):
        return ""
    try:
        h = user32.GetClipboardData(13)  # CF_UNICODETEXT
        if not h:
            return ""
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p) if p else ""
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def copy_selection(vk=0x52):
    """Wait for Ctrl/Alt/the hotkey letter to be released, press Ctrl+C in the app you're in, return the copied text ('' if nothing)."""
    for _ in range(50):
        if not any(user32.GetAsyncKeyState(k) & 0x8000 for k in (0x11, 0x12, vk)):  # Ctrl, Alt, hotkey letter
            break
        time.sleep(0.02)
    before = user32.GetClipboardSequenceNumber()
    user32.keybd_event(0x11, 0, 0, 0)
    user32.keybd_event(0x43, 0, 0, 0)
    user32.keybd_event(0x43, 0, 2, 0)
    user32.keybd_event(0x11, 0, 2, 0)
    for _ in range(40):
        time.sleep(0.02)
        if user32.GetClipboardSequenceNumber() != before:
            time.sleep(0.05)
            return clipboard_text().strip()
    return ""


# ---------------------------------------------------------------- the app
class App:
    def __init__(self):
        self.ui = queue.Queue()
        self.settings = load_settings()
        self.ready = False
        self.stopping = False
        self.seen_done = None
        self.pdf_tried = set()
        self.root = tk.Tk()
        self.root.title(TITLE)
        self.root.geometry("470x400")
        self.root.resizable(False, False)
        if os.path.exists(ICON):
            self.root.iconbitmap(ICON)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        style = ttk.Style(self.root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Title.TLabel", font=("Segoe UI Semibold", 15))
        style.configure("Body.TLabel", font=("Segoe UI", 10))
        style.configure("Small.TLabel", font=("Segoe UI", 9), foreground="#555")
        style.configure("Off.TButton", font=("Segoe UI Semibold", 10))

        f = ttk.Frame(self.root, padding=16)
        f.pack(fill="both", expand=True)
        head = ttk.Frame(f)
        head.pack(fill="x")
        self.dot = tk.Canvas(head, width=14, height=14, highlightthickness=0, bg=self.root.cget("bg"))
        self.dot.pack(side="left", padx=(0, 8))
        self.dot_id = self.dot.create_oval(2, 2, 12, 12, fill="#d9a400", outline="")
        ttk.Label(head, text="Secretary", style="Title.TLabel").pack(side="left")
        self.status = ttk.Label(f, text="Starting...", style="Body.TLabel", wraplength=430)
        self.status.pack(anchor="w", pady=(8, 0))
        self.model = ttk.Label(f, text="", style="Small.TLabel")
        self.model.pack(anchor="w", pady=(4, 0))
        self.desk = ttk.Label(f, text="", style="Small.TLabel", wraplength=430)
        self.desk.pack(anchor="w", pady=(2, 4))
        self.deskbar_row = ttk.Frame(f)
        self.deskbar = ttk.Progressbar(self.deskbar_row, mode="determinate", maximum=100)
        self.deskbar.pack(side="left", fill="x", expand=True)
        self.deskbar_job = None
        ttk.Button(self.deskbar_row, text="Watch", width=7,
                   command=lambda: self.deskbar_job and open_app_window(f"{HELPER}/research/progress?job={self.deskbar_job}", "700,560")
                   ).pack(side="left", padx=(6, 0))
        self.deskbar_spacer = ttk.Frame(f, height=6)
        self.deskbar_spacer.pack(fill="x")

        row = ttk.Frame(f)
        row.pack(fill="x")
        self.b_chat = ttk.Button(row, text="Open chat", command=open_chat, state="disabled")
        self.b_chat.pack(side="left")
        self.b_research = ttk.Button(row, text="Research...  (Ctrl+Alt+R)", command=lambda: self.ask_research(""), state="disabled")
        self.b_research.pack(side="left", padx=6)
        ttk.Button(row, text="Briefs folder", command=self.open_briefs).pack(side="left")
        row2 = ttk.Frame(f)
        row2.pack(fill="x", pady=(6, 0))
        ttk.Button(row2, text="Features", command=lambda: open_app_window(f"{HELPER}/features", "1080,900")).pack(side="left")
        ttk.Button(row2, text="About me", command=lambda: open_app_window(f"{HELPER}/about", "860,820")).pack(side="left", padx=(6, 0))
        ttk.Button(row2, text="Contacts", command=lambda: open_app_window(f"{HELPER}/contacts", "900,760")).pack(side="left", padx=(6, 0))
        ttk.Button(row2, text="Your data", command=lambda: open_app_window(f"{HELPER}/privacy", "980,860")).pack(side="left", padx=(6, 0))
        row3 = ttk.Frame(f)
        row3.pack(fill="x", pady=(6, 0))
        ttk.Button(row3, text="Back up now", command=lambda: self.start_backup(manual=True)).pack(side="left")
        self.backup_lbl = ttk.Label(row3, text="  " + self.backup_text(), style="Small.TLabel")
        self.backup_lbl.pack(side="left")
        self.backing_up = False
        self.b_selftest = ttk.Button(row3, text="Self-test", command=self.run_selftest)
        self.b_selftest.pack(side="right")

        self.quit_docker = tk.BooleanVar(value=self.settings.get("quit_docker", True))
        ttk.Checkbutton(f, text="Also quit Docker Desktop on Turn off (frees RAM)", variable=self.quit_docker,
                        command=self.save_quit_docker).pack(anchor="w", pady=(14, 8))
        self.b_off = ttk.Button(f, text="Turn off", style="Off.TButton", command=self.turn_off)
        self.b_off.pack(fill="x", ipady=4)

        threading.Thread(target=self.hotkey_loop, daemon=True).start()
        threading.Thread(target=self.start_everything, daemon=True).start()
        self.root.after(200, self.pump)

    # ----- UI plumbing (all widget changes happen on the Tk thread)
    def say(self, text, color=None):
        self.ui.put(("status", text, color))

    def pump(self):
        try:
            while True:
                msg = self.ui.get_nowait()
                kind = msg[0]
                if kind == "status":
                    self.status.config(text=msg[1])
                    if msg[2]:
                        self.dot.itemconfig(self.dot_id, fill=msg[2])
                elif kind == "model":
                    self.model.config(text=msg[1])
                elif kind == "deskpct":
                    pct, jid = msg[1], msg[2]
                    self.deskbar_job = jid
                    if pct is None:
                        self.deskbar_row.pack_forget()
                    else:
                        if not self.deskbar_row.winfo_ismapped():
                            self.deskbar_row.pack(fill="x", before=self.deskbar_spacer)
                        self.deskbar["value"] = pct
                elif kind == "desk":
                    self.desk.config(text=msg[1])
                elif kind == "ready":
                    self.b_chat.config(state="normal")
                    self.b_research.config(state="normal")
                elif kind == "ask":
                    self.ask_research(msg[1])
                elif kind == "done":
                    self.brief_ready(msg[1])
                elif kind == "quick":
                    self.quick(msg[1], msg[2])
                elif kind == "quick_done":
                    w, head, box, label, body = msg[1:]
                    if w.winfo_exists():
                        head.config(text=label)
                        box.config(state="normal")
                        box.delete("1.0", "end")
                        box.insert("1.0", body)
                        box.config(state="disabled")
                elif kind == "backup_done":
                    ok, text, manual = msg[1:]
                    self.backup_lbl.config(text=self.backup_text() if ok else "Backup failed: " + text[:60])
                    if manual and ok:
                        self.toast(f"Backed up: {text}\n(Documents\\Secretary Backups)")
                elif kind == "selftest_done":
                    self.b_selftest.config(state="normal", text="Self-test")
                    failed = "0 failed" not in msg[1]
                    self.say("Self-test: " + msg[1].split("->")[0].strip(), "#d64545" if failed else "#2f9e6e")
                    report = os.path.join(ROOT, "selftest-report.md")
                    if os.path.exists(report):
                        subprocess.Popen(["notepad.exe", report])
                elif kind == "backup_check":
                    if not os.path.exists(PW_FILE):
                        self.ask_backup_password()
                    elif time.time() - self.settings.get("last_backup", 0) > 24 * 3600:
                        self.start_backup()
                elif kind == "screen":
                    self.screen_window(msg[1])
                elif kind == "quit":
                    self.root.destroy()
                    return
        except queue.Empty:
            pass
        self.root.after(200, self.pump)

    # ----- backups
    def backup_text(self):
        t = self.settings.get("last_backup")
        if not os.path.exists(PW_FILE):
            return "Backups: no password set yet"
        return "Last backup: " + (time.strftime("%a %I:%M %p", time.localtime(t)).replace(" 0", " ") if t else "never")

    def ask_backup_password(self):
        w = tk.Toplevel(self.root)
        w.title("Set a backup password")
        if os.path.exists(ICON):
            w.iconbitmap(ICON)
        w.attributes("-topmost", True)
        w.resizable(False, False)
        f = ttk.Frame(w, padding=14)
        f.pack()
        ttk.Label(f, text="Backups of your notes, memories, briefs and contacts are encrypted with this password.\n"
                          "Windows keeps it locked to your account so backups run on their own.\n"
                          "Write it down: without it, the backups can't be opened.", style="Body.TLabel").pack(anchor="w")
        e1, e2 = ttk.Entry(f, show="•", width=34), ttk.Entry(f, show="•", width=34)
        ttk.Label(f, text="Password (8+ characters)", style="Small.TLabel").pack(anchor="w", pady=(10, 0))
        e1.pack(anchor="w")
        ttk.Label(f, text="Again", style="Small.TLabel").pack(anchor="w", pady=(6, 0))
        e2.pack(anchor="w")
        err = ttk.Label(f, text="", foreground="#d64545", style="Small.TLabel")
        err.pack(anchor="w", pady=(6, 0))

        def save(_=None):
            if len(e1.get()) < 8:
                err.config(text="Use at least 8 characters.")
                return
            if e1.get() != e2.get():
                err.config(text="The two passwords don't match.")
                return
            save_backup_password(e1.get())
            w.destroy()
            self.backup_lbl.config(text=self.backup_text())
            self.start_backup()
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Save and back up", command=save).pack(side="right")
        ttk.Button(row, text="Later", command=w.destroy).pack(side="right", padx=6)
        e2.bind("<Return>", save)
        w.after(50, lambda: (w.lift(), e1.focus_set()))

    def start_backup(self, manual=False):
        if self.backing_up:
            return
        if not os.path.exists(PW_FILE):
            self.ask_backup_password()
            return
        self.backing_up = True
        self.backup_lbl.config(text="Backing up...")
        threading.Thread(target=self.backup_worker, args=(manual,), daemon=True).start()

    def backup_worker(self, manual):
        ok, msg = make_backup()
        if ok:
            self.settings["last_backup"] = time.time()
            save_settings(self.settings)
        self.backing_up = False
        self.ui.put(("backup_done", ok, msg, manual))

    def run_selftest(self):
        """Runs tools/selftest.py (read-only: sends nothing, changes nothing) and opens the report."""
        self.b_selftest.config(state="disabled", text="Testing...")
        self.say("Self-test running (about 2 minutes). Nothing is sent and nothing changes.", "#d9a400")

        def work():
            py = os.path.join(os.path.dirname(sys.executable), "python.exe")
            r = run([py if os.path.exists(py) else "py", "-I", os.path.join(ROOT, "tools", "selftest.py")], 900)
            summary = next((l for l in reversed((r.stdout or "").splitlines()) if "passed" in l), "finished")
            self.ui.put(("selftest_done", summary))
        threading.Thread(target=work, daemon=True).start()

    def save_quit_docker(self):
        self.settings["quit_docker"] = bool(self.quit_docker.get())
        save_settings(self.settings)

    def open_briefs(self):
        os.makedirs(RESEARCH_DIR, exist_ok=True)
        os.startfile(RESEARCH_DIR)

    # ----- start
    def start_everything(self):
        try:
            if not get_json(f"{OLLAMA}/api/version"):
                self.say("Starting Ollama (the AI models)...")
                exe = os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama app.exe")
                if os.path.exists(exe):
                    os.startfile(exe)
                for _ in range(60):
                    if get_json(f"{OLLAMA}/api/version"):
                        break
                    time.sleep(2)
            if run(["docker", "info"], 20).returncode != 0:
                self.say("Starting Docker Desktop (about a minute)...")
                for exe in (os.path.expandvars(r"%ProgramFiles%\Docker\Docker\Docker Desktop.exe"),
                            os.path.expandvars(r"%LOCALAPPDATA%\Programs\DockerDesktop\Docker Desktop.exe")):
                    if os.path.exists(exe):
                        os.startfile(exe)
                        break
                for _ in range(90):
                    if run(["docker", "info"], 20).returncode == 0:
                        break
                    time.sleep(3)
                else:
                    raise RuntimeError("Docker Desktop didn't start. Open it from the Start menu, then click Retry.")
            self.say("Starting the secretary...")
            r = run(["docker", "compose", "up", "-d"], 600)
            if r.returncode != 0:
                raise RuntimeError("docker compose failed: " + (r.stderr or r.stdout).strip()[-200:])
            for _ in range(60):
                if get_json(f"{HELPER}/health"):
                    break
                time.sleep(2)
            else:
                raise RuntimeError("The helper didn't answer on port 8090.")
            self.say("Loading the fast model onto the GPUs...")
            try:
                if (get_json(f"{OLLAMA}/api/ps") or {}).get("models"):
                    raise RuntimeError("a model is already loaded and may be busy; don't swap it out")
                post_json(f"{OLLAMA}/api/generate", {"model": env_value("FAST_MODEL", "qwen3.5-9b-gpu"), "prompt": "",
                                                     "keep_alive": "30m", "options": {"num_ctx": FAST_CTX}}, timeout=180)
            except Exception:
                pass  # not fatal: the first message will load it
            self.ready = True
            self.ui.put(("backup_check",))
            self.ui.put(("ready",))
            self.say("Ready. Ctrl+Alt+R research · Ctrl+Alt+S summarize · Ctrl+Alt+E explain · Ctrl+Alt+D define.", "#2f9e6e")
            open_chat()
            threading.Thread(target=self.watch, daemon=True).start()
            threading.Thread(target=self.outbox_loop, daemon=True).start()
        except Exception as e:
            self.say(f"Problem: {e}", "#d64545")

    # ----- live status
    def watch(self):
        while not self.stopping:
            ps = get_json(f"{OLLAMA}/api/ps") or {}
            models = ps.get("models") or []
            if models:
                parts = []
                for m in models:
                    size, vram = m.get("size") or 1, m.get("size_vram") or 0
                    parts.append(f"{m['name'].split(':')[0]} ({round(100 * vram / size)}% GPU)")
                self.ui.put(("model", "In GPU memory: " + ", ".join(parts)))
            else:
                self.ui.put(("model", "In GPU memory: nothing loaded (loads on the next message)"))
            for item in (get_json(f"{HELPER}/api/research/pdf-needed", 10) or {}).get("pdfs", []):
                key = (item["id"], item["v"])
                if key in self.pdf_tried:
                    continue
                self.pdf_tried.add(key)  # one try per version; the Markdown and the document page always work
                os.makedirs(RESEARCH_DIR, exist_ok=True)
                print_pdf(HELPER + item["url"], os.path.join(RESEARCH_DIR, item["pdf"]))
            desk = get_json(f"{HELPER}/api/research") or {}
            jobs = desk.get("jobs") or []
            done = {j["id"] for j in jobs if j.get("status") == "done"}
            if self.seen_done is None:
                self.seen_done = done
            for j in jobs:
                if j["id"] in done - self.seen_done:
                    self.ui.put(("done", j))
            self.seen_done |= done
            active = [j for j in jobs if j.get("status") in ("queued", "running")]
            running = next((j for j in active if j["status"] == "running"), None)
            if running:
                el = int(time.time() - running["t0"]) if running.get("t0") else 0
                txt = (f"Research desk: “{running.get('title') or running['topic'][:50]}” - {running.get('step', '')} "
                       f"· {running.get('pct', 0)}% · {el // 60}:{el % 60:02d}")
                if len(active) > 1:
                    txt += f" (+{len(active) - 1} waiting)"
            else:
                txt = f"Research desk: {len(active)} waiting" if active else "Research desk: idle"
            self.ui.put(("desk", txt))
            self.ui.put(("deskpct", running.get("pct", 0) if running else None, running["id"] if running else None))
            healthy = bool(get_json(f"{HELPER}/health"))
            if not healthy:
                self.misses = getattr(self, "misses", 0) + 1
                if self.misses >= 3:  # ~12 s down, not just a restart blip
                    self.say("The secretary isn't answering. Try Turn off, then start it again.", "#d64545")
            elif getattr(self, "misses", 0):
                self.misses = 0
                self.say("Ready. Ctrl+Alt+R research · Ctrl+Alt+S summarize · Ctrl+Alt+E explain · Ctrl+Alt+D define.", "#2f9e6e")
            time.sleep(4)

    def outbox_loop(self):
        """Texts you approved -> Phone Link. Own thread, every 2 s, so the helper always knows Phone Link is available."""
        while not self.stopping:
            try:
                for item in (get_json(f"{HELPER}/api/outbox", 5) or {}).get("send", []):
                    self.ui.put(("desk", f"Phone Link: sending to {item.get('name') or item['number']}..."))
                    res = phonelink_send(item["number"], item["body"], item.get("name", ""))
                    post_json(f"{HELPER}/api/outbox/result", {"id": item["id"], "ok": bool(res.get("ok")), "error": res.get("error")})
            except Exception:
                pass
            time.sleep(2)

    # ----- hotkey
    HOTKEYS = {1: (0x52, "R", "research"), 2: (0x53, "S", "summarize"), 3: (0x45, "E", "explain"), 4: (0x44, "D", "define"),
               5: (0x56, "V", "screen")}

    def screen_window(self, b64):
        w = tk.Toplevel(self.root)
        w.title("Secretary: On your screen")
        if os.path.exists(ICON):
            w.iconbitmap(ICON)
        w.attributes("-topmost", True)
        w.geometry("560x460")
        f = ttk.Frame(w, padding=12)
        f.pack(fill="both", expand=True)
        head = ttk.Label(f, text="On your screen: looking...", style="Body.TLabel")
        head.pack(anchor="w")
        box = tk.Text(f, wrap="word", font=("Segoe UI", 10), relief="flat", padx=6, pady=6)
        box.pack(fill="both", expand=True, pady=(6, 8))
        box.insert("1.0", "Reading your screen (usually 10-30 seconds)..." if b64 else "Couldn't take a screenshot.")
        box.config(state="disabled")
        ask = ttk.Entry(f)
        row = ttk.Frame(f)
        row.pack(fill="x", side="bottom")
        ask.pack(fill="x", side="bottom", pady=(0, 6))

        def go(question=""):
            head.config(text="On your screen: looking...")
            def work():
                try:
                    r = post_json(f"{HELPER}/api/vision", {"image": b64, "mode": "screen", "question": question}, timeout=600)
                    body, label = r.get("error") or r.get("answer", ""), f"On your screen ({r.get('seconds', '?')} s)"
                except Exception as e:
                    body, label = f"Couldn't reach the secretary: {e}", "On your screen"
                self.ui.put(("quick_done", w, head, box, label, body))
            threading.Thread(target=work, daemon=True).start()

        def copy_answer():
            self.root.clipboard_clear()
            self.root.clipboard_append(box.get("1.0", "end").strip())
        ttk.Button(row, text="Ask", command=lambda: go(ask.get().strip())).pack(side="left")
        ttk.Label(row, text="  type a question above, or just read the answer", style="Small.TLabel").pack(side="left")
        ttk.Button(row, text="Copy", command=copy_answer).pack(side="right")
        ask.bind("<Return>", lambda e: go(ask.get().strip()))
        w.bind("<Escape>", lambda e: w.destroy())
        if b64:
            go()

    def hotkey_loop(self):
        MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, WM_HOTKEY = 0x1, 0x2, 0x4000, 0x0312
        taken = [f"Ctrl+Alt+{letter}" for hid, (vk, letter, _) in self.HOTKEYS.items()
                 if not user32.RegisterHotKey(None, hid, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, vk)]
        if taken:
            self.ui.put(("desk", f"{', '.join(taken)} already used by another program; those hotkeys are off."))
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == WM_HOTKEY and self.ready and not self.stopping and msg.wParam in self.HOTKEYS:
                vk, _, action = self.HOTKEYS[msg.wParam]
                if action == "screen":
                    self.ui.put(("screen", screenshot_b64()))  # take it before any window of ours appears
                    continue
                text = copy_selection(vk)
                self.ui.put(("ask", text) if action == "research" else ("quick", action, text))

    def quick(self, action, text):
        titles = {"summarize": "Summary", "explain": "Explanation", "define": "Key terms"}
        w = tk.Toplevel(self.root)
        w.title(f"Secretary: {titles[action]}")
        if os.path.exists(ICON):
            w.iconbitmap(ICON)
        w.attributes("-topmost", True)
        w.geometry("520x420")
        f = ttk.Frame(w, padding=12)
        f.pack(fill="both", expand=True)
        head = ttk.Label(f, text=f"{titles[action]}: thinking...", style="Body.TLabel")
        head.pack(anchor="w")
        box = tk.Text(f, wrap="word", font=("Segoe UI", 10), relief="flat", padx=6, pady=6)
        box.pack(fill="both", expand=True, pady=(6, 8))
        box.insert("1.0", "Working on it (the fast model usually answers in 5-20 seconds)..." if text else
                   "Nothing was highlighted. Select some text first, then press the hotkey again.")
        box.config(state="disabled")
        row = ttk.Frame(f)
        row.pack(fill="x")

        def copy_answer():
            self.root.clipboard_clear()
            self.root.clipboard_append(box.get("1.0", "end").strip())
        ttk.Button(row, text="Copy", command=copy_answer).pack(side="left")
        ttk.Button(row, text="Research this (Ctrl+Alt+R)", command=lambda: (w.destroy(), self.ask_research(text))).pack(side="left", padx=6)
        ttk.Button(row, text="Close", command=w.destroy).pack(side="right")
        w.bind("<Escape>", lambda e: w.destroy())
        w.after(50, lambda: (w.lift(), w.focus_force()))
        if not text:
            head.config(text=titles[action])
            return

        def work():
            try:
                r = post_json(f"{HELPER}/api/quick", {"action": action, "text": text}, timeout=600)
                body = r.get("error") or r.get("answer", "")
                label = f"{titles[action]} ({r['seconds']} s)" if "seconds" in r else titles[action]
            except Exception as e:
                body, label = f"Couldn't reach the secretary: {e}", titles[action]
            self.ui.put(("quick_done", w, head, box, label, body))
        threading.Thread(target=work, daemon=True).start()

    def ask_research(self, selection):
        w = tk.Toplevel(self.root)
        w.title("Research desk")
        if os.path.exists(ICON):
            w.iconbitmap(ICON)
        w.attributes("-topmost", True)
        w.resizable(False, False)
        f = ttk.Frame(w, padding=14)
        f.pack(fill="both", expand=True)
        if selection:
            words = len(selection.split())
            ttk.Label(f, text=f"Research your highlighted text ({words} words):", style="Body.TLabel").pack(anchor="w")
            prev = selection if len(selection) < 220 else selection[:220] + "..."
            ttk.Label(f, text=f"“{prev}”", style="Small.TLabel", wraplength=420).pack(anchor="w", pady=(2, 8))
            ttk.Label(f, text="Add a question or focus (optional):", style="Body.TLabel").pack(anchor="w")
            box = tk.Text(f, width=56, height=2, font=("Segoe UI", 10), wrap="word")
        else:
            ttk.Label(f, text="What should I research for your paper?", style="Body.TLabel").pack(anchor="w")
            ttk.Label(f, text="Tip: highlight text in your document first, then press Ctrl+Alt+R.", style="Small.TLabel").pack(anchor="w", pady=(0, 6))
            box = tk.Text(f, width=56, height=4, font=("Segoe UI", 10), wrap="word")
        box.pack(fill="x", pady=(2, 10))
        mode = tk.StringVar(value="sources")
        modes = ttk.Frame(f)
        modes.pack(anchor="w")
        for i, (key, label) in enumerate(MODES):
            ttk.Radiobutton(modes, text=label, value=key, variable=mode).grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 18), pady=1)
        err = ttk.Label(f, text="", foreground="#d64545", style="Small.TLabel")
        err.pack(anchor="w", pady=(6, 0))
        btns = ttk.Frame(f)
        btns.pack(fill="x", pady=(6, 0))

        def send(_=None):
            topic = box.get("1.0", "end").strip()
            if not topic and not selection:
                err.config(text="Type a topic or question first.")
                return "break"
            try:
                job = post_json(f"{HELPER}/api/research", {"topic": topic, "selection": selection, "mode": mode.get()})
            except Exception as e:
                err.config(text=f"Couldn't reach the secretary: {e}")
                return "break"
            w.destroy()
            self.queued_notice(job)
            return "break"
        ttk.Button(btns, text="Start research", command=send).pack(side="right")
        ttk.Button(btns, text="Cancel", command=w.destroy).pack(side="right", padx=6)
        box.bind("<Return>", send)
        box.bind("<Shift-Return>", lambda e: None)
        w.bind("<Escape>", lambda e: w.destroy())
        w.after(50, lambda: (w.lift(), w.focus_force(), box.focus_set()))

    def queued_notice(self, job, seconds=12):
        """Small corner notice after Ctrl+Alt+R; doesn't steal focus from what you're writing."""
        t = tk.Toplevel(self.root)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        f = ttk.Frame(t, padding=12, relief="solid")
        f.pack()
        ttk.Label(f, text=f"Research queued (#{job.get('id')}). Keep writing; I'll pop up when the brief is ready (about 4 min).",
                  style="Body.TLabel", wraplength=320).pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Watch progress", command=lambda: (open_app_window(
            f"{HELPER}/research/progress?job={job.get('id')}", "700,560"), t.destroy())).pack(side="left")
        ttk.Button(row, text="OK", command=t.destroy).pack(side="right")
        t.update_idletasks()
        sw, sh = t.winfo_screenwidth(), t.winfo_screenheight()
        t.geometry(f"+{sw - t.winfo_width() - 24}+{sh - t.winfo_height() - 72}")
        t.after(seconds * 1000, lambda: t.winfo_exists() and t.destroy())

    def toast(self, text, seconds=5):
        t = tk.Toplevel(self.root)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        ttk.Label(t, text=text, style="Body.TLabel", wraplength=320, padding=12, relief="solid").pack()
        t.update_idletasks()
        sw, sh = t.winfo_screenwidth(), t.winfo_screenheight()
        t.geometry(f"+{sw - t.winfo_width() - 24}+{sh - t.winfo_height() - 72}")
        t.after(seconds * 1000, t.destroy)

    def brief_ready(self, job):
        winsound.MessageBeep()
        v = job.get("version") or 1
        pdf = os.path.join(RESEARCH_DIR, job.get("pdf") or "")
        heading = "Research brief ready" if v == 1 else f"Brief updated: version {v}"
        w = tk.Toplevel(self.root)
        w.title(heading)
        if os.path.exists(ICON):
            w.iconbitmap(ICON)
        w.attributes("-topmost", True)
        w.resizable(False, False)
        f = ttk.Frame(w, padding=14)
        f.pack()
        ttk.Label(f, text=heading, style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text=job.get("title") or job.get("topic", ""), style="Body.TLabel", wraplength=380).pack(anchor="w", pady=(6, 2))
        ttk.Label(f, text=f"{job.get('sources', '?')} sources · {job.get('minutes', '?')} min · saved in Documents\\Secretary Research",
                  style="Small.TLabel").pack(anchor="w", pady=(0, 10))
        row = ttk.Frame(f)
        row.pack(fill="x")

        def open_pdf():
            for _ in range(20):  # the PDF is printed a few seconds after the brief finishes
                if os.path.exists(pdf):
                    os.startfile(pdf)
                    break
                time.sleep(0.5)
            else:
                messagebox.showinfo("PDF", "The PDF isn't ready yet. Use Open document, or try again in a minute.", parent=w)
            w.destroy()
        if job.get("rid"):
            ttk.Button(row, text="Open document", command=lambda: (open_doc(job["rid"], v), w.destroy())).pack(side="left")
            ttk.Button(row, text="Open PDF", command=open_pdf).pack(side="left", padx=6)
        else:
            path = os.path.join(RESEARCH_DIR, job.get("file") or "")
            ttk.Button(row, text="Open brief", command=lambda: (subprocess.Popen(["notepad.exe", path]), w.destroy())).pack(side="left")
        ttk.Button(row, text="Open folder", command=lambda: (self.open_briefs(), w.destroy())).pack(side="left", padx=6)
        ttk.Button(row, text="Close", command=w.destroy).pack(side="right")
        w.after(50, lambda: (w.lift(), w.focus_force()))

    # ----- stop
    def on_close(self):
        if self.stopping:
            return
        ans = messagebox.askyesnocancel(TITLE, "Turn off the secretary?\n\nYes: stop everything and free the GPUs.\n"
                                               "No: keep it running in the background (minimize).", parent=self.root)
        if ans is True:
            self.turn_off()
        elif ans is False:
            self.root.iconify()

    def turn_off(self):
        if self.stopping:
            return
        active = [j for j in (get_json(f"{HELPER}/api/research") or {}).get("jobs", []) if j.get("status") in ("queued", "running")]
        if active and not messagebox.askyesno(
                TITLE, f"The Research desk is still working on {len(active)} brief(s).\n\nIf you turn off now, it picks up where "
                       "it left off the next time you start the Secretary.\n\nTurn off anyway?", parent=self.root):
            return
        self.stopping = True
        for b in (self.b_chat, self.b_research, self.b_off):
            b.config(state="disabled")
        threading.Thread(target=self.shutdown, daemon=True).start()

    def shutdown(self):
        self.say("Turning off: stopping the secretary...", "#d9a400")
        close_chat_windows()
        run(["docker", "compose", "stop"], 180)
        if os.path.exists(PW_FILE):  # files are quiet now: a consistent backup
            self.say("Turning off: making an encrypted backup...")
            ok, text = make_backup()
            if ok:
                self.settings["last_backup"] = time.time()
                save_settings(self.settings)
        self.say("Turning off: unloading the models from the GPUs...")
        for m in (get_json(f"{OLLAMA}/api/ps") or {}).get("models") or []:
            try:
                post_json(f"{OLLAMA}/api/generate", {"model": m["name"], "keep_alive": 0}, timeout=60)
            except Exception:
                pass
        if self.quit_docker.get():
            self.say("Turning off: closing Docker Desktop...")
            if run(["docker", "desktop", "stop"], 120).returncode != 0:
                run(["taskkill", "/IM", "Docker Desktop.exe"], 30)
        self.say("Off.", "#888888")
        time.sleep(0.6)
        self.ui.put(("quit",))


def main():
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LocalSecretary.App")
    kernel32.CreateMutexW(None, False, "LocalSecretaryAppMutex")
    if kernel32.GetLastError() == 183:  # already running: bring it to the front instead
        hwnd = user32.FindWindowW(None, TITLE)
        if hwnd:
            user32.ShowWindow(hwnd, 9)
            user32.SetForegroundWindow(hwnd)
        return
    App().root.mainloop()


if __name__ == "__main__":
    main()
