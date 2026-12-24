"""Secure connections checked by Windows itself.

Python only knows the certificates that are already in Windows' list. Windows adds missing ones by itself, but only for
programs that ask Windows to do the checking. On a new PC every download failed because of that (version 5.0)."""
from . import config

STATE = {"windows": False}


def setup():
    """Call once, before anything goes online."""
    if STATE["windows"]:
        return
    try:
        import truststore
        truststore.inject_into_ssl()
        STATE["windows"] = True
    except Exception as e:                                 # an old install without it: Python's own check, as before
        config.log("net: using Python's certificate check:", type(e).__name__, e)
