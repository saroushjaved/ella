"""Short-lived local scan. Durable pending rows survive power loss or cancellation."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path
from uuid import uuid4

from . import catalog as cat
from .documents import extract


def discover(source, excluded=()):
    """Do not infer deletions from a partial or inaccessible tree."""
    root = Path(source["path"])
    if not root.is_dir() or cat.is_link(root.lstat()) or root.resolve(strict=True) != root:
        raise OSError("Source offline")
    entries = {}
    stack = [root]
    private = cat.home().resolve()
    while stack:
        folder = stack.pop()
        with os.scandir(folder) as children:
            for item in children:
                try:
                    info = os.stat(item.path, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if cat.excluded(item.name, info):
                    continue
                path = Path(item.path)
                if item.is_dir(follow_symlinks=False):
                    if path != private and path not in excluded:
                        stack.append(path)
                elif (
                    item.is_file(follow_symlinks=False)
                    and info.st_nlink <= 1
                    and path.suffix.lower() in cat.SUPPORTED
                ):
                    entries[path.relative_to(root).as_posix()] = cat.fingerprint(info)
    return entries


def reconcile(db, root, entries, full=False, excluded=frozenset()):
    """Insert filenames first. Retain the ID of a uniquely moved file."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM roots WHERE id=?", (root,)).fetchone():
            return
        if excluded != cat.boundaries(db, root):
            return
        db.execute("UPDATE roots SET warning='' WHERE id=? AND warning!=''", (root,))
        known = {
            row["rel"]: row
            for row in db.execute(
                "SELECT id,rel,size,modified,identity FROM docs WHERE root=?", (root,)
            )
        }
        absent = known.keys() - entries.keys()
        moved = {
            (known[name]["size"], known[name]["modified"], known[name]["identity"]): known[name]
            for name in absent
            if known[name]["identity"] != "0"
        }
        used = set()
        for rel, stamp in entries.items():
            row = known.get(rel)
            if row and stamp == (row["size"], row["modified"], row["identity"]) and not full:
                continue
            if row is None:
                row = moved.pop(stamp, None)
            if row:
                used.add(row["id"])
                cat.drop_parts(db, row["id"])
            key = row["id"] if row else uuid4().hex
            path = Path(rel)
            db.execute(
                """INSERT INTO docs(id,root,rel,ext,title,size,modified,identity)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                rel=excluded.rel,ext=excluded.ext,title=excluded.title,size=excluded.size,
                modified=excluded.modified,identity=excluded.identity,state='pending',
                digest='',warning='',metadata='{}'""",
                (key, root, rel, path.suffix.lower(), path.name, *stamp),
            )
            pending = db.execute("SELECT * FROM docs WHERE id=?", (key,)).fetchone()
            cat.replace_part(db, pending, 1, "Indexing", "")
        for name in absent:
            key = known[name]["id"]
            if key not in used:
                cat.drop_parts(db, key)
                db.execute("DELETE FROM docs WHERE id=?", (key,))


def index_one(db, row, mode, notify):
    if not db.execute("SELECT 1 FROM docs WHERE id=? AND state='pending'", (row["id"],)).fetchone():
        return
    path = cat.verified_path(row)
    if path is None:
        return
    doc = dict(row)
    doc["state"] = "ready"
    try:
        doc["digest"] = cat.digest_file(path)
        content = extract(path, mode, notify)
        doc["metadata"] = json.dumps(content.details(), ensure_ascii=False)
        doc["title"] = content.title or path.name
        doc["warning"] = " ".join(content.warnings[:3])[:600]
    except Exception as exc:
        doc["state"] = "error"
        doc["warning"] = "Cannot read this file. Check its format, access or password."
        if isinstance(exc, ValueError) and type(exc) is ValueError:
            doc["warning"] = str(exc)[:240]
        content = None
    if not cat.verified_path(doc):
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        updated = db.execute(
            """UPDATE docs SET title=?,metadata=?,warning=?,state=?,digest=?
           WHERE id=? AND state='pending' AND modified=? AND identity=? AND size=? AND rel=?""",
            tuple(
                doc[k]
                for k in (
                    "title",
                    "metadata",
                    "warning",
                    "state",
                    "digest",
                    "id",
                    "modified",
                    "identity",
                    "size",
                    "rel",
                )
            ),
        )
        if not updated.rowcount:
            return
        cat.drop_parts(db, doc["id"])
        if content is None:
            cat.replace_part(db, doc, 1, "Unavailable", "")
            return
        for seq, part in enumerate(content.parts, 1):
            cat.replace_part(db, doc, seq, part.label, part.text, part.ocr)
        db.executemany(
            "INSERT INTO links(doc,target) VALUES(?,?)",
            [(doc["id"], target) for target in content.links],
        )


def scan(db, report=lambda *args: None, full=False):
    mode = cat.setting(db, "ocr", "auto")
    for root in cat.sources(db):
        try:
            excluded = cat.boundaries(db, root["id"])
            entries = discover(root, excluded)
        except OSError:
            with db:
                db.execute(
                    "UPDATE roots SET warning='Folder unavailable. Check access and reconnect.' WHERE id=?",
                    (root["id"],),
                )
            continue
        reconcile(db, root["id"], entries, full, excluded)
    jobs = db.execute("""SELECT d.*,r.path FROM docs d JOIN roots r ON r.id=d.root
                       WHERE r.warning='' AND d.state='pending'
                       ORDER BY d.ext IN ('.pdf','.bmp','.png','.jpg','.jpeg','.webp','.tif','.tiff'),
                       d.size""").fetchall()
    for i, row in enumerate(jobs):
        report(i, len(jobs), 0, 0)
        index_one(db, row, mode, lambda page, count, i=i: report(i, len(jobs), page, count))
    report(len(jobs), len(jobs), 0, 0)


def main():
    # OCR model files and recognition are local, including on first use.
    def offline(event, _args):
        if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
            raise PermissionError("Network access is disabled for local indexing.")

    sys.addaudithook(offline)
    db = cat.connect()
    try:
        scan(db, lambda *args: print(*args, flush=True), full="--full" in sys.argv)
    except sqlite3.Error:
        print("Index update failed. Check free disk space and retry.", file=sys.stderr)
        return 1
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
