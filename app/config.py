"""Paths and settings for Orbitary app. Secrets never live here (see data\\settings.json, which is not code)."""
import json
import os
import sys
import threading
import time
from datetime import datetime

VERSION = "5.1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO = "--demo" in sys.argv or os.environ.get("ORBITARY_DEMO") == "1"   # made-up data, nothing real (app/demo.py)
DATA = os.path.join(ROOT, "demo-data" if DEMO else "data")
LOGS = os.path.join(DATA, "logs") if DEMO else os.path.join(ROOT, "logs")
UI = os.path.join(ROOT, "app", "ui")
DB_FILE = os.path.join(DATA, "secretary.db")
SETTINGS_FILE = os.path.join(DATA, "settings.json")
os.makedirs(DATA, exist_ok=True)
os.makedirs(LOGS, exist_ok=True)

HOST, PORT = "127.0.0.1", 8196 if DEMO else 8195
APP_URL = f"http://{HOST}:{PORT}"
os.environ["ORBITARY_PORT"] = str(PORT)                    # for the popup helper

# ---- the AI (llama.cpp): the program is in ai\\llama, the model files in ai\\model. Setup downloads both.
AI = os.path.join(ROOT, "ai")
# A renamed copy of llama-server.exe, so Task Manager shows a clear name (same program; it loads the DLLs beside it).
LLAMA_EXE = os.path.join(AI, "llama", "Orbitary Engine.exe")
LLAMA_DIR = os.path.join(AI, "model")
LLAMA_PORT = 8181
LLAMA_URL = f"http://127.0.0.1:{LLAMA_PORT}"
CTX = 32768
KVCACHE = os.path.join(DATA, "kvcache")      # already-read instructions, saved so a restart skips reading them again


def vision_ready():
    from . import engine
    return engine.vision_ready()


LEVELS = ["off", "low", "high", "xhigh"]
LEVEL_NAMES = {"off": "Off", "low": "Low", "high": "High", "xhigh": "Extra high"}
LEVEL_HELP = {"off": "No thinking. Fastest replies. Fine for most things.",
              "low": "A short think first. Better at tricky questions, a bit slower.",
              "high": "Thinks longer. Better at hard questions and planning; slower.",
              "xhigh": "Thinks as long as it needs. Best answers; can take a minute or more."}
THINK_HEADROOM = {"off": 0, "low": 1500, "high": 4000, "xhigh": 8000}

DEFAULTS = {"reasoning": "off", "image_mode": False, "tz_label": time.tzname[time.daylight], "home_airports": "not set (ask the user)"}


def settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            return {**DEFAULTS, **json.load(f)}
    except (OSError, ValueError):
        return dict(DEFAULTS)


_saving = threading.Lock()


def save_setting(key, value):
    with _saving:                                          # the download and the AI both save things while they run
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
