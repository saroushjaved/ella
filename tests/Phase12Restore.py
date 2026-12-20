"""Explicit Phase 12 crash/restart rehearsal, never registered in CTest.

From build-dev with Qt/MinGW on PATH, link the seeder:
c++.exe -std=gnu++17 -DQT_GUI_LIB -DQT_CORE_LIB -DQT_SQL_LIB -DQT_TESTLIB_LIB -DUNICODE -D_UNICODE '@CMakeFiles/ellaWorkspaceTests.dir/includes_CXX.rsp' ../tests/Phase12Restore.cpp -o p12-restore.exe '@CMakeFiles/ellaWorkspaceTests.dir/linkLibs.rsp'
Then invoke ../engine/.venv/Scripts/python.exe -I ../tests/Phase12Restore.py --interrupt-disposable-restore
"""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build-dev"
SEEDER = BUILD / "p12-restore.exe"
APPLICATION = BUILD / "appSecondBrain.exe"
START = time.monotonic()
CHECKS = 0


def evidence(event, **fields):
    print(json.dumps({"event": event, "elapsedMs": round((time.monotonic() - START) * 1000), **fields}), flush=True)


def verify(condition, label):
    global CHECKS
    if not condition:
        raise AssertionError(label)
    CHECKS += 1


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def wait_until(proc, predicate, label):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if predicate():
            return
        if proc.poll() is not None:
            break
        time.sleep(0.001)
    raise AssertionError(label)


def snapshot(database, expected, hashes, *, relocated):
    """Inspect persisted records and actual files, not application status labels."""
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        one = lambda query: db.execute(query).fetchone()[0]
        verify(one("PRAGMA integrity_check") == "ok", "integrity")
        verify(db.execute("PRAGMA foreign_key_check").fetchall() == [], "foreign keys")
        verify(one("SELECT count(*) FROM assistant_conversations") == 1, "one conversation")
        verify(one("SELECT title FROM assistant_conversations WHERE id='c'") == expected, "chat")
        verify(one("SELECT count(*) FROM assistant_messages WHERE status='completed'") == 2, "one pair")
        verify(one("SELECT content FROM assistant_messages WHERE id='a'") == expected + " answer", "answer")
        verify(one("SELECT count(*) FROM available_memories") == 1, "one active memory")
        verify(one("SELECT memory_text FROM available_memories") == expected + " memory", "memory")
        verify(one("SELECT count(*) FROM personal_tasks") == 1, "one task")
        verify(one("SELECT title FROM personal_tasks WHERE id='t'") == expected + " task", "task")
        verify(one("SELECT status FROM personal_tasks WHERE id='t'") == ("todo" if expected == "Archive" else "doing"), "task status")
        verify(one("SELECT count(*) FROM task_events") == (1 if expected == "Archive" else 2), "task history")
        verify(one("SELECT count(*) FROM notices WHERE seen=1") == 1, "one read notification")
        for table in ("library_jobs", "sync_jobs", "routines", "execution_drafts", "memory_suggestions"):
            verify(one(f"SELECT count(*) FROM {table}") == 0, "unexpected work in " + table)
        records = dict(db.execute("SELECT id,path FROM files WHERE extension='ellanote'"))
    verify(len(records) == len(hashes) == 96, "note count")
    verify(len(set(records.values())) == 96, "unique paths")
    paths = {key: Path(name) for key, name in records.items()}
    verify(all(path.parent.resolve() == database.parent / "notes" for path in paths.values()), "note confinement")
    verify(all(path.name.startswith("restored-") == relocated for path in paths.values()), "note relocation")
    verify({k: digest(v) for k, v in paths.items()} == hashes, "all note hashes")
    return sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()


def run_case(corrupt):
    case = "damaged-replay" if corrupt else "valid-replay"
    with tempfile.TemporaryDirectory(prefix="p12-restore-", dir=BUILD) as scratch:
        root = Path(scratch).resolve()
        verify(root.parent == BUILD and root.name.startswith("p12-restore-"), "temporary profile scope")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("ELLA_", "LOCALFORGE_"))}
        env.update(ELLA_ISOLATED_SETTINGS="1", ELLA_APP_DATA_DIR=str(root),
                   ELLA_ENGINE_MODE="simulation", ELLA_ASSISTANT_MODE="simulation",
                   ELLA_ASSISTANT_PYTHON=sys.executable, ELLA_FAKE_ENGINE_PYTHON=sys.executable,
                   QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
                   QT_QPA_FONTDIR=str(Path(os.environ["WINDIR"]) / "Fonts"))
        options = dict(cwd=BUILD, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        begin = time.monotonic()
        proc = subprocess.run([SEEDER, "--stage-disposable-restore"], timeout=60, **options)
        verify(proc.returncode == 0, "seeder failed")
        pending = root / "pending-restore.json"
        manifest = json.loads(pending.read_bytes())
        staged = Path(manifest["stage"]).resolve()
        verify(staged.parent == root and staged.name.startswith("restore-"), "stage confinement")
        notes = root / "notes"
        archive = root / "personal.ella-backup"
        backup_digest = digest(archive)
        with zipfile.ZipFile(archive) as zip_file:
            verify(zip_file.testzip() is None, "archive CRC")
            archived = {row["id"]: sha256(zip_file.read(f"notes/{row['id']}.md")).hexdigest()
                        for row in manifest["notes"]}
        verify(archived == {row["id"]: row["sha256"] for row in manifest["notes"]}, "archive matches stage")
        db_path = root / "ella.db"
        with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
            original_paths = {i: Path(p) for i, p in db.execute("SELECT id,path FROM files")}
        verify(all(p.parent.resolve() == notes for p in original_paths.values()), "original scope")
        current = {i: digest(path) for i, path in original_paths.items()}
        verify(len([i for i in current if current[i] != archived[i]]) == 1, "expected changed note")
        source_catalog = snapshot(db_path, "Current", current, relocated=False)
        evidence("staged", case=case, notes=len(current), backupSha256=backup_digest,
                 catalogSha256=source_catalog, stageMs=round((time.monotonic() - begin) * 1000))

        def command(label):
            return [APPLICATION, "--screenshot", root / (label + ".png"), "--screenshot-page", "home"]

        # Terminate exactly the test process after observing a published note
        # and before it can finish the database replacement. No product hooks.
        token = manifest["token"]
        first = notes / f"restored-{token}-{manifest['notes'][0]['id']}.ellanote"
        lock = root / "desktop.lock"
        then = time.monotonic()
        with subprocess.Popen(command("interrupt"), **options) as app:
            try:
                wait_until(app, first.exists, "missed copy window")
            finally:
                if app.poll() is None:
                    app.kill()
                app.wait(timeout=10)
            verify(app.returncode != 0, "process was not interrupted")
        copied = list(notes.glob("restored-*.ellanote"))
        verify(0 < len(copied) < len(current) and pending.exists(), "interruption must be mid-copy")
        verify(lock.is_file() and not (root / "interrupt.png").exists(), "stale process lock")
        verify(snapshot(db_path, "Current", current, relocated=False) == source_catalog, "original intact after interruption")
        evidence("interrupted", case=case, pid=app.pid, copied=len(copied), staleLock=True,
                 originalIntact=True, interruptMs=round((time.monotonic() - then) * 1000))
        if corrupt:
            last_id = manifest["notes"][-1]["id"]
            target = staged / "notes" / f"{last_id}.ellanote"
            verify(target.resolve().parent == staged / "notes" and target.is_file(), "tamper scope")
            with target.open("ab") as stream:
                stream.write(b"changed after staging")

        catalogs = []
        for attempt in (1, 2):
            then = time.monotonic()
            with subprocess.Popen(command(str(attempt)), **options) as app:
                try:
                    if attempt == 1:
                        wait_until(app, lambda: not pending.exists() and lock.exists(), "request was not consumed")
                        duplicate = subprocess.run(command("duplicate"), timeout=12, **options)
                        verify(duplicate.returncode == 2 and not (root / "duplicate.png").exists(),
                               "concurrent instance admitted")
                    app.wait(timeout=30)
                finally:
                    if app.poll() is None:
                        app.kill()
                        app.wait(timeout=10)
                verify(app.returncode == 0, "desktop restart failed")
            verify((root / f"{attempt}.png").read_bytes().startswith(b"\x89PNG"), "QML capture")
            verify(not pending.exists() and not staged.exists() and not lock.exists(), "residual startup state")
            snapshots = list(root.glob("ella.db.before-restore-*"))
            verify(len(snapshots) == (0 if corrupt else 1), "duplicate or missing preserved database")
            if snapshots:
                verify(snapshot(snapshots[0], "Current", current, relocated=False) == source_catalog, "preserved pre-restore state")
            verify(digest(archive) == backup_digest, "source archive changed")
            verify({i: digest(p) for i, p in original_paths.items()} == current, "original notes changed")
            expected = "Current" if corrupt else "Archive"
            catalog = snapshot(db_path, expected, current if corrupt else archived, relocated=not corrupt)
            # FileListModel schedules incremental indexing at each startup.
            # This is expected. Check completion and uniqueness per file.
            with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
                indexing = dict(db.execute("SELECT status,COUNT(*) FROM index_jobs GROUP BY status"))
                distinct_jobs = db.execute("SELECT COUNT(DISTINCT file_id) FROM index_jobs").fetchone()[0]
                linked = db.execute("""SELECT COUNT(*) FROM file_index_state s JOIN files f
                    ON f.id=s.file_id AND f.path=s.file_path WHERE s.status='indexed'""").fetchone()[0]
            verify(distinct_jobs == sum(indexing.values()) == 96, "duplicate or missing incremental index jobs")
            catalogs.append(catalog)
            residues = list(notes.glob("restored-*"))
            published = {notes / f"restored-{token}-{i}.ellanote": h for i, h in archived.items()}
            extra = [p for p in residues if corrupt or p not in published]
            unreferenced = len(extra)
            orphan_copies = sum(p in published and digest(p) == published[p] for p in extra)
            scratch_count = sum(".ellanote." in p.name for p in extra)
            evidence("reopened", case=case, launch=attempt, pid=app.pid, desktopExit=app.returncode,
                     duplicateExit=duplicate.returncode if attempt == 1 else None,
                     records=expected, snapshots=len(snapshots), catalogSha256=catalog, originalNotesIntact=True,
                     indexJobs=indexing, indexedPaths=linked, otherJobs=0, drafts=0, extraNoteFiles=unreferenced,
                     unlinkedArchiveCopies=orphan_copies, interruptedWriteTemps=scratch_count,
                     launchMs=round((time.monotonic()-then)*1000))
            if attempt == 2:
                verify(catalogs[0] == catalogs[1], "repeated restoration")
                verify(indexing == {"completed": 96} and linked == 96, "unfinished incremental index")
        evidence("case_complete", case=case, remainingExtraNoteFiles=unreferenced,
                 caseMs=round((time.monotonic() - begin) * 1000))
    verify(not root.exists(), "disposable profile cleanup")
    return unreferenced


if __name__ == "__main__":
    if sys.argv[1:] != ["--interrupt-disposable-restore"]:
        raise SystemExit("Opt-in requires --interrupt-disposable-restore")
    evidence("build", utc=datetime.now(timezone.utc).isoformat(), appSha256=digest(APPLICATION),
             coreSha256=digest(BUILD / "libellaCore.a"), seederSha256=digest(SEEDER))
    leftovers = [run_case(False), run_case(True)]
    evidence("complete", checks=CHECKS, extraNoteFiles=leftovers, status="partial" if any(leftovers) else "passed")
    raise SystemExit(2 if any(leftovers) else 0)
