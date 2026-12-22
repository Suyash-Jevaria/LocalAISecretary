"""Image maker: makes pictures on this PC with stable-diffusion.cpp (sd-server) and an uncensored Qwen-Image 2.1 model.

The graphics cards can't hold Qwen4 and the image model at once, so turning the Image maker ON pauses Qwen4 and
starts sd-server (the model stays loaded, so each picture is quick); turning it OFF stops sd-server and brings Qwen4
back. Pictures are saved to Documents\\Orbitary Images. Nothing leaves the PC."""
import base64
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request

from . import agent, config, llm

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DIR = os.path.join(config.AI, "image")
EXE = os.path.join(DIR, "sdcpp", "orbitary-image.exe")
MODELS = os.path.join(DIR, "models")
FILES = {
    "diffusion": os.path.join(MODELS, "qwen-image-2.1-omni-Q4_K_M.gguf"),
    "llm": os.path.join(MODELS, "Qwen3VL-8B-Instruct-Q4_K_M.gguf"),
    "vae": os.path.join(MODELS, "qwen_image_2.1_vae_bf16.safetensors"),
}
VISION = os.path.join(MODELS, "mmproj-Qwen3VL-8B-Instruct-F16.gguf")   # lets it see a photo you want edited
LORAS = os.path.join(MODELS, "loras")
TURBO = "chatrlabs-omni-turbo-4step-fp32.safetensors"   # 4 steps, CFG 1.0 (the model card's settings)
PORT = 8182
URL = f"http://127.0.0.1:{PORT}"
# Image model on the RTX 2060, text encoder on the GTX 1660 (it runs once per picture). See ai\NOTES.md.
BACKEND = "diffusion=cuda0,vae=cuda0,te=cuda1"
OUT = os.path.join(os.path.expanduser("~"), "Documents", "Orbitary Images")
HIDDEN = os.path.join(OUT, "Non P")             # pictures moved out of the gallery (shown only with "Show Non P")
SIZES = {"square": (1024, 1024), "portrait": (832, 1216), "landscape": (1216, 832),
         "small": (768, 768)}

STATE = {"status": "off", "detail": "", "proc": None, "since": None, "step": ""}   # off|starting|ready|stopping|error
JOBS = {}            # our id -> {prompt, size, status, progress, preview, file, error, started, sd_id}
_lock = threading.Lock()
_ids = iter(range(1, 10 ** 9))


def available():
    return os.path.isfile(EXE) and all(os.path.isfile(p) for p in FILES.values()) and \
        os.path.isfile(os.path.join(LORAS, TURBO))


def _get(path, timeout=5):
    with urllib.request.urlopen(URL + path, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def _post(path, body, timeout=30):
    req = urllib.request.Request(URL + path, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def _healthy():
    try:
        _get("/sdcpp/v1/capabilities", 2)
        return True
    except Exception:
        return False


def status():
    s = {k: STATE[k] for k in ("status", "detail", "step")}
    s["elapsed"] = int(time.time() - STATE["since"]) if STATE["since"] else 0
    s["available"] = available()
    s["folder"] = OUT
    s["can_edit"] = os.path.isfile(VISION)
    return s


# ---------------------------------------------------------------- on / off
def turn_on():
    """Pause Qwen4 and start the image model (runs in the background; watch status())."""
    if not available():
        raise ValueError("The image model files aren't all in ai\\image yet.")
    with _lock:
        if STATE["status"] in ("starting", "ready"):
            return
        STATE.update(status="starting", detail="", since=time.time(), step="Waiting for Qwen4 to finish")
    threading.Thread(target=_start, daemon=True).start()


def _start():
    try:
        llm.PAUSED["why"] = "Image maker is on. Turn it off to chat."
        t = time.time()
        while (llm.chat_active() or any(not j["done"] for j in list(agent.JOBS.values()))) and time.time() - t < 120:
            time.sleep(0.5)                                  # let a reply that's being written finish first
        STATE["step"] = "Pausing Qwen4"
        llm.stop()
        t = time.time()
        while llm.healthy(1) and time.time() - t < 20:
            if time.time() - t > 3:
                subprocess.run(["taskkill", "/IM", os.path.basename(config.LLAMA_EXE), "/F"], capture_output=True,
                               creationflags=NO_WINDOW)
            time.sleep(0.5)
        llm.STATE.update(status="paused", detail=llm.PAUSED["why"])
        STATE["step"] = "Starting the image model"
        os.makedirs(OUT, exist_ok=True)
        logf = open(os.path.join(config.LOGS, "image-server.log"), "w", encoding="utf-8", errors="replace")
        args = [EXE, "--listen-ip", "127.0.0.1", "--listen-port", str(PORT),
                "--diffusion-model", FILES["diffusion"], "--llm", FILES["llm"], "--vae", FILES["vae"],
                "--lora-model-dir", LORAS, "--backend", BACKEND, "--cfg-scale", "1.0", "--steps", "4",
                "--sampling-method", "euler"]
        if os.path.isfile(VISION):
            args += ["--llm_vision", VISION]
        STATE["proc"] = subprocess.Popen(args, cwd=DIR, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
                                         creationflags=NO_WINDOW)
        t = time.time()
        while not _healthy():
            if STATE["proc"].poll() is not None:
                raise RuntimeError("the image program stopped (see logs\\image-server.log)")
            if time.time() - t > 120:
                raise RuntimeError("the image program took too long to start")
            time.sleep(1)
        STATE.update(status="ready", step="", detail="")
        config.log(f"image maker on after {time.time() - STATE['since']:.0f}s")
        threading.Thread(target=_watch, args=(STATE["proc"],), daemon=True).start()
    except Exception as e:
        config.log("image maker failed to start:", e)
        _kill()
        STATE.update(status="error", detail=f"Couldn't start the image maker: {e}", step="")
        _resume_qwen()


def _watch(proc):
    """If the image program crashes while on, say so and bring Qwen4 back (so chat isn't stuck)."""
    proc.wait()
    if STATE.get("proc") is proc and STATE["status"] == "ready":
        config.log("image program crashed; bringing Qwen4 back")
        STATE.update(status="error", proc=None, step="",
                     detail="The image program crashed (see logs\\image-server.log). Qwen4 is back; turn it on again to retry.")
        _resume_qwen()


def turn_off():
    """Stop the image model and bring Qwen4 back."""
    with _lock:
        if STATE["status"] in ("off", "stopping"):
            return
        if STATE["status"] == "error":                 # nothing running; just clear the message
            STATE.update(status="off", detail="", step="", since=None)
            return
        STATE.update(status="stopping", since=time.time(), step="Stopping the image model")
    threading.Thread(target=_stop, daemon=True).start()


def _kill():
    p = STATE.get("proc")
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(15)
        except subprocess.TimeoutExpired:
            p.kill()
    STATE["proc"] = None


def _resume_qwen():
    llm.PAUSED["why"] = ""
    llm.STATE.update(status="off", detail="")
    threading.Thread(target=llm.start, daemon=True).start()


def _stop():
    for j in JOBS.values():
        if j["status"] in ("queued", "generating"):
            j.update(status="cancelled", error="Image maker was turned off")
    _kill()
    STATE.update(status="off", step="", detail="", since=None)
    _resume_qwen()
    config.log("image maker off; Qwen4 starting")


# ---------------------------------------------------------------- pictures
def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "image"


def _photo_size(data):
    """Width and height of a PNG / JPEG / WebP from its header (None if unknown)."""
    import struct
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        if data[12:16] == b"VP8X":
            return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        if data[12:16] == b"VP8 ":
            w, h = struct.unpack("<HH", data[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if data[12:16] == b"VP8L":
            b = int.from_bytes(data[21:25], "little")
            return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker, seg = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            i += 2 + seg
    return None


def _edit_size(data, area=1024 * 1024, side=1344):
    """Keep the photo's shape at about one megapixel, sides divisible by 32."""
    wh = _photo_size(data)
    if not wh or not wh[0] or not wh[1]:
        return SIZES["square"]
    w, h = wh
    scale = min((area / (w * h)) ** 0.5, side / max(w, h))
    return max(256, round(w * scale / 32) * 32), max(256, round(h * scale / 32) * 32)


def generate(prompt, size="square", seed=-1, ref_b64=None):
    """Queue a picture. ref_b64: an image to edit (PNG/JPEG base64), or None to make a new one."""
    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError("Describe the picture first.")
    if STATE["status"] != "ready":
        raise ValueError("Turn on Image maker first.")
    w, h = SIZES.get(size, SIZES["square"])
    jid = next(_ids)
    job = {"id": jid, "prompt": prompt[:2000], "size": size, "status": "queued", "progress": None, "preview": None,
           "file": None, "error": None, "started": time.time(), "elapsed": 0, "edit": bool(ref_b64)}
    JOBS[jid] = job
    for k in sorted(JOBS)[:-40]:
        JOBS.pop(k, None)
    body = {"prompt": job["prompt"], "negative_prompt": "", "seed": int(seed) if str(seed).lstrip("-").isdigit() else -1,
            "batch_count": 1, "ref_images": [ref_b64] if ref_b64 else [],
            "sample_params": {"sample_method": "euler", "sample_steps": 4,
                              "guidance": {"txt_cfg": 1.0, "img_cfg": 1.0}},
            "lora": [{"path": TURBO, "multiplier": 1.0, "is_high_noise": False}],
            "preview": "proj", "preview_interval": 1, "output_format": "png",
            # decode in tiles: a whole 1024x1024 decode needs ~5.6 GB and crashed the RTX 2060 (tested 2026-12-09)
            "vae_tiling_params": {"enabled": True}}
    if ref_b64:                                    # an edit keeps the photo's shape, at about one megapixel
        w, h = _edit_size(base64.b64decode(ref_b64[:200000] + "=" * (-len(ref_b64[:200000]) % 4)))
    body.update(width=w, height=h)
    threading.Thread(target=_run, args=(job, body), daemon=True).start()
    return jid


def _run(job, body):
    try:
        try:
            r = _post("/sdcpp/v1/img_gen", body)
        except urllib.error.HTTPError as e:
            raise RuntimeError(e.read().decode("utf-8", "replace")[:300])
        sd_id = r["id"]
        job["sd_id"] = sd_id
        quiet_since = None
        while True:
            time.sleep(0.7)
            if STATE["status"] != "ready":
                raise RuntimeError("Image maker was turned off")
            p = STATE.get("proc")
            if p and p.poll() is not None:
                raise RuntimeError("the image program crashed (see logs\\image-server.log)")
            try:
                st = _get(f"/sdcpp/v1/jobs/{sd_id}", 15)
                quiet_since = None
            except Exception:                      # it can be too busy to answer while it finishes a picture
                quiet_since = quiet_since or time.time()
                if time.time() - quiet_since > 120:
                    raise RuntimeError("the image program stopped answering")
                continue
            job["status"] = st.get("status", job["status"])
            job["progress"] = st.get("progress")
            job["elapsed"] = int(time.time() - job["started"])
            if (st.get("preview") or {}).get("b64_json"):
                job["preview"] = st["preview"]["b64_json"]
            if job["status"] == "completed":
                img = base64.b64decode(st["result"]["images"][0]["b64_json"])
                name = time.strftime("%Y-%m-%d_%H%M%S_") + _slug(job["prompt"]) + ".png"
                with open(os.path.join(OUT, name), "wb") as f:
                    f.write(img)
                job.update(file=name, preview=None)
                config.log(f"image made in {job['elapsed']}s: {name}")
                return
            if job["status"] in ("failed", "cancelled"):
                raise RuntimeError((st.get("error") or {}).get("message") or job["status"])
    except Exception as e:
        job.update(status="failed", error=str(e))
        config.log("image failed:", e)


def cancel(jid):
    job = JOBS.get(jid)
    if job and job.get("sd_id") and job["status"] in ("queued", "generating"):
        try:
            _post(f"/sdcpp/v1/jobs/{job['sd_id']}/cancel", {})
        except Exception:
            pass


def gallery(limit=200, hidden=False):
    folder = HIDDEN if hidden else OUT
    try:
        names = sorted((n for n in os.listdir(folder) if n.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
                        and os.path.isfile(os.path.join(folder, n))), reverse=True)
    except OSError:
        return []
    return names[:limit]


def file_path(name, hidden=False):
    """Only plain file names inside the pictures folder (or its Non P folder)."""
    if not name or os.path.basename(name) != name or name.startswith(".") or name in ("..", "Non P"):
        return None
    p = os.path.join(HIDDEN if hidden else OUT, name)
    return p if os.path.isfile(p) else None


def hide(name, hidden=False):
    """Move a picture into Non P (or back out of it, when hidden=True)."""
    src = file_path(name, hidden)
    if not src:
        raise ValueError("That picture isn't there any more.")
    dst_dir = OUT if hidden else HIDDEN
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, name)
    base, ext = os.path.splitext(name)
    n = 2
    while os.path.exists(dst):
        dst = os.path.join(dst_dir, f"{base} ({n}){ext}")
        n += 1
    os.replace(src, dst)
    return os.path.basename(dst)


def delete(name, hidden=False):
    """Send a picture to the Windows Recycle Bin (so it can be restored)."""
    from . import recycle
    src = file_path(name, hidden)
    if not src:
        raise ValueError("That picture isn't there any more.")
    recycle.to_bin(src)


def live():
    """What the image maker is doing, for the black hole: numbers only, never the prompt or the picture."""
    jobs = [j for j in list(JOBS.values()) if j["status"] in ("queued", "generating")]
    j = min(jobs, key=lambda j: (j["status"] == "queued", j["id"])) if jobs else None    # the one being drawn, else the next
    job = None
    if j:
        pr = j.get("progress") or {}
        stage, total = pr.get("stage"), pr.get("total")
        frac = (.15 + .75 * (pr.get("completed") or 0) / total) if stage == "sampling" and total \
            else .93 if stage in ("vae_decode", "encoding", "tiling") else .05
        job = {"pct": round(100 * min(frac, .99)), "edit": j["edit"], "secs": int(time.time() - j["started"])}
    return {"status": STATE["status"], "job": job}


def job_view(j):
    pr = j.get("progress") or {}
    return {"id": j["id"], "prompt": j["prompt"], "status": j["status"], "file": j["file"], "error": j["error"],
            "elapsed": j["elapsed"], "stage": pr.get("stage"), "done_steps": pr.get("completed"),
            "total_steps": pr.get("total"), "preview": j.get("preview"), "edit": j["edit"]}


def shutdown():
    _kill()


def cleanup():
    """At app start: stop an image program left over from a crash, so it can't hold the graphics cards."""
    if os.path.isfile(EXE):
        subprocess.run(["taskkill", "/IM", os.path.basename(EXE), "/F"], capture_output=True, creationflags=NO_WINDOW)
