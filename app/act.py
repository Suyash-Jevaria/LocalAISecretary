"""Runs when a button on an Orbitary notification is pressed (Windows opens an orbitary: link with this, no window).
It just tells the running app which button it was; the app checks the secret in the link before doing anything."""
import json
import sys
import urllib.request


def main():
    if len(sys.argv) < 2 or not sys.argv[1].lower().startswith("orbitary:"):
        return
    body = json.dumps({"link": sys.argv[1]}).encode("utf-8")
    req = urllib.request.Request("http://127.0.0.1:8195/api/toast", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=60).read()
    except Exception:
        pass


if __name__ == "__main__":
    main()
