"""One big file over several connections. It carries on where it stopped, opens a slow connection again by itself, and
keeps trying for an hour when the internet is gone.

While it downloads there are two files: name.part (the data) and name.part.json (which pieces are already in it).
Version 5.0 wrote the .part file from start to end without the .json, and this carries on from those too."""
import json
import os
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request

BLOCK = 64 << 20            # one piece
LINES = 6                   # connections at once
GIVE_UP = 3600              # seconds without a single new byte
WINDOW = 15                 # seconds between speed checks of one connection
SLOW = 0.25                 # below this share of the best speed seen, the connection is opened again
RENEWALS = 60               # at most this many times per file


class Paused(Exception):
    pass


class Failed(RuntimeError):
    """A sentence for the user."""


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _pieces(path, size):
    """{piece number: bytes already there}"""
    note = path + ".part.json"
    if os.path.exists(note):
        try:
            with open(note, encoding="utf-8") as f:
                d = json.load(f)
            if d["size"] == size and d["block"] == BLOCK:
                return {int(k): min(int(v), BLOCK) for k, v in d["got"].items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        return {}
    n = min(_size(path + ".part"), size)                 # from version 5.0: everything up to here is there
    return {i: min(BLOCK, n - i * BLOCK) for i in range(-(-n // BLOCK))}


def got(path, size):
    """Bytes that don't have to be downloaded again."""
    return size if _size(path) == size else min(size, sum(_pieces(path, size).values()))


def forget(path):
    for p in (path + ".part", path + ".part.json"):
        if os.path.exists(p):
            os.remove(p)


def why(e):
    """What went wrong, in plain words."""
    r = getattr(e, "reason", e)
    if isinstance(r, ssl.SSLCertVerificationError):
        return "Windows couldn't confirm the website's certificate"
    if isinstance(r, socket.gaierror):
        return "there's no internet connection"
    if isinstance(r, (TimeoutError, socket.timeout)):
        return "the connection stopped answering"
    if isinstance(e, urllib.error.HTTPError):
        return f"the website answered with error {e.code}"
    if isinstance(r, ConnectionError):
        return "the connection was cut"
    return str(r) or type(r).__name__


class _Job:
    def __init__(self, url, size, path, stop, log):
        self.url, self.size, self.path, self.part, self.stop, self.log = url, size, path, path + ".part", stop, log
        self.lock = threading.Lock()
        self.got = _pieces(path, size)
        self.taken, self.fatal, self.note = set(), None, ""
        self.last, self.best, self.renewed = time.monotonic(), 0.0, 0
        self.end = threading.Event()                      # paused, failed or finished: every connection stops

    def length(self, i):
        return min(BLOCK, self.size - i * BLOCK)

    def done(self):
        with self.lock:
            return sum(self.got.values())

    def take(self):
        with self.lock:
            for i in range(-(-self.size // BLOCK)):
                if i not in self.taken and self.got.get(i, 0) < self.length(i):
                    self.taken.add(i)
                    return i
        return None

    def save(self):
        """The data goes to the disk first, then the note about it, so the note is never ahead of the data."""
        with self.lock:
            d = {"size": self.size, "block": BLOCK, "got": {k: v for k, v in self.got.items() if v}}
        with open(self.part, "r+b") as f:
            os.fsync(f.fileno())
        tmp = self.part + ".json.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, self.part + ".json")

    def stopping(self):
        return self.stop.is_set() or self.end.is_set()

    def piece(self, i, out):
        """Read piece i until it's complete. Returns early when the connection got slow (the caller asks again)."""
        first, last = i * BLOCK + self.got.get(i, 0), i * BLOCK + self.length(i) - 1
        req = urllib.request.Request(self.url, headers={"User-Agent": "orbitary-setup", "Range": f"bytes={first}-{last}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            if r.status != 206 and first:
                raise Failed("The website can't carry on a stopped download. Please try again later.")
            out.seek(first)
            left, t, n = last - first + 1, time.monotonic(), 0
            while left and not self.stopping():
                chunk = r.read(min(left, 1 << 18))
                if not chunk:
                    raise ConnectionResetError("the connection was cut")
                out.write(chunk)
                left -= len(chunk)
                n += len(chunk)
                now = time.monotonic()
                with self.lock:
                    self.got[i] = self.got.get(i, 0) + len(chunk)
                    self.last, self.note = now, ""
                if now - t >= WINDOW:
                    speed = n / (now - t)
                    with self.lock:
                        slow = speed < SLOW * self.best and self.renewed < RENEWALS
                        self.best = max(self.best, speed)
                        self.renewed += slow
                    if slow:
                        self.log(f"download: a connection got slow ({speed / 1e6:.1f} MB/s), opening it again")
                        return
                    t, n = now, 0

    def line(self):
        """One connection: takes pieces until there are none left."""
        fails = 0
        try:
            with open(self.part, "r+b", buffering=0) as out:
                while not self.stopping():
                    i = self.take()
                    if i is None:
                        return
                    try:
                        while self.got.get(i, 0) < self.length(i) and not self.stopping():
                            before = self.got.get(i, 0)
                            try:
                                self.piece(i, out)
                                fails = 0
                            except (OSError, urllib.error.URLError, __import__("http.client").client.HTTPException) as e:
                                fails = 1 if self.got.get(i, 0) > before else fails + 1
                                self.problem(e, fails)
                                self.end.wait(min(30, 2 ** min(fails, 5))) if not self.stop.is_set() else None
                    finally:
                        with self.lock:
                            self.taken.discard(i)
        except Failed as e:
            self.fatal = self.fatal or e
            self.end.set()
        except Exception as e:                             # noqa: BLE001 - shown to the user instead of a silent stop
            self.log("download: stopped:", type(e).__name__, e)
            self.fatal = self.fatal or Failed(f"Something went wrong: {e}")
            self.end.set()

    def problem(self, e, fails):
        name, text = os.path.basename(self.path), why(e)
        if fails == 1 or fails % 10 == 0:
            self.log(f"download: {name}: {text} ({type(e).__name__}: {getattr(e, 'reason', e)}), trying again")
        if getattr(e, "errno", None) == 28:
            raise Failed("The disk is full. Free some space and press Download again.")
        if getattr(e, "code", 0) in (401, 403, 404, 410):
            raise Failed(f"Couldn't download {name}: {text}.")
        if isinstance(getattr(e, "reason", e), ssl.SSLCertVerificationError) and fails >= 4:
            raise Failed(f"Couldn't download {name}: {text}. Check that this PC's date and time are right, then press Try again.")
        with self.lock:
            self.note = text


def fetch(url, size, path, stop, report=lambda done, speed, note: None, log=lambda *a: None):
    """Downloads into path + ".part". Returns when every byte is there; raises Paused or Failed (nothing is lost)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    job = _Job(url, size, path, stop, log)
    if not os.path.exists(job.part):
        open(job.part, "wb").close()
    job.save()                                             # before the file gets its full length, so they always agree
    with open(job.part, "r+b") as f:
        f.truncate(size)
    lines = [threading.Thread(target=job.line, daemon=True) for _ in range(min(LINES, -(-size // BLOCK)))]
    for t in lines:
        t.start()
    seen, saved = [(time.monotonic(), job.done())], time.monotonic()
    try:
        while any(t.is_alive() for t in lines):
            lines[0].join(0.3) if lines[0].is_alive() else time.sleep(0.3)
            now, done = time.monotonic(), job.done()
            seen = [x for x in seen if now - x[0] < 6] + [(now, done)]
            span = now - seen[0][0]
            quiet = now - job.last
            report(done, int((done - seen[0][1]) / span) if span > 0.5 else 0, job.note if quiet > 5 else "")
            if stop.is_set():
                break
            if quiet > GIVE_UP:
                raise Failed(f"Nothing arrived for an hour: {job.note or 'the connection stopped'}. Your download is kept. Press Try again.")
            if now - saved > 5:
                job.save()
                saved = now
    finally:
        job.end.set()
        for t in lines:
            t.join(3)
        job.save()
    if job.fatal:
        raise job.fatal
    if job.done() < size:
        raise Paused()
