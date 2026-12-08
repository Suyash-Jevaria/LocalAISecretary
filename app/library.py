"""Library: "ask your sources". Full-text search (SQLite FTS5, BM25 ranking) over
- Documents\\Secretary Library  (drop PDFs, Word .docx, .txt, .md, .html files there)
- Documents\\Secretary Research (the research briefs, Markdown)
The index updates itself when files are added, changed or removed."""
import os
import re
import threading
import zipfile
from html import unescape

from . import config, db

DOCS = os.path.join(os.path.expanduser("~"), "Documents")
LIBRARY = os.path.join(DOCS, "Secretary Library")
RESEARCH = os.path.join(DOCS, "Secretary Research")
TYPES = {".pdf", ".docx", ".txt", ".md", ".html", ".htm"}
CHUNK, OVERLAP = 1400, 200
os.makedirs(LIBRARY, exist_ok=True)
os.makedirs(RESEARCH, exist_ok=True)

db.run("CREATE TABLE IF NOT EXISTS lib_files (path TEXT PRIMARY KEY, mtime REAL, size INTEGER, chunks INTEGER)")
db.run("CREATE VIRTUAL TABLE IF NOT EXISTS lib_fts USING fts5(path UNINDEXED, name UNINDEXED, part UNINDEXED, text, "
       "tokenize='porter unicode61')")
_lock = threading.Lock()


def _read(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(path).pages[:300])
    if ext == ".docx":
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
        xml = re.sub(r"</w:p>", "\n", xml)
        return unescape(re.sub(r"<[^>]+>", "", xml))
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    if ext in (".html", ".htm"):
        text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
        text = unescape(re.sub(r"<[^>]+>", " ", text))
    return text


def _chunks(text):
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    out, i = [], 0
    while i < len(text):
        end = min(len(text), i + CHUNK)
        if end < len(text):                         # end on a sentence or paragraph if one is close
            cut = max(text.rfind("\n", i + CHUNK // 2, end), text.rfind(". ", i + CHUNK // 2, end))
            end = cut + 1 if cut > 0 else end
        out.append(text[i:end].strip())
        i = max(end - OVERLAP, i + 1) if end < len(text) else end
    return [c for c in out if len(c) > 40]


def files():
    found = []
    for root in (LIBRARY, RESEARCH):
        for dirpath, _, names in os.walk(root):
            for n in names:
                if os.path.splitext(n)[1].lower() in TYPES and not n.startswith("~$"):
                    if root == RESEARCH and not n.lower().endswith(".md"):
                        continue                    # briefs exist as .md and .pdf; index the Markdown only
                    found.append(os.path.join(dirpath, n))
    return found


def refresh():
    """Re-index what changed. Quick when nothing did."""
    with _lock:
        known = {r["path"]: r for r in db.q("SELECT * FROM lib_files")}
        present = set()
        added = 0
        for p in files():
            present.add(p)
            st = os.stat(p)
            k = known.get(p)
            if k and k["mtime"] == st.st_mtime and k["size"] == st.st_size:
                continue
            try:
                parts = _chunks(_read(p))
            except Exception as e:
                config.log("library: couldn't read", os.path.basename(p), type(e).__name__)
                parts = []
            db.run("DELETE FROM lib_fts WHERE path=?", (p,))
            name = os.path.basename(p)
            for i, c in enumerate(parts):
                db.run("INSERT INTO lib_fts(path, name, part, text) VALUES(?,?,?,?)", (p, name, i + 1, c))
            db.run("INSERT INTO lib_files(path, mtime, size, chunks) VALUES(?,?,?,?) ON CONFLICT(path) DO UPDATE SET "
                   "mtime=excluded.mtime, size=excluded.size, chunks=excluded.chunks", (p, st.st_mtime, st.st_size, len(parts)))
            added += 1
        for p in set(known) - present:
            db.run("DELETE FROM lib_fts WHERE path=?", (p,))
            db.run("DELETE FROM lib_files WHERE path=?", (p,))
        if added:
            config.log(f"library: indexed {added} file(s)")


def search(query, k=8, per_file=3):
    refresh()
    words = [w for w in re.findall(r"[\w']+", query.lower()) if len(w) > 2][:14]
    if not words:
        return []
    rows = db.q("SELECT path, name, part, text, bm25(lib_fts) AS score FROM lib_fts WHERE lib_fts MATCH ? "
                "ORDER BY score LIMIT 60", (" OR ".join(f'"{w}"' for w in words),))
    out, count = [], {}
    for r in rows:
        if count.get(r["path"], 0) >= per_file:
            continue
        count[r["path"]] = count.get(r["path"], 0) + 1
        out.append({"file": r["name"], "where": "research brief" if r["path"].startswith(RESEARCH) else "library",
                    "part": r["part"], "text": r["text"]})
        if len(out) >= k:
            break
    return out


def status():
    r = db.q("SELECT COUNT(*) AS n, COALESCE(SUM(chunks),0) AS c FROM lib_files", one=True)
    return {"files": r["n"], "passages": r["c"], "library_folder": LIBRARY, "research_folder": RESEARCH}
