"""Paths and settings for the Secretary app. Secrets never live here (see data\\settings.json, which is not code)."""
import json
import os
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # ...\SecretaryApp
DATA = os.path.join(ROOT, "data")
LOGS = os.path.join(ROOT, "logs")
UI = os.path.join(ROOT, "app", "ui")
DB_FILE = os.path.join(DATA, "secretary.db")
SETTINGS_FILE = os.path.join(DATA, "settings.json")
os.makedirs(DATA, exist_ok=True)
os.makedirs(LOGS, exist_ok=True)

HOST, PORT = "127.0.0.1", 8095
APP_URL = f"http://{HOST}:{PORT}"

# ---- Qwen4 (llama.cpp): the program is in ai\llama, the model files in ai\model.
AI = os.path.join(ROOT, "ai")
# A renamed copy of llama-server.exe, so Task Manager shows "Secretary AI" (same program; it loads the DLLs beside it).
LLAMA_EXE = os.path.join(AI, "llama", "Secretary AI.exe")
LLAMA_DIR = os.path.join(AI, "model")
# Ora 2.6bpw (oracomputing/Qwen4-35B-A3B-Ora-GGUF, part 1 only), needs llama.cpp b13045+. 2026-12-10 A/B test vs the
# GSQ IQ3_XXS it replaced: ~30% faster on every Secretary job, same accuracy (ai\NOTES.md).
MODEL = os.path.join(LLAMA_DIR, "Qwen4-35B-A3B-Ora-2.6bpw-00001-of-00002.gguf")
NGRAM = os.path.join(LLAMA_DIR, "ngram", "Qwen4-35B-A3B-ngram-Q8_0.gguf")
# Image mode add-on (Screen Solve "Image mode"): lets Qwen4 look at screenshots. Only loaded while image mode is on.
MMPROJ = os.path.join(LLAMA_DIR, "vision", "mmproj-Qwen4-35B-A3B-BF16.gguf")
LLAMA_URL = "http://127.0.0.1:8081"
CTX = 65536
KVCACHE = os.path.join(DATA, "kvcache")      # Qwen4's already-read instructions, saved so a restart skips the ~70 s re-read
# Fastest setup found on this PC (see ai\NOTES.md): experts in RAM + GPU expert cache, 3 cache slots so side jobs
# don't evict the chat's cached instructions. 2026-12-17 test: RTX 2060 first with 65% of the layers, a smaller expert
# cache and MTP (guess 2 words ahead) did the same jobs in 28% less time. Old values: ai\backup-old-speed-settings-2026-12-17.
LLAMA_ARGS = [
    "-m", MODEL, "--host", "127.0.0.1", "--port", "8081", "-dev", "CUDA0,CUDA1",
    "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-c", str(CTX), "-np", "3", "-kvu", "-sps", "0.5", "-ctxcp", "8",
    # -ub 1024: 2026-12-07 test, reads prompts ~25% faster than 512; 2048 only fits by shrinking the expert cache,
    # which halves writing speed.
    "-ub", "1024", "--load-mode", "mmap", "--lazy-mode", "on", "--cache-ram", "0", "--jinja", "-t", "6", "-tb", "12",
    # -t 6 + --poll 100: 2026-12-07 test, writing a steady ~28 tok/s vs 19-27 with 12 threads (one thread per core;
    # threads spin instead of sleeping between tokens). -tb 12 stays for reading prompts.
    "--poll", "100",
    "--no-reasoning-preserve", "--metrics", "--ple", NGRAM, "--slot-save-path", KVCACHE,
    "-ngl", "99", "-ts", "13,7", "--n-cpu-moe", "40", "--fit", "off", "--moe-cache-mib", "4600",
    "--spec-type", "draft-mtp", "--spec-draft-n-max", "2", "--spec-draft-n-ubatch", "128",
]
# Image mode: the add-on runs on the CPU (--no-mmproj-offload). The GPUs are full, and giving it GPU room crashed
# (2026-12-07: out of memory on both cards even with the expert cache cut to 4.5 GB). On the CPU, writing speed
# stays the same as normal mode; only reading a screenshot is slower.

# Keeps the experts in RAM. Left to itself, the engine re-reads them from the SSD when free RAM is low (much slower).
LLAMA_ENV = {"LLAMA_MOE_CACHE_DIRECT_IO": "0"}


def llama_args(vision=False):
    """Text mode is exactly LLAMA_ARGS. Image mode adds the vision add-on, on the CPU."""
    if not vision:
        return [*LLAMA_ARGS, "--no-mmproj-auto"]
    return [*LLAMA_ARGS, "--mmproj", MMPROJ, "--no-mmproj-offload", "--image-max-tokens", "1536"]


def vision_ready():
    return os.path.isfile(MMPROJ)

LEVELS = ["off", "low", "high", "xhigh"]
LEVEL_NAMES = {"off": "Off", "low": "Low", "high": "High", "xhigh": "Extra high"}
LEVEL_HELP = {"off": "No thinking. Fastest replies; weakest at tricky questions.",
              "low": "A short think first. Recommended.",
              "high": "Thinks longer. Better at hard questions and planning; slower.",
              "xhigh": "Thinks as long as it needs. Best answers; can take a minute or more."}
THINK_HEADROOM = {"off": 0, "low": 1500, "high": 4000, "xhigh": 8000}

DEFAULTS = {"reasoning": "low", "image_mode": False, "tz_label": "Pacific", "home_airports": "not set (ask the user)"}


def settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            return {**DEFAULTS, **json.load(f)}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save_setting(key, value):
    s = settings()
    s[key] = value
    tmp = SETTINGS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2, ensure_ascii=False)
    os.replace(tmp, SETTINGS_FILE)


def now():
    """Local time of this PC (Windows' time zone)."""
    return datetime.now().astimezone()


def log(*parts):
    line = f"{now().strftime('%Y-%m-%d %H:%M:%S')} " + " ".join(str(p) for p in parts) + "\n"
    try:
        with open(os.path.join(LOGS, "app.log"), "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass
