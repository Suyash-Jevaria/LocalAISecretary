"""SQLite storage: conversation, notes/to-dos/memories, contacts, small key-values. Full-text search (FTS5) over all of it,
so the Secretary can look up anything said or saved, not just the recent conversation."""
import json
import re
import sqlite3
import threading

from . import config

_lock = threading.RLock()
_con = sqlite3.connect(config.DB_FILE, check_same_thread=False, isolation_level=None)
_con.row_factory = sqlite3.Row
_con.execute("PRAGMA journal_mode=WAL")
_con.executescript("""
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY, session INTEGER NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL,
  source TEXT DEFAULT 'app', ts TEXT NOT NULL, tools TEXT DEFAULT NULL);
CREATE INDEX IF NOT EXISTS messages_session ON messages(session, id);
CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(text, content='messages', content_rowid='id', tokenize='porter unicode61');
CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
  INSERT INTO messages_fts(rowid, text) VALUES (new.id, new.text); END;
CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
  INSERT INTO messages_fts(messages_fts, rowid, text) VALUES ('delete', old.id, old.text); END;

CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, text TEXT NOT NULL, done INTEGER DEFAULT 0, created TEXT NOT NULL,
  due TEXT, remind_at TEXT, until TEXT, completed TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(text, content='notes', content_rowid='id', tokenize='porter unicode61');
CREATE TRIGGER IF NOT EXISTS notes_ai AFTER INSERT ON notes BEGIN
  INSERT INTO notes_fts(rowid, text) VALUES (new.id, new.text); END;
CREATE TRIGGER IF NOT EXISTS notes_ad AFTER DELETE ON notes BEGIN
  INSERT INTO notes_fts(notes_fts, rowid, text) VALUES ('delete', old.id, old.text); END;
CREATE TRIGGER IF NOT EXISTS notes_au AFTER UPDATE OF text ON notes BEGIN
  INSERT INTO notes_fts(notes_fts, rowid, text) VALUES ('delete', old.id, old.text);
  INSERT INTO notes_fts(rowid, text) VALUES (new.id, new.text); END;

CREATE TABLE IF NOT EXISTS contacts (name TEXT PRIMARY KEY, number TEXT NOT NULL, aliases TEXT DEFAULT '[]');
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
-- Changes to Calendar / Gmail wait here until the user presses Approve (status: waiting | done | cancelled | failed).
CREATE TABLE IF NOT EXISTS actions (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, args TEXT NOT NULL, summary TEXT NOT NULL, details TEXT DEFAULT '',
  status TEXT NOT NULL DEFAULT 'waiting', created TEXT NOT NULL, result TEXT DEFAULT NULL);

-- Autopilot: which app/window was in front and for how long (one row per stretch), and the new screen text it read.
CREATE TABLE IF NOT EXISTS activity (
  id INTEGER PRIMARY KEY, start TEXT NOT NULL, end TEXT NOT NULL, app TEXT NOT NULL, title TEXT NOT NULL,
  seconds INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS activity_start ON activity(start);
CREATE TABLE IF NOT EXISTS screen_notes (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, app TEXT NOT NULL, title TEXT NOT NULL, text TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS screen_fts USING fts5(text, content='screen_notes', content_rowid='id', tokenize='porter unicode61');
CREATE TRIGGER IF NOT EXISTS screen_ai AFTER INSERT ON screen_notes BEGIN
  INSERT INTO screen_fts(rowid, text) VALUES (new.id, new.text); END;
CREATE TRIGGER IF NOT EXISTS screen_ad AFTER DELETE ON screen_notes BEGIN
  INSERT INTO screen_fts(screen_fts, rowid, text) VALUES ('delete', old.id, old.text); END;
-- Learned habits (proposed -> the user confirms or rejects; only confirmed ones are used) and the taps they learn from.
CREATE TABLE IF NOT EXISTS habits (
  id INTEGER PRIMARY KEY, key TEXT UNIQUE, text TEXT NOT NULL, rule TEXT NOT NULL, evidence TEXT DEFAULT '',
  status TEXT NOT NULL DEFAULT 'proposed', created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, finding INTEGER, kind TEXT NOT NULL, details TEXT DEFAULT '{}');
-- Autopilot findings (scheduling questions, events, deadlines, tasks). key stops the same thing being raised twice.
CREATE TABLE IF NOT EXISTS findings (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, details TEXT NOT NULL,
  key TEXT UNIQUE, status TEXT NOT NULL DEFAULT 'new');
""")


def due_reminders():
    """Open to-dos whose reminder time has come and that haven't pinged yet."""
    now = config.now()
    out = []
    for n in q("SELECT * FROM notes WHERE remind_at IS NOT NULL AND reminded=0 AND done=0"):
        try:
            from datetime import datetime
            when = datetime.fromisoformat(n["remind_at"])
            when = when if when.tzinfo else when.replace(tzinfo=now.tzinfo)
        except ValueError:
            continue
        if when <= now:
            n["when"] = when
            out.append(n)
    return out


def add_action(kind, args, summary, details=""):
    aid = run("INSERT INTO actions(kind, args, summary, details, created) VALUES(?,?,?,?,?)",
              (kind, json.dumps(args, ensure_ascii=False), summary, details, config.now().strftime("%Y-%m-%d %H:%M:%S")))
    return action(aid)


def action(aid):
    r = q("SELECT * FROM actions WHERE id=?", (aid,), one=True)
    if r:
        r["args"] = json.loads(r["args"])
    return r


def waiting_actions():
    rows = q("SELECT * FROM actions WHERE status='waiting' ORDER BY id")
    for r in rows:
        r["args"] = json.loads(r["args"])
    return rows


def claim_action(aid):
    """Atomically move a waiting action to 'running'. True for exactly one caller, so one click runs it at most once."""
    with _lock:
        return _con.execute("UPDATE actions SET status='running' WHERE id=? AND status='waiting'", (aid,)).rowcount == 1


def set_action(aid, status, result=None):
    run("UPDATE actions SET status=?, result=? WHERE id=?", (status, result, aid))


def q(sql, args=(), one=False):
    with _lock:
        cur = _con.execute(sql, args)
        rows = [dict(r) for r in cur.fetchall()]
    return (rows[0] if rows else None) if one else rows


def run(sql, args=()):
    with _lock:
        return _con.execute(sql, args).lastrowid


if "reminded" not in {r["name"] for r in q("PRAGMA table_info(notes)")}:
    # Timed to-do reminders: 1 once the ping went out. Ones already past when this was added count as sent, so moving
    # from the old Secretary doesn't fire a pile of stale reminders.
    run("ALTER TABLE notes ADD COLUMN reminded INTEGER DEFAULT 0")
    run("UPDATE notes SET reminded=1 WHERE remind_at IS NOT NULL AND remind_at < ?", (config.now().isoformat(),))


def kv_get(key, default=None):
    r = q("SELECT value FROM kv WHERE key=?", (key,), one=True)
    return json.loads(r["value"]) if r else default


def kv_set(key, value):
    run("INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, json.dumps(value, ensure_ascii=False)))


# ---- conversation
def session():
    return kv_get("session", 1)


def new_session():
    kv_set("session", session() + 1)


def add_message(role, text, source="app", tools=None, ts=None, sess=None):
    return run("INSERT INTO messages(session, role, text, source, ts, tools) VALUES(?,?,?,?,?,?)",
               (sess or session(), role, text, source, ts or config.now().strftime("%Y-%m-%d %H:%M"),
                json.dumps(tools) if tools is not None else None))


def messages(sess=None, limit=200):
    rows = q("SELECT * FROM messages WHERE session=? ORDER BY id DESC LIMIT ?", (sess or session(), limit))
    for r in rows:
        r["tools"] = json.loads(r["tools"]) if r["tools"] else None
    return rows[::-1]


# ---- notes / to-dos / memories ("profile")
def notes(kind=None, include_done=False):
    sql, args = "SELECT * FROM notes WHERE 1=1", []
    if kind:
        sql += " AND kind=?"
        args.append(kind)
    if not include_done:
        sql += " AND done=0"
    return q(sql + " ORDER BY id", args)


def note(nid):
    return q("SELECT * FROM notes WHERE id=?", (nid,), one=True)


def add_note(kind, text, **extra):
    cols = {"kind": kind, "text": text, "done": 0, "created": config.now().strftime("%Y-%m-%d %H:%M")}
    cols.update({k: v for k, v in extra.items() if v not in (None, "")})
    keys = list(cols)
    nid = run(f"INSERT INTO notes({','.join(keys)}) VALUES({','.join('?' * len(keys))})", [cols[k] for k in keys])
    return note(nid)


def update_note(nid, **cols):
    sets = ", ".join(f"{k}=?" for k in cols)
    run(f"UPDATE notes SET {sets} WHERE id=?", [*cols.values(), nid])
    return note(nid)


def delete_note(nid):
    run("DELETE FROM notes WHERE id=?", (nid,))


# ---- contacts
def contacts():
    rows = q("SELECT * FROM contacts ORDER BY name")
    for r in rows:
        r["aliases"] = json.loads(r["aliases"] or "[]")
    return rows


def save_contact(name, number, aliases=()):
    run("INSERT INTO contacts(name, number, aliases) VALUES(?,?,?) ON CONFLICT(name) DO UPDATE SET number=excluded.number, "
        "aliases=excluded.aliases", (name, number, json.dumps(list(aliases))))


# ---- long-term memory search
def _fts_query(text):
    words = [w for w in re.findall(r"[\w']+", text.lower()) if len(w) > 1][:12]
    return " OR ".join(f'"{w}"' for w in words)


def search(text, limit=12):
    """Ranked hits from everything ever said in chat and every note, to-do and memory (done ones included)."""
    fq = _fts_query(text)
    if not fq:
        return []
    with _lock:
        msgs = [dict(r) for r in _con.execute(
            "SELECT m.id, m.role, m.ts, m.session, snippet(messages_fts, 0, '[', ']', ' ... ', 24) AS snip, bm25(messages_fts) AS score "
            "FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid WHERE messages_fts MATCH ? ORDER BY score LIMIT ?",
            (fq, limit))]
        nts = [dict(r) for r in _con.execute(
            "SELECT n.id, n.kind, n.created AS ts, n.done, snippet(notes_fts, 0, '[', ']', ' ... ', 24) AS snip, bm25(notes_fts) AS score "
            "FROM notes_fts JOIN notes n ON n.id = notes_fts.rowid WHERE notes_fts MATCH ? ORDER BY score LIMIT ?",
            (fq, limit))]
    hits = [{"from": "chat", "who": "user" if m["role"] == "user" else "secretary", "when": m["ts"], "text": m["snip"],
             "score": m["score"]} for m in msgs]
    hits += [{"from": n["kind"] + (" (done)" if n["done"] else ""), "id": n["id"], "when": n["ts"], "text": n["snip"],
              "score": n["score"]} for n in nts]
    hits.sort(key=lambda h: h["score"])
    for h in hits:
        del h["score"]
    return hits[:limit]
