"""Checks the engine settings and the downloader with made-up graphics cards and tiny files from this PC. No AI, no internet.
Run:  py -X utf8 tests\\setup_test.py"""
import hashlib
import os
import re
import sys
import tempfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ["ORBITARY_DEMO"] = "1"                       # never the real data folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config, engine  # noqa: E402

tmp = tempfile.mkdtemp(prefix="secretary-test-")
config.SETTINGS_FILE, config.AI = os.path.join(tmp, "settings.json"), os.path.join(tmp, "ai")
config.LLAMA_DIR, config.LLAMA_EXE = os.path.join(tmp, "ai", "model"), os.path.join(tmp, "ai", "llama", "Orbitary Engine.exe")
from app import setup  # noqa: E402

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
engine.gpu, engine.chosen = (lambda: card(6)), (lambda: "full")
a = engine.args()
check("only the chosen card is visible", engine.ENV["CUDA_VISIBLE_DEVICES"] == "1" and a[a.index("-dev") + 1] == "CUDA0")
n = 0
while engine.step_down():
    n += 1
check("step_down stops by itself", n == engine.LAST_STEP)
if len(sys.argv) > 1:                                     # optional: a saved "llama-server --help", to check every option exists
    text = open(sys.argv[1], encoding="utf-8", errors="replace").read()
    for key in ("full", "light"):
        engine.chosen = lambda k=key: k
        config.save_setting("engine_step", 0)
        engine.gpu = lambda: card(8)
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
        start = int(re.match(r"bytes=(\d+)-", r).group(1)) if r else 0
        ranges.append(start)
        self.send_response(206 if r else 200)
        self.send_header("Content-Length", str(len(d) - start))
        self.end_headers()
        self.wfile.write(d[start:])


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"
f = lambda name, path, sha=None: {"name": name, "url": f"{base}/{name}", "size": len(www["/" + name]), "path": path,
                                  "sha": sha or hashlib.sha256(www["/" + name]).hexdigest()}
x = f("a.bin", os.path.join(tmp, "a.bin"))
open(x["path"] + ".part", "wb").write(data[:1_000_000])
setup.fetch(x)
check("carries on where it stopped", ranges == [1_000_000] and open(x["path"], "rb").read() == data)
y = f("a.bin", os.path.join(tmp, "b.bin"), "0" * 64)
try:
    setup.fetch(y)
    check("wrong checksum is refused", False)
except RuntimeError:
    check("wrong checksum is refused", not os.path.exists(y["path"]) and not os.path.exists(y["path"] + ".part"))
engine.ENGINE_FILES = [f("e.zip", "")]
engine.MODELS["light"]["files"] = [f("a.bin", os.path.join(config.LLAMA_DIR, "light", "a.bin"))]
used = []
setup.use = used.append
setup._run("light", False)
llama = os.path.dirname(config.LLAMA_EXE)
check("full run: downloads, unpacks, starts", setup.STATE["status"] == "done" and used == ["light"] and engine.has_engine() and engine.has_model("light"), setup.STATE["error"])
check("zip can't write outside its folder", sorted(os.listdir(llama)) == ["Orbitary Engine.exe", "evil.dll", "llama-server.exe"])
try:
    setup.telegram_token("nonsense")
    check("bad Telegram token is refused", False)
except ValueError:
    check("bad Telegram token is refused", True)
print("\nAll good." if not bad else f"\n{bad} failed.")
sys.exit(bool(bad))
