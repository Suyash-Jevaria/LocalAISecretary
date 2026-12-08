"""Chrome windows for the app (its own profile, GPU drawing off) and PDF printing with headless Chrome."""
import os
import subprocess
import tempfile

from . import config

CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
          r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
          os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")]
PROFILE = os.path.join(config.DATA, "window")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def chrome():
    return next((c for c in CHROME if os.path.exists(c)), None)


def open_app(url, size=(1000, 800)):
    """An app-style window. Qwen4 fills the graphics cards, so Chrome's GPU drawing is off (it flashed black)."""
    exe = chrome()
    if not exe:
        os.startfile(url)
        return
    subprocess.Popen([exe, f"--app={url}", f"--window-size={size[0]},{size[1]}", f"--user-data-dir={PROFILE}",
                      "--disable-gpu", "--disable-gpu-compositing", "--no-first-run", "--no-default-browser-check",
                      "--disable-extensions", "--disable-background-networking", "--disable-sync"], close_fds=True)


def print_pdf(url, out_path, timeout=90):
    exe = chrome()
    if not exe:
        raise RuntimeError("Chrome not found")
    with tempfile.TemporaryDirectory(prefix="secretary-pdf-") as prof:
        subprocess.run([exe, "--headless=new", "--disable-gpu", f"--user-data-dir={prof}", "--no-first-run",
                        "--no-pdf-header-footer", "--virtual-time-budget=4000", f"--print-to-pdf={out_path}", url],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout,
                       creationflags=NO_WINDOW)
    if not os.path.exists(out_path):
        raise RuntimeError("Chrome made no PDF")
