"""Shared local catalog. Only the desktop and its indexing process write to it."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
from collections import Counter
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}
NOTES = {".md", ".markdown", ".ellanote", ".txt"}
SUPPORTED = IMAGES | NOTES | {".pdf", ".docx", ".pptx"}
SKIP_DIRS = {"node_modules", "__pycache__", "$recycle.bin", "system volume information"}
# Match delimiters that cannot collide with text in indexed passages.
OPEN, CLOSE = "\x01", "\x02"


def home() -> Path:
    if os.getenv("ELLA_HOME"):
        return Path(os.environ["ELLA_HOME"]).absolute()
    base = Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local/share")
    return base / "ELLA Search"


def connect(readonly=False) -> sqlite3.Connection:
    path = home() / "library.sqlite"
    if readonly:
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3)
        db.execute("PRAGMA query_only=ON")
    else:
        path.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
        db = sqlite3.connect(path, timeout=10)
        db.execute("PRAGMA foreign_keys=ON")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA trusted_schema=OFF")
    return db


def initialize(db):
    if db.execute("PRAGMA user_version").fetchone()[0] > 1:
        raise RuntimeError("This index belongs to a newer release of ELLA.")
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
    BEGIN;
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS roots(
        id TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE, vault INTEGER NOT NULL,
        shared INTEGER NOT NULL DEFAULT 0, warning TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS boundaries(
        root TEXT NOT NULL REFERENCES roots ON DELETE CASCADE, path TEXT NOT NULL,
        PRIMARY KEY(root,path)
    );
    CREATE TABLE IF NOT EXISTS docs(
        id TEXT PRIMARY KEY, root TEXT NOT NULL REFERENCES roots ON DELETE CASCADE,
        rel TEXT NOT NULL, ext TEXT NOT NULL, title TEXT NOT NULL, size INTEGER NOT NULL,
        modified INTEGER NOT NULL, identity TEXT NOT NULL, digest TEXT NOT NULL DEFAULT '',
        metadata TEXT NOT NULL DEFAULT '{}', state TEXT NOT NULL DEFAULT 'pending',
        warning TEXT NOT NULL DEFAULT '', UNIQUE(root, rel)
    );
    CREATE INDEX IF NOT EXISTS by_hash ON docs(digest);
    CREATE INDEX IF NOT EXISTS by_time ON docs(modified DESC);
    CREATE TABLE IF NOT EXISTS parts(
        id INTEGER PRIMARY KEY AUTOINCREMENT, doc TEXT NOT NULL REFERENCES docs ON DELETE CASCADE,
        seq INTEGER NOT NULL, label TEXT NOT NULL, body TEXT NOT NULL,
        ocr INTEGER NOT NULL, corrected INTEGER NOT NULL DEFAULT 0, UNIQUE(doc, seq)
    );
    CREATE VIRTUAL TABLE IF NOT EXISTS lookup USING fts5(
        title, details, body, tokenize='unicode61 remove_diacritics 2', prefix='2 3'
    );
    CREATE TABLE IF NOT EXISTS links(
        doc TEXT NOT NULL REFERENCES docs ON DELETE CASCADE, target TEXT NOT NULL,
        PRIMARY KEY(doc,target)
    );
    CREATE INDEX IF NOT EXISTS targets ON links(target);
    CREATE TABLE IF NOT EXISTS corrections(
        root TEXT NOT NULL REFERENCES roots ON DELETE CASCADE,
        digest TEXT NOT NULL, seq INTEGER NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(root, digest, seq)
    );
    PRAGMA user_version=1;
    COMMIT;
    """)


def setting(db, key, default=""):
    row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def save_setting(db, key, value):
    with db:
        db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, str(value)))


def sources(db):
    return db.execute("""
        SELECT r.*, COUNT(d.id) AS total,
          COUNT(CASE WHEN d.warning!='' THEN 1 END) AS problems
        FROM roots r LEFT JOIN docs d ON d.root=r.id GROUP BY r.id ORDER BY path
    """).fetchall()


def is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def excluded(name, info):
    return (
        name.startswith((".", "~$"))
        or name.casefold() in SKIP_DIRS
        or bool(getattr(info, "st_file_attributes", 0) & 0x6)
        or is_link(info)
    )


def boundaries(db, root):
    return {Path(row[0]) for row in db.execute("SELECT path FROM boundaries WHERE root=?", (root,))}


def add_source(db, folder, vault=False):
    candidate = Path(folder).expanduser().absolute()
    if not candidate.is_dir() or is_link(candidate.lstat()):
        raise ValueError("Choose a real folder, not a shortcut or junction.")
    path = candidate.resolve()
    if path == path.parent or str(path).startswith("\\\\"):
        raise ValueError("Choose a local folder rather than an entire drive or network share.")
    if path == home().resolve() or home().resolve() in path.parents:
        raise ValueError("Choose a folder outside ELLA's index.")
    key = uuid4().hex
    with db:
        db.execute("BEGIN IMMEDIATE")
        original = sources(db)
        if any(Path(row["path"]) == path for row in original):
            raise ValueError("This folder is already indexed.")
        db.execute("INSERT INTO roots(id,path,vault) VALUES(?,?,?)", (key, str(path), int(vault)))
        for row in original:
            current = Path(row["path"])
            if path in current.parents:
                db.execute("INSERT INTO boundaries VALUES(?,?)", (key, str(current)))
            if current not in path.parents:
                continue
            # Nesting a vault inside Documents must not implicitly grant access to it.
            # Keep the exclusion on removal so the parent never silently re-shares it.
            db.execute("INSERT OR IGNORE INTO boundaries VALUES(?,?)", (row["id"], str(path)))
            for old in db.execute(
                "SELECT id,rel,digest FROM docs WHERE root=?", (row["id"],)
            ).fetchall():
                if not (current / old["rel"]).is_relative_to(path):
                    continue
                db.execute(
                    """INSERT OR IGNORE INTO corrections
                              SELECT ?,digest,seq,body FROM corrections WHERE root=? AND digest=?""",
                    (key, row["id"], old["digest"]),
                )
                drop_parts(db, old["id"])
                db.execute("DELETE FROM docs WHERE id=?", (old["id"],))
    return key


def share(db, key, enabled):
    with db:
        db.execute("UPDATE roots SET shared=? WHERE id=?", (int(enabled), key))


def drop_parts(db, key):
    db.execute("DELETE FROM lookup WHERE rowid IN (SELECT id FROM parts WHERE doc=?)", (key,))
    db.execute("DELETE FROM parts WHERE doc=?", (key,))
    db.execute("DELETE FROM links WHERE doc=?", (key,))


def remove_source(db, key):
    # Revoke first, even if deleting a large collection takes time.
    share(db, key, False)
    with db:
        db.execute(
            """DELETE FROM lookup WHERE rowid IN
            (SELECT p.id FROM parts p JOIN docs d ON p.doc=d.id WHERE d.root=?)""",
            (key,),
        )
        db.execute("DELETE FROM roots WHERE id=?", (key,))


def fingerprint(info):
    return info.st_size, info.st_mtime_ns, str(info.st_ino)


def verified_path(doc):
    """Never follow a moved source, a junction, a link, or a stale cached revision."""
    try:
        root = Path(doc["path"])
        rel = Path(doc["rel"])
        if not rel.parts or rel.is_absolute() or rel.drive or ".." in rel.parts:
            return None
        if root.resolve(strict=True) != root or is_link(root.lstat()):
            return None
        path = root
        for part in rel.parts:
            path = path / part
            info = path.lstat()
            if excluded(part, info):
                return None
        if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
            return None
        if fingerprint(info) != (doc["size"], doc["modified"], doc["identity"]):
            return None
        if path.suffix.lower() not in SUPPORTED or not path.resolve(strict=True).is_relative_to(
            root
        ):
            return None
        return path
    except (OSError, ValueError, RuntimeError):
        return None


def digest_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def obsidian_uri(path):
    return "obsidian://open?path=" + quote(path.as_posix(), safe="")


def doc_query(shared):
    sql = "SELECT d.*,r.path,r.vault,r.shared FROM docs d JOIN roots r ON r.id=d.root WHERE d.id=?"
    if shared:
        sql += " AND r.shared=1 AND r.warning='' AND d.state='ready'"
    return sql


def document(db, key, shared=False):
    row = db.execute(doc_query(shared), (key,)).fetchone()
    if row is None or not verified_path(row):
        return None
    return row


def replace_part(db, doc, seq, label, body, ocr=False):
    correction = (
        db.execute(
            "SELECT body FROM corrections WHERE root=? AND digest=? AND seq=?",
            (doc["root"], doc["digest"], seq),
        ).fetchone()
        if ocr
        else None
    )
    if correction:
        body = correction[0]
    part_id = db.execute(
        """INSERT INTO parts(doc,seq,label,body,ocr,corrected)
        VALUES(?,?,?,?,?,?)""",
        (doc["id"], seq, label, body, ocr, bool(correction)),
    ).lastrowid
    details = " ".join([doc["rel"], label, *json.loads(doc["metadata"]).get("keywords", [])])
    db.execute(
        "INSERT INTO lookup(rowid,title,details,body) VALUES(?,?,?,?)",
        (part_id, doc["title"], details, body),
    )


def correct(db, key, digest, seq, body):
    if not (0 < len(body.strip()) <= 100_000):
        raise ValueError("A correction must contain 1 to 100,000 characters.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        doc = document(db, key)
        if not doc or doc["digest"] != digest or not digest:
            raise ValueError("The document changed. Refresh before correcting it.")
        rows = db.execute(
            """SELECT p.id FROM parts p JOIN docs d ON d.id=p.doc
            WHERE d.root=? AND d.digest=? AND p.seq=? AND p.ocr=1""",
            (doc["root"], digest, seq),
        ).fetchall()
        if not rows:
            raise ValueError("That OCR page is no longer available.")
        db.execute(
            "INSERT OR REPLACE INTO corrections VALUES(?,?,?,?)", (doc["root"], digest, seq, body)
        )
        for (pid,) in rows:
            db.execute("UPDATE parts SET body=?,corrected=1 WHERE id=?", (body, pid))
            db.execute("UPDATE lookup SET body=? WHERE rowid=?", (body, pid))


def fts(text):
    terms = []
    for m in re.finditer(r'"([^"]+)"|(\S+)', text.strip()[:512]):
        word = m[1] or m[2]
        if re.search(r"[^\W_]", word):
            terms.append('"' + word.replace('"', '""') + '"' + ("" if m[1] else "*"))
        if len(terms) >= 16:
            break
    return " AND ".join(terms)


def search(db, query, *, shared=False, kind="all", limit=12, offset=0):
    """Rank passages, retaining one best match per document and per identical copy."""
    match = fts(query)
    if query.strip() and not match:
        return []
    clauses = []
    args = []
    if shared:
        clauses.extend(("r.shared=1", "r.warning=''", "d.state='ready'"))
    if kind == "ocr":
        clauses.append("p.ocr=1")
    elif kind == "notes":
        clauses.append("d.ext IN ('.md','.markdown','.txt','.ellanote')")
    if match:
        clauses.extend(("lookup MATCH ?", "rank MATCH 'bm25(8.0,3.0,1.0)'"))
        args.extend([OPEN, CLOSE, OPEN, CLOSE, match])
        fields = """snippet(lookup,2,?,?,' … ',22) excerpt,highlight(lookup,0,?,?) marked"""
        source = "lookup JOIN parts p ON p.id=lookup.rowid JOIN docs d ON d.id=p.doc"
        order = "rank"
    else:
        fields = "substr(p.body,1,220) excerpt,d.title marked"
        source = "docs d JOIN parts p ON p.doc=d.id AND p.seq=1"
        if kind == "ocr":
            source = "docs d JOIN parts p ON p.doc=d.id"
        order = "d.modified DESC,d.id,p.seq"
    sql = f"""SELECT d.*,r.path,r.vault,r.shared,p.seq,p.label,p.ocr,p.corrected,{fields}
              FROM {source} JOIN roots r ON r.id=d.root
              WHERE {" AND ".join(clauses) or "1"} ORDER BY {order}"""
    results, seen = [], set()
    for hit in db.execute(sql, args):
        identity = hit["digest"] or hit["id"]
        if identity in seen:
            continue
        if shared and not verified_path(hit):
            continue
        seen.add(identity)
        if len(seen) <= offset:
            continue
        results.append(dict(hit))
        if len(results) == limit:
            break
    return results


def backlinks(db, doc, shared=False):
    """Resolve vault-local paths. Ambiguous bare filenames never make guessed links."""
    from posixpath import normpath

    if not doc["vault"]:
        return []
    names = {}
    for row in db.execute("SELECT rel FROM docs WHERE root=? AND state='ready'", (doc["root"],)):
        rel = row["rel"].casefold()
        names[rel] = rel
    filenames = Counter(Path(rel).name for rel in names)
    result = []
    for link in db.execute(
        """SELECT d.id,d.rel,l.target FROM links l JOIN docs d ON d.id=l.doc
                           WHERE d.root=? AND d.state='ready' ORDER BY d.rel""",
        (doc["root"],),
    ):
        target = link["target"].casefold()
        if Path(target).suffix not in SUPPORTED:
            target += ".md"
        local = normpath(str(Path(link["rel"]).parent.as_posix()) + "/" + target)
        resolved = local if local in names else target
        if (
            resolved not in names
            and "/" not in target
            and filenames[target] == 1
            and Path(doc["rel"]).name.casefold() == target
        ):
            resolved = doc["rel"].casefold()
        if (
            resolved == doc["rel"].casefold()
            and link["id"] not in result
            and document(db, link["id"], shared)
        ):
            result.append(link["id"])
    return result
