"""Exercise the compiled QML on a disposable profile and two simulated child processes."""
import argparse
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time


def seed(database):
    with sqlite3.connect(database) as db:
        db.execute("INSERT INTO assistant_conversations(id,title,created_at,updated_at) VALUES('c','Synthetic design notes','2026','2026')")
        db.execute("INSERT INTO last_chat VALUES('personal','c')")
        db.executemany("""INSERT INTO assistant_messages(id,conversation_id,sequence,role,status,content,created_at)
                       VALUES(?,'c',?,?,'completed',?,'2026')""", [
            ("q", 0, "user", "How should I test the frame counter?"),
            ("a", 1, "assistant", "**Use boundary cases.** Check $2^3$.\n\n```cpp\nint count = 0;\n```\n\n|Case|Count|\n|---|---|\n|Reset|0|"),
        ])
        db.execute("INSERT INTO assistant_turn_details VALUES('a','chat','local','local','configured',0)")
        db.execute("""INSERT INTO turn_context VALUES('a','{"inputs":["local-preferences"],"pairs":0,"sources":0,"classification":"coding"}')""")
        db.execute("INSERT INTO assistant_memories(id,memory_text,created_at,updated_at) VALUES('m','Use SI units','2026','2026')")
        db.execute("INSERT INTO personal_tasks(id,title,project_id,status,deadline) VALUES('t','Review timing constraints','personal','todo','2027-01-01')")
        db.execute("INSERT INTO notices(project_id,source,due,body) VALUES('personal','Daily plan','2026-12-20','Review the counter')")
        db.execute("INSERT INTO files(id,path,name,extension,mime_type,size_bytes,status,technical_domain,subject,subtopic,location,source,author,document_type,remarks) VALUES(1,'C:/synthetic.txt','Synthetic timing report','txt','text/plain',24,0,'','','','','','','','')")
        db.execute("INSERT INTO projects(id,name) VALUES('p','Frame counter')")
    db.close()


def smoke(executable, output, pages):
    with tempfile.TemporaryDirectory(prefix="ella-smoke-") as tmp:
        root = Path(tmp)
        environment = {k:v for k,v in os.environ.items() if not k.startswith("ELLA_")}
        environment.update(ELLA_ISOLATED_SETTINGS="1", ELLA_APP_DATA_DIR=tmp,
                           ELLA_ASSISTANT_MODE="simulation", ELLA_ENGINE_MODE="simulation",
                           ELLA_ASSISTANT_PYTHON=sys.executable, ELLA_FAKE_ENGINE_PYTHON=sys.executable,
                           QT_QPA_FONTDIR=str(Path(os.environ["WINDIR"]) / "Fonts"),
                           QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
        output = output or root
        output.mkdir(exist_ok=True, parents=True)
        log = root / "logs" / "ella.log"
        for index, page in enumerate(["home", *pages]):
            screenshot = output / (page + ".png")
            command = [str(executable), "--screenshot", str(screenshot), "--screenshot-page", page]
            if index % 2:
                command.append("--screenshot-dark")
            before = time.monotonic()
            proc = subprocess.Popen(command, env=environment, cwd=executable.parent,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                if index == 0:
                    for _ in range(100):
                        if (root / "desktop.lock").exists() or proc.poll() is not None:
                            break
                        time.sleep(.01)
                    assert proc.poll() is None, "First instance failed to start"
                    second = subprocess.run(command, env=environment, cwd=executable.parent, timeout=10, capture_output=True)
                    assert second.returncode == 2, "A second instance was admitted"
                _, stderr = proc.communicate(timeout=30)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
            logs = log.read_text("utf-8", errors="replace") if log.exists() else ""
            errors = [line for line in (logs + stderr.decode(errors="replace")).splitlines()
                      if any(word in line for word in ("Error:", "failed to load component", "Unable to assign",
                                                       "Binding loop", "is not a type", "is not available", "Cannot assign",
                                                       "Cannot read property", "Cannot call method", "Failed to create component"))]
            if proc.returncode or errors or not screenshot.is_file():
                raise AssertionError(f"{page} exited {proc.returncode}\n{logs[-3000:]}\n{stderr[-1500:]!r}")
            data = screenshot.read_bytes()
            assert data.startswith(b"\x89PNG") and len(data)>5000
            w,h = struct.unpack(">II",data[16:24])
            assert w>=1024 and h>=720
            print(f"{page} {w}x{h} {time.monotonic()-before:.2f}s including capture delay",flush=True)
            if index == 0:
                seed(root / "ella.db")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--pages", nargs="+", default=["assistant","workspace","projects","routines","connections","files","memory","library","settings","tasks","chats","sources","runs"])
    args = parser.parse_args()
    smoke(args.exe.resolve(), args.output.resolve() if args.output else None, args.pages)
