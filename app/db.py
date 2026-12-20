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
    """Always a number no chat has used, so after reopening an old chat a new one can't run into a later one."""
    with _lock:
        kv_set("session", max(session(), q("SELECT MAX(session) n FROM messages", one=True)["n"] or 0) + 1)


VIEW = {"session": None, "limit": 120}     # a reopened chat shows enough messages to reach the one that was searched for


def open_session(sid, mid=None):
    """Make a past chat the current one; mid = a message that has to be in view."""
    if not q("SELECT 1 FROM messages WHERE session=? LIMIT 1", (sid,), one=True):
        raise ValueError("That chat isn't there anymore.")
    back = q("SELECT COUNT(*) n FROM messages WHERE session=? AND id>=?", (sid, mid), one=True)["n"] if mid else 0
    VIEW.update(session=sid, limit=max(120, min(back + 10, 1500)))
    kv_set("session", sid)


def rename_session(sid, title):
    titles = kv_get("chat_titles", {}) or {}
    titles.pop(str(sid), None)
    if title.strip():
        titles[str(sid)] = " ".join(title.split())[:80]
    kv_set("chat_titles", titles)


def past_chats(query="", limit=100):
    """The chats (newest first), or with words only those that have all of them, in their name or in one message."""
    titles = kv_get("chat_titles", {}) or {}
    words = re.findall(r"\w+", query.lower())[:12]
    if query.strip() and not words:
        return {"chats": [], "total": 0}
    hits = {}
    if words:
        rows = q("SELECT m.id, m.session, m.role, snippet(messages_fts, 0, char(2), char(3), ' ... ', 18) AS snip "
                 "FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid WHERE messages_fts MATCH ? ORDER BY m.id DESC",
                 (" ".join(f'"{w}"*' for w in words),))
        for r in rows:
            h = hits.setdefault(r["session"], {"mid": r["id"], "snip": r["snip"], "who": r["role"], "hits": 0})
            h["hits"] += 1
        for sid, t in titles.items():
            if all(w in t.lower() for w in words):
                hits.setdefault(int(sid), {"mid": None, "snip": "", "who": "", "hits": 0})
    chats = q("SELECT session AS id, COUNT(*) AS n, MIN(id) AS first, MAX(id) AS last FROM messages GROUP BY session ORDER BY last DESC")
    if words:
        chats = [c for c in chats if c["id"] in hits]
    total, cur = len(chats), session()
    for c in chats[:limit]:
        m = q("SELECT substr(text, 1, 200) t FROM messages WHERE session=? AND role='user' ORDER BY id LIMIT 1", (c["id"],), one=True) \
            or q("SELECT substr(text, 1, 200) t FROM messages WHERE id=?", (c["first"],), one=True)
        c["title"] = titles.get(str(c["id"])) or " ".join(m["t"].split())[:80]
        c["ts"] = q("SELECT ts FROM messages WHERE id=?", (c["last"],), one=True)["ts"]
        c["current"] = c["id"] == cur
        c.update(hits.get(c["id"], {}))
    return {"chats": chats[:limit], "total": total}


def add_message(role, text, source="app", tools=None, ts=None, sess=None):
    return run("INSERT INTO messages(session, role, text, source, ts, tools) VALUES(?,?,?,?,?,?)",
               (sess or session(), role, text, source, ts or config.now().strftime("%Y-%m-%d %H:%M"),
                json.dumps(tools) if tools is not None else None))


def messages(sess=None, limit=200, before=None):
    rows = q("SELECT * FROM messages WHERE session=? AND id<? ORDER BY id DESC LIMIT ?",
             (sess or session(), before or 9223372036854775807, limit))
    for r in rows:
        r["tools"] = json.loads(r["tools"]) if r["tools"] else None
    return rows[::-1]


# ---- notes / to-dos / memories ("profile")
# Alternative replies are local to a message and disappear with it.
_con.executescript("""
CREATE TABLE IF NOT EXISTS chat_versions (
    message_id INTEGER PRIMARY KEY, selected INTEGER NOT NULL, variants TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS chat_versions_delete AFTER DELETE ON messages BEGIN
    DELETE FROM chat_versions WHERE message_id=old.id;
END;
CREATE TRIGGER IF NOT EXISTS chat_text_index AFTER UPDATE OF text ON messages BEGIN
    INSERT INTO messages_fts(messages_fts,rowid,text) VALUES('delete',old.id,old.text);
    INSERT INTO messages_fts(rowid,text) VALUES(new.id,new.text);
END;
""")


def chat_view():
    with _lock:
        rows = messages(limit=VIEW["limit"] if VIEW["session"] == session() else 120)
        if rows:
            meta = {r["message_id"]: r for r in q(
                "SELECT message_id, selected, json_array_length(variants) AS total FROM chat_versions "
                "WHERE message_id BETWEEN ? AND ?", (rows[0]["id"], rows[-1]["id"]))}
            for row in rows:
                row.update(meta.get(row["id"], {}))
        return rows


def target_turn(uid):
    pair = q("SELECT * FROM messages WHERE session=? AND id>=? ORDER BY id LIMIT 2", (session(), uid))
    if (len(pair) != 2 or pair[0]["id"] != uid or pair[0]["role"] != "user"
            or pair[1]["role"] != "assistant" or any(m["source"] != "app" for m in pair)):
        raise ValueError("This turn is no longer available.")
    return pair


def _version(mid, index=None, extra=None):
    row = q("SELECT * FROM messages WHERE session=? AND id=? AND role='assistant' AND source='app'",
            (session(), mid), one=True)
    if not row:
        raise ValueError("Reply unavailable.")
    saved = q("SELECT variants FROM chat_versions WHERE message_id=?", (mid,), one=True)
    versions = json.loads(saved["variants"]) if saved else [
        [row["text"], row["tools"], kv_get("chat_cutoff") == mid]]
    if extra is not None:
        index = len(versions)
        versions.append(extra)
    if type(index) is not int or not 0 <= index < len(versions):
        raise ValueError("Version unavailable.")
    text, labels, truncated = versions[index]
    run("INSERT OR REPLACE INTO chat_versions VALUES(?,?,?)", (mid, index, json.dumps(versions)))
    run("UPDATE messages SET text=?, tools=? WHERE id=?", (text, labels, mid))
    if messages(limit=1)[0]["id"] == mid:
        kv_set("chat_cutoff", mid if truncated else None)
    return mid


def chat_commit(job, text="", reply="", labels=None, truncated=False):
    # Validate before deleting. An error or a cancelled empty turn leaves history intact.
    with _lock:
        _con.execute("BEGIN IMMEDIATE")
        try:
            if job.get("select_id"):
                mid = _version(job["select_id"], job["index"])
            else:
                if job.get("target"):
                    user, answer = target_turn(job["target"])
                    if (user, answer) != tuple(job["pair"]) or messages(limit=1)[0]["id"] != job["last_id"]:
                        raise ValueError("History changed. Please retry.")
                if job.get("mode") == "retry":
                    mid = _version(answer["id"], extra=[reply, json.dumps(labels) if labels else answer["tools"], truncated])
                else:
                    if job.get("mode") == "edit":
                        run("DELETE FROM messages WHERE session=? AND id>=?", (session(), user["id"]))
                    add_message("user", text, job["source"], ts=job.get("ts"))
                    mid = add_message("assistant", reply, job["source"], tools=labels)
                    kv_set("chat_cutoff", mid if truncated else None)
            _con.execute("COMMIT")
            return mid
        except Exception:
            _con.execute("ROLLBACK")
            raise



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
