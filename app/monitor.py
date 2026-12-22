"""What Qwen4 is doing right now, for the Brain panel: state, speed, tools, recent requests, today's totals, graphics cards.
Keeps only names and numbers (who asked, which tool, how long, how many tokens). Never message, email or prompt text."""
import contextlib
import ctypes
import functools
import threading
import time
from collections import deque

from . import config, engine

WHO = {"chat": "You", "quick": "Quick", "research": "Research", "screen": "Autopilot", "autopilot": "Autopilot",
       "side": "Side job", "email": "Email", "people": "People", "checkin": "Check-in", "memory": "Memory", "warmup": "Warm-up"}
TOOL = {"gmail": "Gmail", "calendar": "Calendar", "web_search": "Web", "read_page": "Web", "canvas": "Canvas",
        "people": "People", "notes": "Notes", "memory_search": "Past chats", "research": "Research",
        "text_message": "Texts", "my_sources": "Sources"}
STUCK = {"read": 180, "think": 10, "write": 10, "tool": 120}     # seconds with nothing new before it "looks stuck"

_lock = threading.RLock()
_calls = {}               # call id -> {"req", "start", "first", "ticks"}
_open = {}                # purpose -> the request being worked on
_log = []                 # finished requests, newest first
_uses = {}                # tool name -> times used since the start, so even a split-second use gets shown
_asks = {}                # who asked -> requests since the start, for the same reason
_chat = {"ctx": 0}        # how full the chat's memory is (tokens)
_phone = {"in": 0, "out": 0}   # Telegram messages received and sent since the start (counts only, never the text)


def _safe(f):
    """The panel must never be able to break a chat: any error here is logged and swallowed."""
    @functools.wraps(f)
    def g(*a, **k):
        try:
            return f(*a, **k)
        except Exception as e:
            config.log("monitor:", f.__name__, type(e).__name__, e)
    return g


# ---------------------------------------------------------------- requests (called from llm.py and agent.py)
def _close(req, now):
    if req["cur"]:
        k, tool, t = req["cur"]
        s = req["s"]
        if s and s[-1][0] == k and s[-1][2] == tool:
            s[-1][1] += now - t
        else:
            s.append([k, now - t, tool])
            del s[:-40]
        req["cur"] = None
    req["idle"] = now


def _seg(req, kind, tool=""):
    now = time.time()
    _close(req, now)
    req["cur"] = (kind, tool, now)


def _finish(purpose):
    req = _open.pop(purpose, None)
    if req:
        _close(req, time.time())
        if req["s"] and purpose != "warmup":
            _log.insert(0, req)
            del _log[3:]


def _request(purpose):
    req = _open.get(purpose)
    if req:
        return req
    if purpose != "chat" and _log and _log[0]["purpose"] == purpose and time.time() - _log[0]["idle"] < 10:
        req = _log.pop(0)                          # the next step of the same background job, not a new request
    else:
        req = {"purpose": purpose, "who": WHO.get(purpose, "Side job"), "s": [], "cur": None, "idle": time.time()}
        if purpose != "warmup":
            _today(lambda d: d["hours"].__setitem__(config.now().hour, d["hours"][config.now().hour] + 1))
        _asks[req["who"]] = _asks.get(req["who"], 0) + 1
    _open[purpose] = req
    return req


@_safe
def call_start(cid, purpose):
    with _lock:
        req = _request(purpose)
        _seg(req, "read")
        _calls[cid] = {"req": req, "start": time.time(), "first": None, "ticks": deque(maxlen=300)}


@_safe
def tick(cid, thinking=False):
    with _lock:
        c = _calls.get(cid)
        if not c:
            return
        now = time.time()
        if c["first"] is None:
            c["first"] = now
        c["ticks"].append(now)
        kind = "think" if thinking else "write"
        if not c["req"]["cur"] or c["req"]["cur"][0] != kind:
            _seg(c["req"], kind)


@_safe
def call_end(cid, call):
    with _lock:
        c = _calls.pop(cid, None)
        if not c:
            return
        purpose = call["purpose"]
        _close(c["req"], time.time())
        if purpose == "chat":
            _chat["ctx"] = (call["prompt_n"] + call["cached_n"] + call["gen_n"]) or _chat["ctx"]
        else:
            _finish(purpose)
        if purpose == "warmup":                    # getting ready isn't work a paid model would have billed
            return
        tps = call["gen_n"] / (call["gen_ms"] / 1000) if call["gen_ms"] and call["gen_n"] >= 20 else 0

        def add(d):
            d["read"] += call["prompt_n"]
            d["cached"] += call["cached_n"]
            d["wrote"] += call["gen_n"]
            d["best"] = max(d["best"], round(tps, 1))
            if purpose == "chat" and c["first"]:
                d["first"] = round(c["first"] - c["start"], 1)
        _today(add)


@contextlib.contextmanager
def tool(name):
    """Around one tool call made by the chat."""
    _tool_start(name)
    try:
        yield
    finally:
        _tool_end()


@_safe
def _tool_start(name):
    with _lock:
        label = TOOL.get(name, "")
        if "chat" in _open:
            _seg(_open["chat"], "tool", label)
        if label:
            _uses[label] = _uses.get(label, 0) + 1
            _today(lambda d: d["tools"].__setitem__(label, d["tools"].get(label, 0) + 1))


@_safe
def _tool_end():
    with _lock:
        if "chat" in _open:
            _close(_open["chat"], time.time())


@contextlib.contextmanager
def work(purpose, label):
    """Around one step a background job does without Qwen4, such as a research web search."""
    _work_start(purpose, label)
    try:
        yield
    finally:
        _work_end(purpose)


@_safe
def _work_start(purpose, label):
    with _lock:
        _seg(_request(purpose), "tool", label)
        _uses[label] = _uses.get(label, 0) + 1


@_safe
def _work_end(purpose):
    with _lock:
        _finish(purpose)


@_safe
def done(purpose="chat"):
    with _lock:
        _finish(purpose)


@_safe
def phone(way):
    """A Telegram message came "in" or went "out": the black hole shows it."""
    with _lock:
        _phone[way] += 1


# ---------------------------------------------------------------- today's totals (numbers only, one small row)
_day = None


def _load():
    from . import db
    return db.kv_get("brain_day")


def _save(d):
    from . import db
    db.kv_set("brain_day", d)


def _today(change=None):
    global _day
    date = config.now().strftime("%Y-%m-%d")
    with _lock:
        if _day is None:
            _day = _load() or {}
        if _day.get("date") != date:
            _day = {"date": date, "read": 0, "cached": 0, "wrote": 0, "best": 0, "first": None, "hours": [0] * 24, "tools": {}}
        if change:
            change(_day)
            _save(_day)
        return _day


# ---------------------------------------------------------------- graphics cards and memory
class _Mem(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


class _Ram(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
        (n, ctypes.c_ulonglong) for n in ("total", "avail", "ptotal", "pavail", "vtotal", "vavail", "xavail")]


_nv = {"lib": None, "cards": None}
_hw = {"t": 0.0, "gpu": [], "ram": [0, 16]}


def _cards():
    """[(handle, short name)] from the NVIDIA driver, opened once, the first time the panel is shown."""
    if _nv["cards"] is None:
        _nv["cards"] = []
        lib = ctypes.WinDLL("nvml.dll")
        if lib.nvmlInit_v2() == 0:
            n = ctypes.c_uint()
            lib.nvmlDeviceGetCount_v2(ctypes.byref(n))
            for i in range(n.value):
                h, name = ctypes.c_void_p(), ctypes.create_string_buffer(96)
                if lib.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h)) == 0:
                    lib.nvmlDeviceGetName(h, name, 96)
                    _nv["cards"].append((h, name.value.decode("ascii", "replace").replace("NVIDIA ", "").replace("GeForce ", "")))
            _nv["lib"] = lib
    return _nv["cards"]


@_safe
def _read_hw():
    r = _Ram()
    r.size = ctypes.sizeof(_Ram)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(r))
    _hw["ram"] = [round((r.total - r.avail) / 2**30, 1), round(r.total / 2**30)]
    gpu = []
    for h, name in _cards():
        m, t, p = _Mem(), ctypes.c_uint(), ctypes.c_uint()
        lib = _nv["lib"]
        lib.nvmlDeviceGetMemoryInfo(h, ctypes.byref(m))
        lib.nvmlDeviceGetTemperature(h, 0, ctypes.byref(t))
        lib.nvmlDeviceGetPowerUsage(h, ctypes.byref(p))
        gpu.append({"name": name, "used": round(m.used / 2**30, 2), "total": round(m.total / 2**30),
                    "temp": t.value, "watt": round(p.value / 1000)})
    _hw["gpu"] = gpu


def hardware():
    with _lock:
        if time.time() - _hw["t"] > 2:             # the sensors are read at most every 2 seconds
            _hw["t"] = time.time()
            _read_hw()
        return {"gpu": _hw["gpu"], "ram": _hw["ram"]}


# ---------------------------------------------------------------- one snapshot for the panel
def _pack(req, now):
    s = [[k, round(d, 2), t] for k, d, t in req["s"]]
    if req["cur"]:
        k, t, start = req["cur"]
        s.append([k, round(now - start, 2), t])
    return {"who": req["who"], "s": s}


def live():
    now = time.time()
    with _lock:
        chat = _open.get("chat")
        if chat and not chat["cur"] and now - chat["idle"] > 8:      # a chat that ended without saying so (an error)
            _finish("chat")
        busy = [r for p, r in _open.items() if r["cur"]]
        req = _open.get("chat") or _open.get("quick") or (max(busy, key=lambda r: r["cur"][2]) if busy else None)
        state, name, since, tps = "idle", "", 0, 0
        if req and not req["cur"]:
            state = "think"                                            # between two steps of a chat, a few ms
        elif req:
            state, name, start = req["cur"]
            since = now - start
            last = start
            for c in _calls.values():
                if c["req"] is req and c["ticks"]:
                    recent = [t for t in c["ticks"] if now - t < 1.5]
                    if state in ("think", "write") and recent:
                        tps = len(recent) / max(0.3, min(1.5, now - c["first"]))
                    last = max(last, c["ticks"][-1])
            if now - last > STUCK[state]:
                state = "stuck"
        d = _today()
        tools = d["tools"]
        out = {"state": state, "tool": name, "who": req["who"] if req else "", "since": round(since, 2), "tps": round(tps, 1),
               "job": _pack(req, now) if req else None, "log": [_pack(r, now) for r in _log],
               "day": {k: d[k] for k in ("read", "cached", "wrote", "best", "first", "hours")},
               "top_tool": max(tools, key=tools.get) if tools else "",
               "ctx": round(100 * _chat["ctx"] / engine.NOW["ctx"]), "phone": dict(_phone),
               "uses": dict(_uses), "asks": dict(_asks)}
    out.update(hardware())
    return out
