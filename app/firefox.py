"""Backup web search: a hidden (headless) Firefox loads Bing like a person would, used only when DuckDuckGo's plain HTML
search is blocked or empty. Driven through Firefox's built-in WebDriver BiDi (a WebSocket on 127.0.0.1), so nothing
extra is installed. It has its own profile, starts on demand, and closes after a few idle minutes to give back memory.
If a site shows a bot check, we stop there: we never try to get around it."""
import base64
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
import urllib.parse

from . import config

FIREFOX = next((p for p in (r"C:\Program Files\Mozilla Firefox\firefox.exe",
                            r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe",
                            os.path.expandvars(r"%LOCALAPPDATA%\Mozilla Firefox\firefox.exe")) if os.path.exists(p)), None)
PROFILE = os.path.join(config.DATA, "firefox")
PORT = 9333
IDLE_CLOSE = 180
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_lock = threading.Lock()
_st = {"proc": None, "ws": None, "ctx": None, "last": 0.0, "id": 0}
PREFS = """user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.startup.homepage_override.mstone", "ignore");
user_pref("datareporting.policy.dataSubmissionEnabled", false);
user_pref("toolkit.telemetry.reportingpolicy.firstRun", false);
user_pref("app.update.enabled", false);
user_pref("browser.aboutwelcome.enabled", false);
user_pref("media.autoplay.default", 5);
user_pref("permissions.default.image", 2);
user_pref("browser.sessionstore.resume_from_crash", false);
"""


# ---------------------------------------------------------------- a tiny WebSocket client (stdlib only)
class _WS:
    def __init__(self, host, port, path):
        self.s = socket.create_connection((host, port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.s.recv(4096)
            if not chunk:
                raise OSError("Firefox closed the connection")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise OSError("Firefox refused the remote connection")
        self.buf = head.split(b"\r\n\r\n", 1)[1]

    def send(self, obj):
        data = json.dumps(obj).encode()
        n = len(data)
        hdr = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536
                               else bytes([0x80 | 127]) + struct.pack(">Q", n))
        mask = os.urandom(4)
        self.s.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(65536)
            if not chunk:
                raise OSError("Firefox closed the connection")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self):
        parts = []
        while True:
            b1, b2 = self._read(2)
            n = b2 & 0x7F
            n = struct.unpack(">H", self._read(2))[0] if n == 126 else struct.unpack(">Q", self._read(8))[0] if n == 127 else n
            payload = self._read(n)
            op = b1 & 0x0F
            if op == 0x8:
                raise OSError("Firefox closed the connection")
            if op == 0x9:                              # ping -> pong
                continue
            parts.append(payload)
            if b1 & 0x80:
                return json.loads(b"".join(parts).decode("utf-8", "replace"))

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


def _cmd(method, params, timeout=30):
    _st["id"] += 1
    mid = _st["id"]
    ws = _st["ws"]
    ws.s.settimeout(timeout)
    ws.send({"id": mid, "method": method, "params": params})
    while True:
        msg = ws.recv()
        if msg.get("id") == mid:
            if msg.get("type") == "error" or "error" in msg:
                raise RuntimeError(f"Firefox: {msg.get('error')}: {msg.get('message', '')[:200]}")
            return msg.get("result") or {}


# ---------------------------------------------------------------- start / stop
def _start():
    if not FIREFOX:
        raise RuntimeError("Firefox isn't installed")
    os.makedirs(PROFILE, exist_ok=True)
    with open(os.path.join(PROFILE, "user.js"), "w", encoding="utf-8") as f:
        f.write(PREFS)
    lock = os.path.join(PROFILE, "parent.lock")
    if os.path.exists(lock):
        try:
            os.remove(lock)
        except OSError:
            pass
    _st["proc"] = subprocess.Popen([FIREFOX, "--headless", "--no-remote", "--profile", PROFILE,
                                    f"--remote-debugging-port={PORT}", "about:blank"],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=NO_WINDOW)
    deadline = time.time() + 25
    while time.time() < deadline:
        try:
            _st["ws"] = _WS("127.0.0.1", PORT, "/session")
            break
        except OSError:
            time.sleep(0.5)
    else:
        stop()
        raise RuntimeError("Firefox didn't start its remote control")
    _cmd("session.new", {"capabilities": {}})
    tree = _cmd("browsingContext.getTree", {})
    _st["ctx"] = tree["contexts"][0]["context"]
    config.log("firefox: started (headless)")
    threading.Thread(target=_idle_watch, daemon=True).start()


def stop():
    ws, p = _st.get("ws"), _st.get("proc")
    if ws:
        try:
            _st["ws"].s.settimeout(3)
            _cmd("session.end", {}, timeout=3)
        except Exception:
            pass
        ws.close()
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(8)
        except subprocess.TimeoutExpired:
            p.kill()
    _st.update(proc=None, ws=None, ctx=None)


def _idle_watch():
    while _st["proc"]:
        time.sleep(20)
        with _lock:
            if _st["proc"] and time.time() - _st["last"] > IDLE_CLOSE:
                stop()
                config.log("firefox: closed after being idle")
                return


def _page(url, script, timeout=30):
    """Open url in the hidden Firefox and return the JSON the script builds from the page."""
    with _lock:
        _st["last"] = time.time()
        if not _st["proc"] or _st["proc"].poll() is not None:
            stop()
            _start()
        try:
            _cmd("browsingContext.navigate", {"context": _st["ctx"], "url": url, "wait": "complete"}, timeout)
            r = _cmd("script.evaluate", {"expression": script, "target": {"context": _st["ctx"]}, "awaitPromise": False},
                     timeout)
        except (OSError, RuntimeError):
            stop()
            raise
        _st["last"] = time.time()
    v = (r.get("result") or {}).get("value")
    return json.loads(v) if isinstance(v, str) else None


# ---------------------------------------------------------------- searches
BING_JS = """JSON.stringify({
  blocked: !!document.querySelector('#b_captcha, .captcha, iframe[src*="challenge"]') || /verify you are a human|unusual traffic/i.test(document.body.innerText.slice(0, 3000)),
  results: [...document.querySelectorAll('li.b_algo')].map(li => {
    const a = li.querySelector('h2 a'); const p = li.querySelector('.b_caption p, p.b_lineclamp2, p.b_lineclamp3, p.b_lineclamp4, p');
    return a ? {title: a.innerText.trim(), url: a.href, snippet: p ? p.innerText.trim() : ''} : null; }).filter(Boolean)
})"""

DDG_JS = """JSON.stringify({
  blocked: /bots use DuckDuckGo too|anomaly/i.test(document.body.innerText.slice(0, 3000)),
  results: [...document.querySelectorAll('article[data-testid="result"]')].map(r => {
    const a = r.querySelector('a[data-testid="result-title-a"]'); const s = r.querySelector('[data-result="snippet"]');
    return a ? {title: a.innerText.trim(), url: a.href, snippet: s ? s.innerText.trim() : ''} : null; }).filter(Boolean)
})"""


def _bing_url(u):
    """Bing wraps links as bing.com/ck/a?...&u=a1<base64>; unwrap to the real address."""
    if "bing.com/ck/a" not in u:
        return u
    q = urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get("u", [""])[0]
    if q.startswith("a1"):
        try:
            return base64.urlsafe_b64decode(q[2:] + "=" * (-len(q[2:]) % 4)).decode("utf-8", "replace")
        except ValueError:
            pass
    return u


def search(query, n=8):
    """[{title, url, snippet}] from Bing, then DuckDuckGo, in the hidden Firefox. [] if both fail or show a bot check."""
    for name, url, js in (("bing", "https://www.bing.com/search?" + urllib.parse.urlencode({"q": query, "setlang": "en-US", "cc": "US"}), BING_JS),
                          ("duckduckgo", "https://duckduckgo.com/?" + urllib.parse.urlencode({"q": query, "kl": "us-en", "ia": "web"}), DDG_JS)):
        try:
            data = _page(url, js)
        except Exception as e:
            config.log(f"firefox search ({name}) failed:", type(e).__name__, str(e)[:120])
            continue
        if not data:
            continue
        if data.get("blocked"):
            config.log(f"firefox search ({name}): bot check shown, skipping")
            continue
        out, seen = [], set()
        for r in data.get("results") or []:
            u = _bing_url(r["url"])
            if u.startswith("http") and u not in seen and not re.search(r"(bing|duckduckgo)\.com/", u):
                seen.add(u)
                out.append({"title": r["title"], "url": u, "snippet": r["snippet"][:400]})
        if out:
            return out[:n]
    return []
