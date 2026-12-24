"""Which AI model runs, and with which settings: two NVIDIA cards, one, a small one (under 6 GB), or none at all.

Two choices, both picked in Setup:
  full   Qwen4 35B (2.6-bit). Most of it sits in normal RAM and the graphics card keeps the busiest parts. Needs 16 GB RAM.
  light  Qwen3.5 4B. Small and fits fully on the card. For PCs with less RAM or disk space.

Two cards share the Full model with the settings measured on the PC it was built on (TWO below). The one-card numbers are worked out
from those measurements. There's a safety net for both: when the AI doesn't load, or stops twice, step_down() goes from two cards to
one, then asks for less graphics memory each time, and it's tried again by itself.

Small cards (plan_small) and PCs without an NVIDIA card (plan_other) have their own settings. They never change the ones above."""
import csv
import ctypes
import importlib.metadata
import io
import json
import os
import re
import shutil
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
# For PCs without an NVIDIA card: the same version for Intel and AMD graphics. It also runs on the processor alone.
OTHER_FILES = [
    {"name": "llama-b13146-bin-win-vulkan-x64.zip", "url": LLAMA + "llama-b13146-bin-win-vulkan-x64.zip", "size": 38788427,
     "sha": "58b409381586c749e74fca92e13223056a1723180e15600c27fc421a69b32257"},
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
def _smi():
    """The NVIDIA driver's own answer. Its tool isn't always on the PATH, so the usual folders are tried too."""
    folders = ["", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32"),
               os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "NVIDIA Corporation", "NVSMI")]
    for d in folders:
        try:
            r = subprocess.run([os.path.join(d, "nvidia-smi"), "--query-gpu=index,name,memory.total,memory.free,driver_version",
                                "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0:
            return r
    return None


def gpus():
    """[{index, name, total, free (MiB), driver}] from the NVIDIA driver, or from Windows when the driver doesn't answer.
    [] without an NVIDIA card. "guess" marks what came from Windows."""
    r = _smi()
    if r is None:
        return _nvidia_from_windows()
    out = []
    for row in csv.reader(io.StringIO(r.stdout)):
        try:
            i, name, total, free, drv = [x.strip() for x in row]
            out.append({"index": int(i), "name": name.replace("NVIDIA ", ""), "total": int(total), "free": int(free), "driver": drv})
        except ValueError:
            continue
    return out


_windows = {"cards": None}


def windows_cards():
    """[{name, driver, mib}] for every graphics chip Windows has right now, Intel and AMD too. Asked once, it takes a second."""
    if _windows["cards"] is None:
        ps = ("$m=@{}; Get-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Class\\{4d36e968-e325-11ce-bfc1-08002be10318}\\0*' "
              "-ErrorAction SilentlyContinue | % { if ($_.'HardwareInformation.qwMemorySize') { $m[$_.DriverDesc]=$_.'HardwareInformation.qwMemorySize' } }; "
              "ConvertTo-Json -Compress @(Get-CimInstance Win32_VideoController | ? { $_.PNPDeviceID -like 'PCI*' } | % { "
              "@{name=$_.Name; driver=$_.DriverVersion; bytes=[int64]$(if ($m[$_.Name]) { $m[$_.Name] } else { $_.AdapterRAM })} })").replace("\\\\", "\\")
        cards = []
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True, timeout=30,
                               creationflags=NO_WINDOW)
            got = json.loads(r.stdout or "[]")
            for c in got if isinstance(got, list) else [got]:
                cards.append({"name": str(c.get("name") or "").strip(), "driver": str(c.get("driver") or ""), "mib": int(c.get("bytes") or 0) >> 20})
        except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError, TypeError) as e:
            config.log("engine: Windows didn't list its graphics cards:", type(e).__name__)
        _windows["cards"] = cards
    return _windows["cards"]


def _nvidia_from_windows():
    """The NVIDIA cards Windows knows about, for when the driver's own tool doesn't answer. Careful guesses, never more."""
    out = []
    for c in windows_cards():
        if "NVIDIA" not in c["name"].upper() or c["mib"] < 1000:
            continue
        digits = re.sub(r"\D", "", c["driver"])[-5:]                  # Windows says 32.0.15.9595, NVIDIA calls that 595.95
        out.append({"index": len(out), "name": c["name"].replace("NVIDIA ", ""), "total": c["mib"], "free": max(0, c["mib"] - 700),
                    "driver": f"{digits[:3]}.{digits[3:]}" if len(digits) == 5 else "0", "guess": True})
    return out


def other_card():
    """The name of the Intel or AMD graphics chip, or ""."""
    return next((c["name"] for c in windows_cards() if re.search(r"intel|amd|radeon|arc", c["name"], re.I)), "")


def gpu():
    """The card that's used when it's only one: the biggest."""
    return max(gpus(), key=lambda g: (g["total"], -g["index"]), default=None)


def pair():
    """The two cards that share the Full model, biggest first, or []. One card with lots of memory does better alone."""
    two = sorted(gpus(), key=lambda g: (-g["total"], g["index"]))[:2]
    if len(two) < 2 or two[1]["total"] < MODELS["full"]["vram_mib"]:
        return []
    alone = two[0]["total"] - WORK_MIB - MARGIN_MIB - MTP_MIB
    return [] if alone > TWO["cache"] else two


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


SMALL_RAM = 23                     # GB of RAM Full needs beside a small card or none: 19 of 32 GB was in use on a 4 GB laptop


def warning(key, card, ram):
    """What to know before downloading this model on this PC, or ""."""
    if key == "light":
        return "" if card else "There's no NVIDIA card here, so answers will be slow."
    if ram < (MODELS["full"]["ram_gb"] if card and card["total"] >= SMALL_MIB else SMALL_RAM):
        return f"This PC has {ram:.0f} GB of RAM. Full will probably not run well here. Light is the safe choice."
    if not card:
        return "There's no NVIDIA card here. Full can run on the processor, but slowly. Light is quicker."
    if card["total"] < 3500:
        return f"Your {card['name']} is too small to help much, so Full will be slow. Light is quicker."
    if card["total"] < SMALL_MIB:
        return f"Full runs on your {card['name']}, but slower than on a 6 GB card. Light is quicker."
    return ""


def engine_files():
    """The llama.cpp files this PC needs: NVIDIA's version when there's an NVIDIA card, else the one for Intel, AMD and processors."""
    return ENGINE_FILES if gpu() else OTHER_FILES


def engine_kind():
    """What's in ai\\llama: "cuda" (NVIDIA), "vulkan" (Intel, AMD) or "" (nothing yet)."""
    d = os.path.dirname(config.LLAMA_EXE)
    if not has_engine():
        return ""
    return "vulkan" if os.path.isfile(os.path.join(d, "ggml-vulkan.dll")) and not os.path.isfile(os.path.join(d, "ggml-cuda.dll")) else "cuda"


def wrong_engine():
    """True when this PC got an NVIDIA card after Orbitary downloaded the other version."""
    return engine_kind() == "vulkan" and bool(gpu())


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
# Two 6 GB cards, measured: 13 parts of the layers on the first card and 7 on the second. The cache is the total for both.
TWO = {"ctx": 65536, "ub": 1024, "mtp": True, "cache": 4600, "split": "13,7"}
NOW = {"ctx": config.CTX, "on": ""}                      # how much the running AI can remember at once, and what it runs on
SMALL_MIB = 5500                                         # cards below this get plan_small()
SMALL = {"work": 3000, "margin": 200}                    # measured without a cache: 2,603 MiB on an RTX 2060, up to 3.0 GB on a 4 GB T500
CPU = {"ctx": 24576, "ub": 512, "mtp": False, "cache": 0, "cpu": True}


def plan(key, card, step=0):
    """The numbers that depend on the PC. step: 0 = normal, each one up asks for less graphics memory."""
    total, free = (card["total"], card["free"]) if card else (0, 0)
    if key == "full" and total < SMALL_MIB:
        return plan_small(card, step) if card else plan_other(step)
    ctx, ub = (config.CTX, 512) if step < 3 else (24576, 256)
    if key == "light":
        return {"ctx": ctx, "ub": ub, "target": 600 + 500 * step}
    mtp = total >= 7500 and step == 0
    cache = free - WORK_MIB - MARGIN_MIB - (MTP_MIB if mtp else 0) - 600 * step
    cache = 0 if step >= LAST_STEP or cache < 300 else min(cache, 10000)
    return {"ctx": ctx, "ub": ub, "mtp": mtp, "cache": cache // 50 * 50}


def plan_small(card, step):
    """Full on a card under 6 GB. SMALL holds what was measured. step 1 is what version 5.0 used; the last step is the processor alone."""
    base = {"ctx": config.CTX, "ub": 512, "mtp": False, "cache": 0}
    want = config.settings().get("small_card") or ""       # what the speed test found fastest on this PC
    room = card["free"] - SMALL["work"] - SMALL["margin"]
    if step == 0:
        if want == "mtp":
            return {**base, "mtp": True}
        if want == "shared":                               # on purpose more than fits: the driver puts the rest in normal RAM
            return {**base, "cache": 3000}
        if want == "plain" or room < 300:
            return base
        return {**base, "cache": min(room, 2500) // 50 * 50}
    return {1: base, 2: {**base, "ctx": 24576, "ub": 256}, 3: {**base, "ctx": 16384, "ub": 128}}.get(step, dict(CPU))


def plan_other(step):
    """No NVIDIA card: the Intel or AMD chip first, then the processor alone."""
    return {**CPU, "cpu": step > 0}


def other_device():
    """How llama.cpp calls the Intel or AMD chip here ("Vulkan0"), or "" when it can't use one."""
    if engine_kind() != "vulkan":
        return ""
    try:
        r = subprocess.run([config.LLAMA_EXE, "--list-devices"], capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
        found = re.findall(r"^\s*(Vulkan\d+):\s*(.+?)\s*\(", r.stdout + r.stderr, re.M)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return next((d for d, name in found if not re.search(r"llvmpipe|software|basic render", name, re.I)), "")


def args(vision=False):
    """The full command line for llama-server on this PC."""
    add_runtime()
    key, step = chosen(), int(config.settings().get("engine_step") or 0)
    both = pair() if key == "full" else []
    if both and step == 0:
        cards, p = both, dict(TWO)
    else:
        card = gpu()
        cards, p = [card] if card else [], plan(key, card, min(LAST_STEP, step - 1 if both else step))
    dev = None
    if not cards:                                          # no NVIDIA card: the Intel or AMD chip, or the processor
        dev = other_device() if step == 0 else ""
    elif p.get("cpu"):
        dev = ""
    if cards:
        ENV["CUDA_VISIBLE_DEVICES"] = ",".join(str(c["index"]) for c in cards)      # only these, in this order
    NOW["ctx"] = p["ctx"]
    NOW["on"] = ("the processor" if dev == "" else other_card() or "the graphics chip" if dev
                 else " + ".join(f"NVIDIA {c['name']}, {round(c['total'] / 1024)} GB" for c in cards))
    config.log("engine:", key, "on", " + ".join(c["name"] for c in cards) or "no NVIDIA card", p)
    cores = max(2, (os.cpu_count() or 4) // 2)
    a = ["-m", MODELS[key]["files"][0]["path"], "--host", "127.0.0.1", "--port", str(config.LLAMA_PORT),
         "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-c", str(p["ctx"]), "-np", "3", "-kvu", "-sps", "0.5", "-ctxcp", "8",
         "-ub", str(p["ub"]), "--cache-ram", "0", "--jinja", "-t", str(cores), "-tb", str(cores * 2), "--metrics",
         "--no-reasoning-preserve", "--slot-save-path", config.KVCACHE]
    if key == "light":
        a += ["--fit", "on", "--fit-target", str(p["target"])]          # llama.cpp works out how much fits
        if dev is not None:
            a += ["-dev", dev or "none"]
    else:
        # The experts stay in RAM with a cache of the busiest ones on the card. Part 2 of the model is read from disk as needed.
        a += ["-dev", (dev or "none") if dev is not None else ",".join(f"CUDA{i}" for i in range(max(1, len(cards)))), "-ngl", "99", "--n-cpu-moe", "40", "--fit", "off", "--moe-cache-mib", str(p["cache"]),
              "--load-mode", "mmap", "--lazy-mode", "on", "--poll", "100"]
        if p.get("split"):
            a += ["-ts", p["split"]]
        if p["mtp"]:
            a += ["--spec-type", "draft-mtp", "--spec-draft-n-max", "2", "--spec-draft-n-ubatch", "128"]
    if vision and vision_ready():
        return a + ["--mmproj", MODELS[key]["vision"]["path"], "--no-mmproj-offload", "--image-max-tokens", "1536"]
    return a + ["--no-mmproj-auto"]


def step_down():
    """Two cards become one, then ask for less graphics memory each time. False when there's nothing left to give up."""
    n = int(config.settings().get("engine_step") or 0)
    if n >= LAST_STEP + (1 if chosen() == "full" and pair() else 0):
        return False
    config.save_setting("engine_step", n + 1)
    return True


RUNTIME = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")


def new_version():
    """At the start: 5.1 has new steps for small cards, so they begin at the first one again. Other PCs keep what they had."""
    s, card = config.settings(), gpu()
    if s.get("version") != config.VERSION:
        config.save_setting("version", config.VERSION)
        if s.get("engine_step") and (not card or card["total"] < SMALL_MIB):
            config.save_setting("engine_step", 0)


def add_runtime():
    """llama.cpp needs Microsoft's C++ files. A new PC may not have them, so the ones Install.bat got go beside the engine."""
    dest, system = os.path.dirname(config.LLAMA_EXE), os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    need = [n for n in RUNTIME if not any(os.path.isfile(os.path.join(d, n)) for d in (system, dest))]
    if not need:
        return
    try:
        have = {os.path.basename(str(f)).lower(): f.locate() for f in importlib.metadata.files("msvc-runtime") or []}
        for n in need:
            shutil.copyfile(have[n], os.path.join(dest, n))
    except (importlib.metadata.PackageNotFoundError, KeyError, OSError) as e:
        config.log("engine: Microsoft's C++ files are missing:", type(e).__name__, e)


def request_extras(level):
    """The small model only knows thinking on or off, not how much."""
    return {"chat_template_kwargs": {"enable_thinking": level != "off"}} if chosen() == "light" else {}
