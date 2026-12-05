"""
Local Secretary self-test. Checks everything that can be checked automatically, WITHOUT sending texts or Telegram messages,
without touching your chat history or pending questions, and without changing your data.

Run:   py tools\\selftest.py              (about 2-3 minutes)
       py tools\\selftest.py --full       (+ research model round trip and a Phone Link dry run that stops before Send)
Report: selftest-report.md in this folder.
"""
import base64
import ctypes
import json
import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.dirname(ROOT)
FULL = "--full" in sys.argv
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
NO_WINDOW = 0x08000000
results = []  # (area, check, status, detail, seconds)


def http(url, body=None, timeout=60, raw=False):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"}, method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
        return (r.status, data) if raw else json.loads(data or b"null")


def sh(cmd, timeout=120, input=None):
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout, input=input,
                       creationflags=NO_WINDOW, encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def in_helper(code, timeout=180):
    """Run Python inside the helper container (read-only checks against the real code)."""
    env = dict(os.environ, MSYS_NO_PATHCONV="1")
    r = subprocess.run(["docker", "compose", "exec", "-T", "-e", "PYTHONIOENCODING=utf-8", "helper", "python", "-c",
                        "import sys, json; sys.path.insert(0, '/app'); import helper as h\n" + code],
                       cwd=ROOT, capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW, env=env,
                       encoding="utf-8", errors="replace")
    out = (r.stdout or "").strip().splitlines()
    if r.returncode != 0 or not out:
        raise RuntimeError((r.stderr or r.stdout or "no output").strip()[-300:])
    return json.loads(out[-1])


def check(area, name):
    def deco(fn):
        t = time.time()
        try:
            res = fn()
            status, detail = res if isinstance(res, tuple) else ("PASS", res or "")
        except Exception as e:
            status, detail = "FAIL", f"{type(e).__name__}: {e}"
        results.append((area, name, status, str(detail)[:300], round(time.time() - t, 1)))
        print(f"[{status:4}] {area:13} {name}: {str(detail)[:140]}", flush=True)
        return fn
    return deco


def last_chat_tools():
    return in_helper("""
import sqlite3
db = sqlite3.connect('file:/n8ndb/database.sqlite?mode=ro', uri=True)
eid, st, data = db.execute("select e.id, e.status, d.data from execution_entity e join execution_data d on d.executionId=e.id where e.workflowId='SecChatV2000000001' order by e.id desc limit 1").fetchone()
run = h.unflatten(data).get('resultData', {}).get('runData', {}) or {}
skip = {'Message in', 'Route', 'Research?', 'Fast model', 'Research model', 'Secretary', 'Researcher', 'Reply'}
print(json.dumps({'status': st, 'tools': [k for k in run if k not in skip],
                  'errors': [k for k, v in run.items() if any(r.get('error') for r in v)]}))""")


def chat(text):
    """Same path as your real messages (including the made-up-answer guard), on a separate session: nothing is recorded."""
    r = http("http://127.0.0.1:8090/api/selftest/chat", {"text": text}, timeout=600)
    info = last_chat_tools()
    info["steps"] = r.get("steps", [])
    return r.get("reply", ""), r.get("route"), r.get("seconds"), info


def looked_up(info, emoji, reply):
    """PASS if the right lookup ran; WARN if the guard stopped a made-up answer; FAIL otherwise."""
    if any(emoji in s for s in info["steps"]):
        return "PASS"
    return "WARN" if "couldn't check" in reply else "FAIL"


# ======================================================================= infrastructure
@check("Ollama", "server and models")
def _():
    v = http("http://127.0.0.1:11434/api/version")["version"]
    names = {m["name"].split(":latest")[0] for m in http("http://127.0.0.1:11434/api/tags")["models"]}
    need = {"qwen3.5-9b-gpu", "qwen3-14b-gpu", "qwen3:14b", "qwen3.5:9b"}
    missing = need - names
    return ("FAIL", f"missing models: {missing}") if missing else f"v{v}, all 4 models present"


@check("Ollama", "GPU settings")
def _():
    env = {k: os.environ.get(k) or "" for k in ("OLLAMA_FLASH_ATTENTION", "OLLAMA_KV_CACHE_TYPE", "OLLAMA_NUM_PARALLEL")}
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            for name in env:
                try:
                    env[name] = winreg.QueryValueEx(k, name)[0]
                except OSError:
                    pass
    except ImportError:
        pass
    want = {"OLLAMA_FLASH_ATTENTION": "1", "OLLAMA_KV_CACHE_TYPE": "q8_0", "OLLAMA_NUM_PARALLEL": "1"}
    bad = {k: v for k, v in env.items() if v != want[k]}
    return ("WARN", f"unexpected: {bad}") if bad else "flash attention on, q8_0 cache, 1 request at a time"


@check("GPU", "both cards and PCIe links")
def _():
    code, out = sh(["nvidia-smi", "--query-gpu=name,memory.used,memory.total,pcie.link.width.current,pcie.link.width.max",
                    "--format=csv,noheader"], 30)
    rows = [r.split(", ") for r in out.strip().splitlines() if r.strip()]
    if len(rows) < 2:
        return "FAIL", f"expected 2 GPUs, got: {out.strip()[:120]}"
    narrow = [r[0] for r in rows if r[3].strip() == "1"]
    detail = "; ".join(f"{r[0]} {r[1]}/{r[2]} x{r[3]}" for r in rows)
    return ("WARN", detail + " | a card runs at PCIe x1 (reseat it for faster replies)") if narrow else detail


@check("GPU", "fast model fully on GPU")
def _():
    loaded = http("http://127.0.0.1:11434/api/ps")["models"]
    if not loaded:
        return "PASS", "nothing loaded right now (loads on the next message)"
    out = []
    bad = False
    for m in loaded:
        pct = round(100 * m["size_vram"] / m["size"])
        bad |= pct < 100
        out.append(f"{m['name']} {pct}% GPU ctx {m.get('context_length')}")
    return ("WARN" if bad else "PASS"), "; ".join(out)


@check("Docker", "engine and containers")
def _():
    code, out = sh(["docker", "compose", "ps", "--format", "{{.Service}}={{.State}}"], 60)
    states = dict(l.split("=", 1) for l in out.strip().splitlines() if "=" in l)
    down = [s for s in ("n8n", "searxng", "helper") if states.get(s) != "running"]
    return ("FAIL", f"not running: {down}") if down else "n8n, searxng, helper running"


@check("Docker", "VM memory cap (.wslconfig)")
def _():
    p = os.path.join(os.path.expanduser("~"), ".wslconfig")
    if not os.path.exists(p):
        return "WARN", "no .wslconfig: Docker's VM can grow to half your RAM"
    txt = open(p, encoding="utf-8").read()
    return "PASS" if "memory=" in txt else "WARN", " ".join(l.strip() for l in txt.splitlines() if "=" in l)


@check("Security", "services only on this PC")
def _():
    code, out = sh(["powershell", "-NoProfile", "-Command",
                    "Get-NetTCPConnection -State Listen | Where-Object LocalPort -in 5679,8888,8090,11434 | "
                    "ForEach-Object { $_.LocalAddress + ':' + $_.LocalPort }"], 60)
    addrs = sorted(set(out.split()))
    exposed = [a for a in addrs if not a.startswith(("127.0.0.1", "::1"))]
    return ("FAIL", f"reachable from the network: {exposed}") if exposed else ", ".join(addrs)


@check("n8n", "health and workflows")
def _():
    status, _ = http("http://127.0.0.1:5679/healthz", raw=True)
    wf = in_helper("""
import sqlite3
db = sqlite3.connect('file:/n8ndb/database.sqlite?mode=ro', uri=True)
print(json.dumps([[i, n, a] for i, n, a in db.execute('select id, name, active from workflow_entity')]))""")
    want = {f[:-5] for f in os.listdir(os.path.join(ROOT, "workflows")) if f.endswith(".json")}  # retired ones stay off
    wf = [[n, a] for i, n, a in wf if i in want]
    off = [n for n, a in wf if not a]
    return ("FAIL", f"not published: {off}") if off else f"HTTP {status}, {len(wf)} workflows published"


@check("Helper", "health, Telegram, Canvas")
def _():
    hl = http("http://127.0.0.1:8090/health")
    missing = [k for k in ("telegram", "telegram_chat_set") if not hl.get(k)]
    canvas = hl.get("canvas_token") or hl.get("canvas_feed")
    if missing:
        return "WARN", f"not set: {missing}"
    return "PASS" if canvas else "WARN", f"Telegram on, Canvas {'on' if canvas else 'not set'}"


@check("Telegram", "bot reachable (no message sent)")
def _():
    me = in_helper("print(json.dumps(h.tg_api('getMe')))")
    return f"@{me['result']['username']}" if me.get("ok") else ("FAIL", str(me))


@check("Search", "web and academic search")
def _():
    g = http("http://127.0.0.1:8888/search?q=public+library+hours&format=json", timeout=40)
    s = http("http://127.0.0.1:8888/search?q=sleep+deprivation+memory&format=json&categories=science", timeout=40)
    engines = sorted({e for r in s.get("results", []) for e in r.get("engines", [])})
    ok = len(g.get("results", [])) > 3 and len(s.get("results", [])) > 3
    return ("PASS" if ok else "FAIL"), f"web {len(g.get('results', []))} results, academic {len(s.get('results', []))} ({', '.join(engines)})"


@check("Pages", "app pages load")
def _():
    bad = []
    for p in ("/", "/features", "/about", "/privacy", "/research/progress?job=0", "/api/state"):
        st, _ = http("http://127.0.0.1:8090" + p, raw=True)
        if st != 200:
            bad.append(f"{p}={st}")
    return ("FAIL", ", ".join(bad)) if bad else "chat, features, about me, your data, progress page, state"


# ======================================================================= logic (unit checks against the real code)
@check("Logic", "date resolver")
def _():
    r = in_helper("""
from datetime import date
print(json.dumps([h.resolve_day_phrases('next Thursday', date(2026, 12, 1)), h.resolve_day_phrases('this Friday', date(2026, 12, 5)),
                  h.resolve_day_phrases('tomorrow', date(2026, 12, 31))]))""")
    ok = "2026-12-10" in r[0] and "2026-12-11" in r[1] and "2027-01-01" in r[2]
    return ("PASS" if ok else "FAIL"), " | ".join(r)


@check("Logic", "fake-claim detector")
def _():
    r = in_helper("""print(json.dumps([bool(h.CLAIM_RE.search(t)) for t in [
 "I've set a reminder for 8 PM", "Got it, \\"yo\\" sent to Sam", "I checked your calendar", "Would you like me to add it?",
 "Here is what's on your calendar:"]]))""")
    ok = r == [True, True, True, False, False]
    return ("PASS" if ok else "FAIL"), f"{r} (expected [T, T, T, F, F])"


@check("Logic", "catch-up after the PC was off")
def _():
    r = in_helper("""
from datetime import datetime
f = lambda a, b: (h.missed_checkin(datetime.fromisoformat(a).replace(tzinfo=h.TZ), datetime.fromisoformat(b).replace(tzinfo=h.TZ)) or (0, None))[1]
print(json.dumps([f('2026-12-01 23:30', '2026-12-02 10:15'), f('2026-12-02 08:00', '2026-12-02 08:30'), f('2026-12-06 12:00', '2026-12-06 19:00')]))""")
    ok = r == ["morning", None, "week"]
    return ("PASS" if ok else "FAIL"), f"{r} (expected morning, none, week)"


@check("Texts", "parser (dry run, nothing sent)")
def _():
    r = in_helper("""
cases = ['Text - 9255550142 - What is up bro', 'text 925-555-1234 hey, on my way', 'text Bob hi there']
print(json.dumps([[h.plan_text(t).get('number', ''), h.plan_text(t).get('body', ''), h.plan_text(t).get('error', '')] for t in cases]))""")
    ok = r[0][:2] == ["+19255550142", "What is up bro"] and r[1][:2] == ["+19255551234", "hey, on my way"] and "Bob" in r[2][2]
    return ("PASS" if ok else "FAIL"), f"{r[0][:2]} {r[1][:2]} unknown name asks: {bool(r[2][2])}"


@check("Texts", "Phone Link ready (app polling the outbox)")
def _():
    r = in_helper("import time; print(json.dumps(round(time.time() - h.state_get().get('app_seen', 0))))")
    return ("PASS", f"app checked {r} s ago") if r < 90 else ("WARN", "the Secretary app isn't running, so texts fall back to copy-and-paste")


# ======================================================================= AI features (read-only)
@check("Chat", "fast model + notes tool")
def _():
    reply, route, secs, info = chat("What's on my to-do list?")
    return looked_up(info, "📝", reply), f"{secs}s, steps {info['steps']}: {reply[:80]}"


@check("Chat", "dates come from the code")
def _():
    reply, route, secs, info = chat("What is the date next Tuesday? Answer with just the date.")
    from datetime import date, timedelta
    t = date.today()
    nxt = t + timedelta(days=(1 - t.weekday()) % 7 or 7)
    if nxt <= t + timedelta(days=6 - t.weekday()):
        nxt += timedelta(days=7)
    ok = nxt.strftime("%b") in reply and str(nxt.day) in reply
    return ("PASS" if ok else "WARN"), f"{secs}s: {reply[:80]} (expected {nxt.strftime('%a %b %d')})"


@check("Google", "Calendar read")
def _():
    reply, route, secs, info = chat("What's on my calendar tomorrow?")
    return looked_up(info, "📅", reply), f"{secs}s, steps {info['steps']}, n8n errors {info['errors']}"


@check("Google", "Gmail search (read only)")
def _():
    reply, route, secs, info = chat("Do I have any unread emails from today? Just count them.")
    return looked_up(info, "📧", reply), f"{secs}s, steps {info['steps']}, n8n errors {info['errors']}"


@check("Canvas", "due dates")
def _():
    reply, route, secs, info = chat("What's due on Canvas in the next 7 days?")
    return looked_up(info, "🎓", reply), f"{secs}s, steps {info['steps']}: {reply[:70]}"


@check("Library", "ask your sources (search)")
def _():
    r = http("http://127.0.0.1:8090/library?q=sleep")
    return f"{r['documents']} documents indexed, {len(r['results'])} passages for 'sleep'"


@check("Quick", "Ctrl+Alt+S summarize (API)")
def _():
    t = time.time()
    r = http("http://127.0.0.1:8090/api/quick", {"action": "summarize", "text": "The library extends its hours during finals week: "
             "it opens at 7 AM and closes at 2 AM from December 7 to December 18. Study rooms can be booked online for up to 3 hours."},
             timeout=300)
    return ("PASS" if r.get("answer") else "FAIL"), f"{time.time() - t:.0f}s: {r.get('answer', r)[:90]}"


@check("Vision", "Ctrl+Alt+V / photos (test image)")
def _():
    code, b64 = sh(["powershell", "-NoProfile", "-Command",
                    "Add-Type -AssemblyName System.Drawing; $b = New-Object System.Drawing.Bitmap 700, 260; "
                    "$g = [System.Drawing.Graphics]::FromImage($b); $g.Clear([System.Drawing.Color]::White); "
                    "$f = New-Object System.Drawing.Font('Segoe UI', 28); "
                    "$g.DrawString('ERROR 404: Page not found', $f, [System.Drawing.Brushes]::Red, 20, 90); "
                    "$m = New-Object IO.MemoryStream; $b.Save($m, [System.Drawing.Imaging.ImageFormat]::Png); [Convert]::ToBase64String($m.ToArray())"], 60)
    t = time.time()
    r = http("http://127.0.0.1:8090/api/vision", {"image": b64.strip(), "mode": "screen"}, timeout=300)
    ok = "404" in (r.get("answer") or "")
    return ("PASS" if ok else "WARN"), f"{time.time() - t:.0f}s: {(r.get('answer') or str(r))[:90]}"


@check("Voice", "speech to text (synthetic voice)")
def _():
    wav = os.path.join(os.environ.get("TEMP", ROOT), "secretary-selftest.wav")
    sh(["powershell", "-NoProfile", "-Command", "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SetOutputToWaveFile('{wav}'); $s.Speak('Remind me to call the dentist tomorrow morning.'); $s.Dispose()"], 60)
    t = time.time()
    r = http("http://127.0.0.1:8090/api/voice", {"audio": base64.b64encode(open(wav, "rb").read()).decode(), "mime": "audio/wav",
                                                 "mode": "chat"}, timeout=300)
    os.remove(wav)
    ok = "dentist" in (r.get("text") or "").lower()
    return ("PASS" if ok else "FAIL"), f"{time.time() - t:.0f}s: {r.get('text', r)}"


@check("Research", "desk queue and briefs")
def _():
    jobs = http("http://127.0.0.1:8090/api/research")["jobs"]
    failed = [j for j in jobs[:10] if j["status"] == "failed"]
    stuck = [j for j in jobs if j["status"] == "running" and j.get("t0") and time.time() - j["t0"] > 1800]
    pdfs = http("http://127.0.0.1:8090/api/research/pdf-needed")["pdfs"]
    detail = f"{len(jobs)} jobs, {len(failed)} recent failed, {len(stuck)} stuck, {len(pdfs)} PDFs not printed"
    return ("WARN" if failed or stuck or pdfs else "PASS"), detail


# ======================================================================= your data and backups
@check("Data", "privacy page and export")
def _():
    rows = http("http://127.0.0.1:8090/api/privacy")["rows"]
    st, data = http("http://127.0.0.1:8090/api/privacy/export", raw=True, timeout=120)
    return f"{len(rows)} data types listed, export {len(data) / 1e6:.1f} MB"


@check("Backup", "password set and latest backup opens")
def _():
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import importlib.util
    spec = importlib.util.spec_from_file_location("sa", os.path.join(ROOT, "tools", "secretary_app.pyw"))
    sa = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sa)
    pw = sa.backup_password()
    if not pw:
        return "WARN", "no backup password set yet (the Secretary app asks for it)"
    files = sorted((f for f in os.listdir(sa.BACKUP_DIR) if f.endswith(".ssbak")), reverse=True) if os.path.isdir(sa.BACKUP_DIR) else []
    if not files:
        return "WARN", "password set, but no backup yet (Turn off, or Back up now)"
    newest = os.path.join(sa.BACKUP_DIR, files[0])
    age_h = (time.time() - os.path.getmtime(newest)) / 3600
    out = os.path.join(os.environ.get("TEMP", ROOT), "secretary-selftest-restore.zip")
    code, msg = sh(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(ROOT, "tools", "backup_crypto.ps1"),
                    "-Mode", "decrypt", "-In", newest, "-Out", out], 300, input=pw + "\n")
    import zipfile
    ok = code == 0 and zipfile.is_zipfile(out)
    n = len(zipfile.ZipFile(out).namelist()) if ok else 0
    if os.path.exists(out):
        os.remove(out)
    return ("PASS" if ok and age_h < 48 else "WARN" if ok else "FAIL"), f"{files[0]}: {age_h:.0f} h old, opens with your password: {ok} ({n} files)"


@check("Windows", "app, hotkeys, shortcuts")
def _():
    code, out = sh(["tasklist", "/FI", "IMAGENAME eq pythonw.exe"], 30)
    running = "pythonw.exe" in out
    user32 = ctypes.windll.user32
    free = []
    for vk, letter in ((0x52, "R"), (0x53, "S"), (0x45, "E"), (0x44, "D"), (0x56, "V")):
        if user32.RegisterHotKey(None, 9000 + vk, 0x2 | 0x1 | 0x4000, vk):  # we could grab it: nobody (not the app) holds it
            user32.UnregisterHotKey(None, 9000 + vk)
            free.append(letter)
    start = os.path.exists(os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs\Secretary.lnk"))
    desk = os.path.exists(os.path.join(os.path.expanduser("~"), "Desktop", "Secretary.lnk"))
    bad = (not running) or free or not start
    detail = f"app {'running' if running else 'NOT running'}; hotkeys not held by the app: {free or 'none'}; Start menu {start}, desktop {desk}"
    return ("WARN" if bad else "PASS"), detail


# ======================================================================= optional, slower checks
if FULL:
    @check("Research", "research model round trip")
    def _():
        reply, route, secs, info = chat("research: name two quiet places to study in a city library, one line each")
        ok = route == "research" and len(reply) > 40
        return ("PASS" if ok else "FAIL"), f"{secs}s, route {route}, tools {info['tools']}"

    @check("Texts", "Phone Link dry run (stops before Send)")
    def _():
        code, out = sh(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(ROOT, "tools", "phonelink_send.ps1")],
                       120, input=json.dumps({"number": "+15555550123", "name": "", "body": "SELF-TEST - not sent", "dry": True}))
        r = json.loads(out.strip().splitlines()[-1])
        ok = r.get("ok") and "dry run" in (r.get("error") or "")
        return ("PASS" if ok else "FAIL"), f"recipient chip {r.get('recipient')}: {r.get('error')}"


# ======================================================================= report
counts = {s: sum(1 for r in results if r[2] == s) for s in ("PASS", "WARN", "FAIL")}
lines = [f"# Secretary self-test, {time.strftime('%Y-%m-%d %H:%M')}", "",
         f"**{counts['PASS']} passed, {counts['WARN']} warnings, {counts['FAIL']} failed** "
         f"({'full' if FULL else 'standard'} run, {sum(r[4] for r in results):.0f} s)", "",
         "| | Area | Check | Result | Time |", "|---|---|---|---|---|"]
icon = {"PASS": "✅", "WARN": "⚠️", "FAIL": "❌"}
for area, name, status, detail, secs in results:
    lines.append(f"| {icon[status]} | {area} | {name} | {detail.replace('|', '/')} | {secs}s |")
lines += ["", "Nothing was sent (no texts, no Telegram messages) and your chat history and data were not changed.",
          "Checks that need a person are in GUIDE.md, section *Testing checklist*."]
open(os.path.join(ROOT, "selftest-report.md"), "w", encoding="utf-8").write("\n".join(lines))
print(f"\n{counts['PASS']} passed, {counts['WARN']} warnings, {counts['FAIL']} failed -> selftest-report.md")
