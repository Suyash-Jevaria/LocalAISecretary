"""Checks the engine settings and the downloader with made-up graphics cards and tiny files from this PC. No AI, no internet.
Run:  py -X utf8 tests\\setup_test.py"""
import hashlib
import os
import re
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ["ORBITARY_DEMO"] = "1"                       # never the real data folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config, engine  # noqa: E402

tmp = tempfile.mkdtemp(prefix="secretary-test-")
config.SETTINGS_FILE, config.AI = os.path.join(tmp, "settings.json"), os.path.join(tmp, "ai")
config.LLAMA_DIR, config.LLAMA_EXE = os.path.join(tmp, "ai", "model"), os.path.join(tmp, "ai", "llama", "Orbitary Engine.exe")
from app import download, setup  # noqa: E402

bad = 0


def check(name, ok, info=""):
    global bad
    bad += not ok
    print(("PASS " if ok else "FAIL ") + name, info)


card = lambda gb, used=500: {"index": 1, "name": f"Test {gb} GB", "total": gb * 1024, "free": gb * 1024 - used, "driver": "570.10"}

# ---- settings per PC
for gb in (6, 8, 12, 16):
    p = engine.plan("full", card(gb))
    check(f"{gb} GB: cache + everything else fits", 0 <= p["cache"] + engine.WORK_MIB + (engine.MTP_MIB if p["mtp"] else 0) <= card(gb)["free"], p)
    steps = [engine.plan("full", card(gb), s)["cache"] for s in range(engine.LAST_STEP + 1)]
    check(f"{gb} GB: the last step-down uses no cache", steps[-1] == 0, steps)
check("busy card: no negative cache", engine.plan("full", card(6, 4000))["cache"] == 0)
check("16 GB PC with a 6 GB card gets Full", engine.recommend(card(6), 15.9) == "full")
check("8 GB PC gets Light", engine.recommend(card(8), 7.9) == "light")
check("4 GB card gets Light", engine.recommend(card(4), 31.8) == "light")
GPUS = engine.gpus
engine.gpus, engine.chosen = (lambda: [card(6)]), (lambda: "full")
a = engine.args()
for step in range(engine.LAST_STEP + 1):
    p = engine.plan("full", card(4, 100), step)
    check(f"4 GB card, step {step}: fits", p["cache"] + (0 if p.get("cpu") else 2700) <= card(4, 100)["free"], p)
check("4 GB card: gets a cache first, then what 5.0 used, then the processor", (engine.plan("full", card(4, 100))["cache"] >= 500,
      engine.plan("full", card(4, 100), 1), engine.plan("full", card(4, 100), engine.LAST_STEP).get("cpu")) ==
      (True, {"ctx": config.CTX, "ub": 512, "mtp": False, "cache": 0}, True))
check("4 GB card with 32 GB RAM: Full is allowed, with a note", "slower" in engine.warning("full", card(4), 31.7))
check("4 GB card with 16 GB RAM: warned", "Light is the safe choice" in engine.warning("full", card(4), 15.8))
check("6 GB card with 16 GB RAM: no warning", engine.warning("full", card(6), 15.8) == "" and engine.warning("light", card(6), 15.8) == "")
check("only the chosen card is visible", engine.ENV["CUDA_VISIBLE_DEVICES"] == "1" and a[a.index("-dev") + 1] == "CUDA0")
n = 0
while engine.step_down():
    n += 1
check("step_down stops by itself", n == engine.LAST_STEP)

# ---- small cards, no NVIDIA card, a driver that doesn't answer
config.save_setting("engine_step", 0)
real = engine.gpus, engine._smi, engine.windows_cards
engine.gpus = lambda: [{**card(4, 100), "index": 0, "name": "T500"}]
a = engine.args()
check("T500: runs on the NVIDIA card", engine.ENV["CUDA_VISIBLE_DEVICES"] == "0" and a[a.index("-dev") + 1] == "CUDA0" and "T500, 4 GB" in engine.NOW["on"], engine.NOW["on"])
engine.gpus = lambda: []
a = engine.args()
check("no NVIDIA card: the processor, not a card that isn't there", a[a.index("-dev") + 1] == "none" and engine.NOW["on"] == "the processor")
engine.windows_cards = lambda: [{"name": "Intel(R) Iris(R) Xe Graphics", "driver": "32.0.101.5445", "mib": 128}]
check("no NVIDIA card: gets the other engine", [f["name"] for f in engine.engine_files()] == ["llama-b13146-bin-win-vulkan-x64.zip"])
check("no NVIDIA card: warned before Full", "NVIDIA" in engine.warning("full", None, 31.7))
engine.gpus, engine._smi = real[0] if real[0].__name__ == "gpus" else GPUS, lambda: None
engine.windows_cards = lambda: [{"name": "Intel(R) Iris(R) Xe Graphics", "driver": "32.0.101.5445", "mib": 128},
                                {"name": "NVIDIA T500", "driver": "32.0.15.9595", "mib": 4096}]
g = GPUS()
check("driver tool doesn't answer: Windows still finds the NVIDIA card", [(c["name"], c["driver"], c["total"], c["guess"]) for c in g] == [("T500", "595.95", 4096, True)], g)
check("and NVIDIA's engine is still the one downloaded", engine.engine_files() is engine.ENGINE_FILES)
engine._seen = None
setup._seen["pc"] = None
drv = next(c for c in setup.pc()["checks"] if c["name"] == "NVIDIA driver")
check("and Setup says the driver isn't answering", not drv["ok"] and "isn't answering" in drv["text"], drv)
engine.gpus, engine._smi, engine.windows_cards = (lambda: [card(6)]), real[1], real[2]
setup._seen["pc"] = None

# ---- two cards
val = lambda a, o: a[a.index(o) + 1]
two = lambda *gb: [{**card(g), "index": i, "name": f"Card {i}"} for i, g in enumerate(gb)]
config.save_setting("engine_step", 0)
engine.gpus = lambda: two(6, 6)
a = engine.args()
check("two 6 GB cards: the measured settings", (val(a, "-dev"), val(a, "-ts"), val(a, "--moe-cache-mib"), val(a, "-c"), val(a, "-ub"), val(a, "--spec-type"))
      == ("CUDA0,CUDA1", "13,7", "4600", "65536", "1024", "draft-mtp") and engine.ENV["CUDA_VISIBLE_DEVICES"] == "0,1" and engine.NOW["ctx"] == 65536)
engine.step_down()
a = engine.args()
check("two cards that don't load: falls back to one", val(a, "-dev") == "CUDA0" and "-ts" not in a and engine.ENV["CUDA_VISIBLE_DEVICES"] == "0"
      and int(val(a, "--moe-cache-mib")) == engine.plan("full", card(6))["cache"] and engine.NOW["ctx"] == config.CTX)
n = 1
while engine.step_down():
    n += 1
check("two cards: every one-card step is still tried", n == engine.LAST_STEP + 1 and val(engine.args(), "--moe-cache-mib") == "0")
config.save_setting("engine_step", 0)
engine.gpus = lambda: two(6, 8)
check("two different cards: the bigger one first", (engine.args(), engine.ENV["CUDA_VISIBLE_DEVICES"])[1] == "1,0")
engine.gpus = lambda: two(4, 6)
engine.NOW["on"] = ""
check("a second card that's too small is left out", "-ts" not in engine.args() and engine.ENV["CUDA_VISIBLE_DEVICES"] == "1")
engine.gpus = lambda: two(6, 16)
check("one big card is used alone", "-ts" not in engine.args() and engine.ENV["CUDA_VISIBLE_DEVICES"] == "1")
engine.chosen = lambda: "light"
engine.gpus = lambda: two(6, 6)
check("Light uses one card", "-ts" not in engine.args() and engine.ENV["CUDA_VISIBLE_DEVICES"] == "0")

# ---- Microsoft's C++ files
beside = os.path.dirname(config.LLAMA_EXE)
os.makedirs(beside, exist_ok=True)
fake = os.path.join(tmp, "vc")
os.makedirs(fake)
for name in engine.RUNTIME:
    with open(os.path.join(fake, name), "wb") as f:
        f.write(b"dll")


class Part(str):
    def locate(self):
        return os.path.join(fake, os.path.basename(self))


real_files, real_root = engine.importlib.metadata.files, os.environ["SystemRoot"]
engine.importlib.metadata.files = lambda n: [Part("../../" + x) for x in engine.RUNTIME]
os.environ["SystemRoot"] = tmp                            # a PC without them
engine.add_runtime()
os.environ["SystemRoot"], engine.importlib.metadata.files = real_root, real_files
check("missing C++ files are put beside the engine", all(os.path.isfile(os.path.join(beside, x)) for x in engine.RUNTIME))
for name in engine.RUNTIME:
    os.remove(os.path.join(beside, name))
engine.chosen = lambda: "full"
if len(sys.argv) > 1:                                     # optional: a saved "llama-server --help", to check every option exists
    text = open(sys.argv[1], encoding="utf-8", errors="replace").read()
    for key in ("full", "light"):
        engine.chosen = lambda k=key: k
        config.save_setting("engine_step", 0)
        engine.gpus = lambda k=key: two(6, 6) if k == "full" else [card(8)]
        missing = [x for x in engine.args() if re.match(r"--?[a-z]", x) and not re.search(r"(^|[\s,])" + re.escape(x) + r"([\s,]|$)", text, re.M)]
        check(f"{key}: llama-server knows every option", not missing, missing)

# ---- downloads: resume, checksum, unpack
os.makedirs(os.path.join(tmp, "www"))
data = os.urandom(3_000_000)
zp = os.path.join(tmp, "www", "e.zip")
with zipfile.ZipFile(zp, "w") as z:
    z.writestr("build/llama-server.exe", b"exe")
    z.writestr("../../evil.dll", b"dll")
    z.writestr("notes.txt", b"no")
www = {"/a.bin": data, "/e.zip": open(zp, "rb").read()}
ranges = []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        d, r = www[self.path], self.headers.get("Range")
        m = re.match(r"bytes=(\d+)-(\d*)", r) if r else None
        start, end = (int(m.group(1)), int(m.group(2) or len(d) - 1)) if m else (0, len(d) - 1)
        with count:
            ranges.append(start)
            n = len(ranges)
        if trouble.get("down"):
            self.send_response(503)
            self.send_header("Content-Length", "0")
            return self.end_headers()
        self.send_response(206 if r else 200)
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        body = d[start:end + 1]
        if trouble.get("cut") and n % 3 == 0:              # every third connection breaks halfway
            self.wfile.write(body[:len(body) // 2])
            return self.connection.close()
        if trouble.get("slow") == n:                       # one connection crawls until it's opened again
            for i in range(0, len(body), 2000):
                self.wfile.write(body[i:i + 2000])
                time.sleep(0.05)
            return
        for i in range(0, len(body), 1 << 16):
            self.wfile.write(body[i:i + (1 << 16)])
            if trouble.get("pace"):
                time.sleep(trouble["pace"])


count, trouble = threading.Lock(), {}
srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
srv.handle_error = lambda *a: None
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"
f = lambda name, path, sha=None: {"name": name, "url": f"{base}/{name}", "size": len(www["/" + name]), "path": path,
                                  "sha": sha or hashlib.sha256(www["/" + name]).hexdigest()}
x = f("a.bin", os.path.join(tmp, "a.bin"))
open(x["path"] + ".part", "wb").write(data[:1_000_000])
setup.fetch(x)
check("carries on where version 5.0 stopped", ranges == [1_000_000] and open(x["path"], "rb").read() == data)

# ---- several connections at once
download.BLOCK, big = 1 << 20, os.urandom(12_345_678)
www["/big.bin"] = big
clean = lambda p: not os.path.exists(p + ".part") and not os.path.exists(p + ".part.json")
z = f("big.bin", os.path.join(tmp, "big1.bin"))
ranges.clear()
setup.fetch(z)
check("pieces arrive complete and in place", open(z["path"], "rb").read() == big and len(ranges) == 12 and clean(z["path"]))
z = f("big.bin", os.path.join(tmp, "big2.bin"))
trouble["cut"] = True
setup.fetch(z)
trouble.clear()
check("connections that break are picked up again", open(z["path"], "rb").read() == big)
z = f("big.bin", os.path.join(tmp, "big3.bin"))
trouble["pace"] = 0.05
t = threading.Thread(target=lambda: [paused.append(1) for _ in [0] if not_done(z)])
paused = []


def not_done(z):
    try:
        setup.fetch(z)
    except setup.Paused:
        return True


t.start()
time.sleep(0.45)
setup._stop.set()
t.join(10)
setup._stop.clear()
trouble.clear()
kept = download.got(z["path"], z["size"])
ranges.clear()
setup.fetch(z)
check("pause keeps what arrived, and it carries on", paused == [1] and 0 < kept < len(big) and open(z["path"], "rb").read() == big, f"kept {kept / 1e6:.1f} MB")
z = f("big.bin", os.path.join(tmp, "big4.bin"))
download.WINDOW, ranges[:], trouble["slow"], trouble["pace"] = 0.4, [], 8, 0.04
t0 = time.time()
setup.fetch(z)
trouble.clear()
download.WINDOW = 15
check("a connection that crawls is opened again", open(z["path"], "rb").read() == big and time.time() - t0 < 12, f"{time.time() - t0:.1f} s, alone it needs 26 s")
z = f("big.bin", os.path.join(tmp, "big5.bin"))
trouble["down"] = True
threading.Timer(3, trouble.clear).start()
notes = []
download.fetch(z["url"], z["size"], z["path"], setup._stop, lambda d, s, n: notes.append(n))
check("the website is down for a while: it waits and goes on", open(z["path"] + ".part", "rb").read() == big)
download.GIVE_UP = 1
trouble["down"] = True
try:
    download.fetch(z["url"], z["size"], os.path.join(tmp, "big6.bin"), setup._stop)
    check("gives up in the end, with the reason", False)
except download.Failed as e:
    check("gives up in the end, with the reason", "error 503" in str(e), e)
trouble.clear()
download.GIVE_UP, download.BLOCK = 3600, 64 << 20
import ssl  # noqa: E402
import urllib.error  # noqa: E402
check("a certificate problem is named", "certificate" in download.why(urllib.error.URLError(ssl.SSLCertVerificationError("x"))))
y = f("a.bin", os.path.join(tmp, "b.bin"), "0" * 64)
try:
    setup.fetch(y)
    check("wrong checksum is refused", False)
except RuntimeError:
    check("wrong checksum is refused", not os.path.exists(y["path"]) and not os.path.exists(y["path"] + ".part"))
engine.ENGINE_FILES = [f("e.zip", "")]
engine.gpus = lambda: [card(6)]
engine.MODELS["light"]["files"] = [f("a.bin", os.path.join(config.LLAMA_DIR, "light", "a.bin"))]
used = []
setup.use = used.append
setup._run("light", False)
llama = os.path.dirname(config.LLAMA_EXE)
check("full run: downloads, unpacks, starts", setup.STATE["status"] == "done" and used == ["light"] and engine.has_engine() and engine.has_model("light"), setup.STATE["error"])
check("zip can't write outside its folder", sorted(os.listdir(llama)) == ["Orbitary Engine.exe", "evil.dll", "llama-server.exe"])
check("a finished download isn't started again", not config.settings().get("download"))

# ---- Orbitary closes in the middle of a download and starts again
config.DEMO = False
started = []
setup.download = lambda m, v=False: started.append((m, v))
config.save_setting("download", {"model": "full", "vision": True, "paused": False})
setup.carry_on()
check("a running download carries on by itself", started == [("full", True)])
config.save_setting("download", {"model": "full", "vision": True, "paused": True})
setup.carry_on()
check("a paused one stays paused, with its progress", len(started) == 1 and setup.STATE["status"] == "paused" and setup.STATE["total"] > 0)
config.DEMO = True

# ---- updates
from app import update  # noqa: E402


def pack(files):
    p = os.path.join(tmp, "u.zip")
    with zipfile.ZipFile(p, "w") as z:
        for n, t in files.items():
            z.writestr(n, t)
    return p


ok_files = {"Orbitary.pyw": "x = 1", "app/config.py": 'VERSION = "9.1"', "app/apply_update.py": "", "requirements.txt": ""}
new = os.path.join(tmp, "new")
check("a good update is accepted", len(update.unpack(pack(ok_files), new, "9.1")) == 4)
for what, extra, version in (("your data", {"data/settings.json": "{}"}, "9.1"), ("the AI", {"AI/model/x": ""}, "9.1"), ("other folders", {"../evil.py": ""}, "9.1"),
                             ("a drive", {"C:/evil.py": ""}, "9.1"), ("broken code", {"app/x.py": "def ("}, "9.1"), ("a wrong version", {}, "9.2")):
    try:
        update.unpack(pack({**ok_files, **extra}), new, version)
        check(f"an update with {what} is refused", False)
    except (RuntimeError, SyntaxError):
        check(f"an update with {what} is refused", True)
check("5.10 is newer than 5.9", update.number("5.10") > update.number("v5.9") and update.number("5.1.1") > update.number("5.1"))
try:
    setup.telegram_token("nonsense")
    check("bad Telegram token is refused", False)
except ValueError:
    check("bad Telegram token is refused", True)
print("\nAll good." if not bad else f"\n{bad} failed.")
sys.exit(bool(bad))
