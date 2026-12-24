"""Finds the fastest settings for the Full model on a small NVIDIA card (under 6 GB). Close Orbitary, then open "Speed test.bat".
It loads Full with each setting, asks the same short questions and shows the speed. At the end it can save the winner.
It reads the model you already have, downloads nothing, and only changes one setting, after you say yes."""
import json
import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from app import config, engine  # noqa: E402

TESTS = [("plain", "What version 5.0 used"), ("cache", "Cache on the card (5.1's normal setting)"), ("mtp", "Guessing words ahead"),
         ("shared", "Bigger cache that also uses shared GPU memory")]
ASK = ["Write a short paragraph about why the sky is blue.", "Write a short paragraph about how bread rises.",
       "Write a short paragraph about why the sea is salty."]


def get(path, body=None, timeout=5):
    req = urllib.request.Request(config.LLAMA_URL + path, data=json.dumps(body).encode() if body else None, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def healthy():
    try:
        return get("/health").get("status") == "ok"
    except Exception:
        return False


def measure(settings):
    """(words per second, card memory in MB), or None when it doesn't load."""
    real = config.settings
    config.settings = lambda: {**real(), **settings, "engine_step": 0, "model": "full"}
    try:
        a = engine.args()
    finally:
        config.settings = real
    os.makedirs(config.KVCACHE, exist_ok=True)
    with open(os.path.join(config.LOGS, "speed-test.log"), "w", encoding="utf-8", errors="replace") as log:
        p = subprocess.Popen([config.LLAMA_EXE, *a], cwd=config.LLAMA_DIR, env={**os.environ, **engine.ENV}, stdin=subprocess.DEVNULL, stdout=log,
                             stderr=subprocess.STDOUT, creationflags=engine.NO_WINDOW)
        try:
            t = time.time()
            while not healthy():
                if p.poll() is not None or time.time() - t > 420:
                    return None
                time.sleep(1)
            speeds = []
            for q in ASK:
                r = get("/v1/chat/completions", {"messages": [{"role": "user", "content": q}], "max_tokens": 120, "temperature": 0,
                                                 "chat_template_kwargs": {"enable_thinking": False}}, 300)
                speeds.append(r["timings"]["predicted_per_second"])
            c = engine.gpu()
            return sum(speeds[1:]) / 2, c["total"] - c["free"] if c else 0        # the first one is only warming up
        except Exception as e:
            print("   ", type(e).__name__, e)
            return None
        finally:
            p.terminate()
            try:
                p.wait(20)
            except subprocess.TimeoutExpired:
                p.kill()
            time.sleep(3)


def main():
    card = engine.gpu()
    if not card or card["total"] >= engine.SMALL_MIB:
        return print("This test is only for NVIDIA cards under 6 GB. Yours already has its own settings:", card["name"] if card else "no NVIDIA card")
    if not engine.has_engine() or not engine.has_model("full"):
        return print("Download the Full model in Orbitary first.")
    if healthy():
        return print("Orbitary is still open. Turn it off, then open this again.")
    print(f"{card['name']}, {card['total']} MB. This takes about 15 minutes. Keep the laptop plugged in and leave it alone.\n")
    best = None
    for key, title in TESTS:
        print(f"{title}...", flush=True)
        r = measure({"small_card": key})
        if not r:
            print("    didn't load, skipped\n")
            continue
        print(f"    {r[0]:.1f} tokens a second, {r[1]} MB of the card\n", flush=True)
        if best is None or r[0] > best[1] * 1.03:                    # a tiny difference is luck
            best = (key, r[0], title)
    if not best:
        return print("Nothing loaded. The reason is in logs\\speed-test.log")
    print(f"Fastest: {best[2]}, {best[1]:.1f} tokens a second.")
    if input("Use it from now on? Type y and press Enter: ").strip().lower() == "y":
        config.save_setting("small_card", best[0])
        config.save_setting("engine_step", 0)
        print("Saved. Open Orbitary again.")


if __name__ == "__main__":
    main()
