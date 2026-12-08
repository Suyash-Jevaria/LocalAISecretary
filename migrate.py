"""One-time import from the old Local Secretary (read only: its files are not changed).
Imports notes / to-dos / memories, contacts, About me, every saved conversation, and two non-secret settings.
Usage: py -I migrate.py [path to LocalSecretary]   (refuses to run twice unless --force)"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import config, db  # noqa: E402

OLD = next((a for a in sys.argv[1:] if not a.startswith("--")), os.path.join(os.path.dirname(config.ROOT), "LocalSecretary"))
DATA = os.path.join(OLD, "data")


def load(name, default):
    try:
        with open(os.path.join(DATA, name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def env_value(key):
    """Reads one NON-secret setting from the old .env (time zone, home airports). Nothing else is read or printed."""
    try:
        with open(os.path.join(OLD, ".env"), encoding="utf-8") as f:
            for line in f:
                if line.startswith(key + "="):
                    return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return None


def main():
    if db.kv_get("migrated") and "--force" not in sys.argv:
        print("Already imported. Use --force to import again (it would duplicate items).")
        return
    counts = {}

    notes = load("notes.json", [])
    for n in sorted(notes, key=lambda n: n.get("id", 0)):
        kind = n.get("kind") or "todo"
        cols = {"id": n.get("id"), "kind": kind, "text": n.get("text", ""), "done": 1 if n.get("done") else 0,
                "created": n.get("created") or config.now().strftime("%Y-%m-%d %H:%M"), "due": n.get("due"),
                "remind_at": n.get("remind_at"), "until": n.get("until"), "completed": n.get("completed")}
        cols = {k: v for k, v in cols.items() if v not in (None, "")}
        keys = list(cols)
        db.run(f"INSERT OR IGNORE INTO notes({','.join(keys)}) VALUES({','.join('?' * len(keys))})", [cols[k] for k in keys])
    counts["notes, to-dos and memories"] = len(notes)

    contacts = load("contacts.json", [])
    for c in contacts:
        db.save_contact(c["name"], c["number"], c.get("aliases") or [])
    counts["contacts"] = len(contacts)

    try:
        with open(os.path.join(DATA, "about_me.txt"), encoding="utf-8") as f:
            about = f.read().strip()
    except OSError:
        about = ""
    if about:
        db.kv_set("about", about[:6000])
    counts["about me lines"] = len([l for l in about.splitlines() if l.strip()])

    conv = load("conversations.json", {})
    def order(k):
        m = re.search(r"-(\d+)$", k)
        return int(m.group(1)) if m else 0
    n_msgs = 0
    sess = 0
    for sess, key in enumerate(sorted(conv, key=order), start=1):
        for m in conv[key]:
            tools = m.get("tools")
            db.add_message("user" if m.get("role") == "user" else "assistant", m.get("text", ""), m.get("source") or "app",
                           tools=tools if tools else None, ts=m.get("ts"), sess=sess)
            n_msgs += 1
    if sess:
        db.kv_set("session", sess)            # the most recent old conversation continues in the new app
    counts["conversation messages"] = n_msgs
    counts["conversations"] = sess

    tz = env_value("TIMEZONE")
    label = {"America/Los_Angeles": "Pacific", "America/Denver": "Mountain", "America/Phoenix": "Arizona",
             "America/Chicago": "Central", "America/New_York": "Eastern"}.get(tz or "", None)
    if label:
        config.save_setting("tz_label", label)
    ha = env_value("HOME_AIRPORTS")
    if ha:
        config.save_setting("home_airports", ha)

    db.kv_set("migrated", config.now().isoformat())
    for k, v in counts.items():
        print(f"imported {v} {k}")


if __name__ == "__main__":
    main()
