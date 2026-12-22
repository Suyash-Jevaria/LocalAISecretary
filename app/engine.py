"""Which AI model runs, and with which settings, on a PC with ONE NVIDIA card of 6 GB or more.

Two choices, both picked in Setup:
  full   Qwen4 35B (2.6-bit). Most of it sits in normal RAM and the graphics card keeps the busiest parts. Needs 16 GB RAM.
  light  Qwen3.5 4B. Small and fits fully on the card. For PCs with less RAM or disk space.

The memory numbers below are estimates, worked out from measurements on a two-card PC. So there's a safety net: when the AI doesn't
load, or stops twice, step_down() asks for less graphics memory and it's tried again by itself."""
import csv
import ctypes
import io
import os
import subprocess

from . import config

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HF = "https://huggingface.co/{}/resolve/{}/{}"
ORA = ("oracomputing/Qwen4-35B-A3B-Ora-GGUF", "9ec7eff2ded6ad0ed4b62ed43c0de63f1065e07b")
SMALL = ("unsloth/Qwen3.5-4B-GGUF", "e87f176479d0855a907a41277aca2f8ee7a09523")
LLAMA = "https://github.com/ggml-org/llama.cpp/releases/download/b13146/"

# Every download: fixed version, exact size and SHA-256. A file that doesn't match is refused.
ENGINE_FILES = [
    {"name": "llama-b13146-bin-win-cuda-12.4-x64.zip", "url": LLAMA + "llama-b13146-bin-win-cuda-12.4-x64.zip", "size": 377601578,
     "sha": "e37933603b409a1e0d92e13ae335a8e06986300c72e930d7571174141dff4ca0"},
    {"name": "cudart-llama-bin-win-cuda-12.4-x64.zip", "url": LLAMA + "cudart-llama-bin-win-cuda-12.4-x64.zip", "size": 391443627,
     "sha": "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6"},
]


def _hf(repo, name, size, sha, folder):
    return {"name": name, "url": HF.format(*repo, name), "size": size, "sha": sha, "path": os.path.join(config.LLAMA_DIR, folder, name)}


MODELS = {
    "full": {
        "title": "Full", "model": "Qwen4 35B (2.6-bit, by Ora Computing)", "license": "Apache 2.0",
        "about": "Best answers. For PCs with 16 GB of RAM or more.", "ram_gb": 15, "vram_mib": 5500,
        "files": [_hf(ORA, "Qwen4-35B-A3B-Ora-2.6bpw-00001-of-00002.gguf", 11868602656,
                      "76d60580d7a213024e579e729b12a2d9405ed359b08aa3073ef8094617738558", "full"),
                  _hf(ORA, "Qwen4-35B-A3B-Ora-2.6bpw-00002-of-00002.gguf", 11520258240,
                      "419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4", "full")],
        "vision": _hf(ORA, "mmproj-Qwen4-35B-A3B-BF16.gguf", 902822144,
                      "db3ccef727493272bd338ca87a3e186caaf5fe442118de1c561f7e07ac15a70e", "vision")},
    "light": {
        "title": "Light", "model": "Qwen3.5 4B (4-bit, by Unsloth)", "license": "Apache 2.0",
        "about": "Small and quick to download, for PCs with 8 GB of RAM. Makes more mistakes, so read its cards before you approve them.", "ram_gb": 7, "vram_mib": 3800,
        "files": [_hf(SMALL, "Qwen3.5-4B-Q4_K_M.gguf", 2740937888,
                      "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4", "light")],
        "vision": None},
}


# ---------------------------------------------------------------- what this PC has
def gpus():
    """[{index, name, total, free (MiB), driver}] from the NVIDIA driver, or [] without one."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=index,name,memory.total,memory.free,driver_version", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return []
    out = []
    for row in csv.reader(io.StringIO(r.stdout if r.returncode == 0 else "")):
        try:
            i, name, total, free, drv = [x.strip() for x in row]
            out.append({"index": int(i), "name": name.replace("NVIDIA ", ""), "total": int(total), "free": int(free), "driver": drv})
        except ValueError:
            continue
    return out


def gpu():
    """The one card that's used: the biggest."""
    return max(gpus(), key=lambda g: (g["total"], -g["index"]), default=None)


def ram_gb():
    class Mem(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("total", "avail", "ptotal", "pavail", "vtotal", "vavail", "xavail")]
    m = Mem()
    m.size = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.total / 2**30


def recommend(card, ram):
    m = MODELS["full"]
    return "full" if card and card["total"] >= m["vram_mib"] and ram >= m["ram_gb"] else "light"


# ---------------------------------------------------------------- what's installed / chosen
def _have(f):
    try:
        return os.path.getsize(f["path"]) == f["size"]
    except OSError:
        return False


def has_engine():
    return os.path.isfile(config.LLAMA_EXE)


def has_model(key):
    return key in MODELS and all(_have(f) for f in MODELS[key]["files"])


def chosen():
    """The model in use: the one picked in Setup, or whichever is downloaded."""
    k = config.settings().get("model")
    return k if has_model(k) else next((m for m in MODELS if has_model(m)), None)


def installed():
    return has_engine() and chosen() is not None


def vision_ready():
    v = (MODELS.get(chosen()) or {}).get("vision")
    return bool(v) and _have(v)


# ---------------------------------------------------------------- settings for this PC
ENV = {"CUDA_DEVICE_ORDER": "PCI_BUS_ID",               # same card numbers as nvidia-smi
       "LLAMA_MOE_CACHE_DIRECT_IO": "0"}                # keep the model's experts in RAM instead of re-reading the disk
LAST_STEP = 4
WORK_MIB, MARGIN_MIB, MTP_MIB = 3500, 350, 500          # what the full model needs besides its cache, spare room, word guessing


def plan(key, card, step=0):
    """The numbers that depend on the PC. step: 0 = normal, each one up asks for less graphics memory."""
    total, free = (card["total"], card["free"]) if card else (0, 0)
    ctx, ub = (config.CTX, 512) if step < 3 else (24576, 256)
    if key == "light":
        return {"ctx": ctx, "ub": ub, "target": 600 + 500 * step}
    mtp = total >= 7500 and step == 0
    cache = free - WORK_MIB - MARGIN_MIB - (MTP_MIB if mtp else 0) - 600 * step
    cache = 0 if step >= LAST_STEP or cache < 300 else min(cache, 10000)
    return {"ctx": ctx, "ub": ub, "mtp": mtp, "cache": cache // 50 * 50}


def args(vision=False):
    """The full command line for llama-server on this PC."""
    key, card = chosen(), gpu()
    p = plan(key, card, int(config.settings().get("engine_step") or 0))
    if card:
        ENV["CUDA_VISIBLE_DEVICES"] = str(card["index"])                # only this card, even when there are two
    config.log("engine:", key, "on", card["name"] if card else "no NVIDIA card", p)
    cores = max(2, (os.cpu_count() or 4) // 2)
    a = ["-m", MODELS[key]["files"][0]["path"], "--host", "127.0.0.1", "--port", str(config.LLAMA_PORT),
         "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-c", str(p["ctx"]), "-np", "3", "-kvu", "-sps", "0.5", "-ctxcp", "8",
         "-ub", str(p["ub"]), "--cache-ram", "0", "--jinja", "-t", str(cores), "-tb", str(cores * 2), "--metrics",
         "--no-reasoning-preserve", "--slot-save-path", config.KVCACHE]
    if key == "light":
        a += ["--fit", "on", "--fit-target", str(p["target"])]          # llama.cpp works out how much fits
    else:
        # The experts stay in RAM with a cache of the busiest ones on the card. Part 2 of the model is read from disk as needed.
        a += ["-dev", "CUDA0", "-ngl", "99", "--n-cpu-moe", "40", "--fit", "off", "--moe-cache-mib", str(p["cache"]),
              "--load-mode", "mmap", "--lazy-mode", "on", "--poll", "100"]
        if p["mtp"]:
            a += ["--spec-type", "draft-mtp", "--spec-draft-n-max", "2", "--spec-draft-n-ubatch", "128"]
    if vision and vision_ready():
        return a + ["--mmproj", MODELS[key]["vision"]["path"], "--no-mmproj-offload", "--image-max-tokens", "1536"]
    return a + ["--no-mmproj-auto"]


def step_down():
    """Ask for less graphics memory from now on. False when there's nothing left to give up."""
    n = int(config.settings().get("engine_step") or 0)
    if n >= LAST_STEP:
        return False
    config.save_setting("engine_step", n + 1)
    return True


def request_extras(level):
    """The small model only knows thinking on or off, not how much."""
    return {"chat_template_kwargs": {"enable_thinking": level != "off"}} if chosen() == "light" else {}
