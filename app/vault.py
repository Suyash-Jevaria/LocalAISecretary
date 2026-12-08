"""Small encrypted store for secrets (Google key + sign-in). Uses Windows DPAPI: only this Windows account on this PC can
decrypt it. Values are never logged or shown in the window."""
import ctypes
import ctypes.wintypes as wt
import json
import os

from . import config

FILE = os.path.join(config.DATA, "vault.bin")


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data):
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _crypt(data, protect):
    inp, _keep = _blob(data)
    out = _Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if protect:
        ok = fn(ctypes.byref(inp), "Secretary", None, None, None, 0x1, ctypes.byref(out))   # 0x1 = no UI
    else:
        ok = fn(ctypes.byref(inp), None, None, None, None, 0x1, ctypes.byref(out))
    if not ok:
        raise OSError("Windows couldn't " + ("encrypt" if protect else "decrypt") + " the vault")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def load():
    try:
        with open(FILE, "rb") as f:
            return json.loads(_crypt(f.read(), False).decode("utf-8"))
    except FileNotFoundError:
        return {}


def save(data):
    enc = _crypt(json.dumps(data).encode("utf-8"), True)
    tmp = FILE + ".tmp"
    with open(tmp, "wb") as f:
        f.write(enc)
    os.replace(tmp, FILE)


def get(key, default=None):
    return load().get(key, default)


def put(key, value):
    d = load()
    if value is None:
        d.pop(key, None)
    else:
        d[key] = value
    save(d)
