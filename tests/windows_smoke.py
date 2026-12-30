"""Run with the packaged Windows runtime on a disposable test PC.

No checkout imports, developer tools, registry changes or existing user files needed.
All operations use a fresh profile and newly generated documents.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import tomllib
from contextlib import closing
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def expect(condition, description):
    if not condition:
        raise RuntimeError(description)
    print("PASS", description, flush=True)


def smoke(base):
    from PySide6.QtCore import QProcess

    from ella import catalog as c
    from ella import platforms
    from ella.__main__ import application
    from ella.desktop import Palette
    from ella.preview import Preview
    from ella.settings import Settings

    def wait(condition, deadline=40):
        end = time.monotonic() + deadline
        while time.monotonic() < end:
            app.processEvents()
            if condition():
                return
            time.sleep(0.015)
        raise TimeoutError("Desktop, scanner or preview timed out")

    runtime = Path(sys.executable).parent
    expect(
        platforms.BUNDLED and Path(c.__file__).is_relative_to(runtime), "private packaged runtime"
    )
    profile = base / "app"
    os.environ["ELLA_HOME"] = str(profile)
    folder = base / "test notes"
    vault = folder / "Research & 资料"
    vault.mkdir(parents=True)
    (folder / "unshared.md").write_text("privateword", encoding="utf-8")
    (vault / ".obsidian").mkdir()
    (vault / ".obsidian" / "secret.txt").write_text("neverindexed")
    note = vault / "résumé.md"
    note.write_text(
        "---\naliases: [notebook]\n---\n# Heading\nTurning radius #motion", encoding="utf-8"
    )
    (vault / "Links.md").write_text("See [[résumé#Heading]]", encoding="utf-8")
    scan = vault / "Drawing.png"
    image = Image.new("RGB", (995, 200), "white")
    ImageDraw.Draw(image).text(
        (20, 40), "Circuit board 842", fill="black", font=ImageFont.load_default(size=82)
    )
    image.save(scan)
    image.save(vault / "page.pdf", "PDF")
    (vault / "damaged.docx").write_bytes(b"bad office file")
    original = c.digest_file(scan)
    app = application()
    with closing(c.connect()) as db:
        c.initialize(db)
        c.add_source(db, folder)
        key = c.add_source(db, vault, True)
        desk = Palette(db)
        desk.summon()
        try:
            wait(
                lambda: (
                    db.execute("SELECT COUNT(*) FROM docs WHERE state!='pending'").fetchone()[0]
                    == 6
                ),
                150,
            )
            wait(lambda: desk.worker.state() == QProcess.NotRunning)
            expect(
                not desk.scan_error and not c.search(db, "neverindexed"),
                "automatic scan and hidden exclusions",
            )
            desk.query.setText("noteb")
            wait(lambda: desk.ready == desk.serial and desk.results.count() == 1)
            selected = desk.selected()
            expect(
                selected is not None and c.verified_path(selected[0]) == note,
                "search window and Unicode path",
            )
            expect(
                {d["ext"] for d in c.search(db, "842", kind="ocr")} == {".png", ".pdf"},
                "first-use offline OCR for image and PDF",
            )
            expect(c.search(db, "damaged")[0]["state"] == "error", "corrupt document isolated")
            photo = c.search(db, "Drawing.png")[0]
            preview = Preview(desk, c.document(db, photo["id"]), 1, "842")
            preview.show()
            wait(lambda: preview.picture is not None)
            preview.edit.click()
            preview.text.setPlainText("Circuit board 842 manuallycorrected")
            preview.edit.click()
            preview.reject()
            expect(
                c.search(db, "manuallycorrected")[0]["corrected"]
                and c.digest_file(scan) == original,
                "correction saved without changing original",
            )
            settings = Settings(desk)
            settings.show()
            settings.tabs.setCurrentIndex(2)
            config = json.loads(settings.config.toPlainText())["mcpServers"]["ella"]
            settings.client.setCurrentIndex(1)
            expect(
                tomllib.loads(settings.config.toPlainText())["mcp_servers"]["ella"] == config,
                "both generated client configurations",
            )
            check_mcp(settings, key, config, app)
            settings.close()
            new = note.rename(vault / "moved note.md")
            desk.scan()
            wait(lambda: desk.worker.state() == QProcess.NotRunning)
            expect(c.verified_path(c.search(db, "Turning")[0]) == new, "incremental rename")
            new.unlink()
            desk.scan()
            wait(lambda: desk.worker.state() == QProcess.NotRunning)
            expect(not c.search(db, "Turning"), "deletion")
        finally:
            desk.shutdown()
            desk.hide()
    with closing(c.connect(readonly=True)) as db:
        expect(c.search(db, "manuallycorrected")[0]["corrected"], "persistent transcript")
        expect(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "SQLite integrity")


def check_mcp(settings, key, config, app):
    env = {**os.environ, **config.get("env", {})}
    proc = subprocess.Popen(
        [config["command"], *config["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env
    )
    ident = 0

    def rpc(method, params, notify=False):
        nonlocal ident
        ident += 1
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            msg["id"] = ident
        proc.stdin.write(json.dumps(msg).encode() + b"\n")
        proc.stdin.flush()
        if not notify:
            reply = json.loads(proc.stdout.readline())
            if reply["id"] != ident or "error" in reply:
                raise ValueError("Unexpected MCP response")
            return reply["result"]

    def invoke(name, **args):
        result = rpc("tools/call", {"name": name, "arguments": args})
        if result["isError"]:
            return None
        return json.loads(result["content"][0]["text"])

    from PySide6.QtCore import Qt

    try:
        rpc(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "clientInfo": {"name": "ELLA test", "version": "1"},
                "capabilities": {},
            },
        )
        rpc("notifications/initialized", {}, True)
        expect(len(rpc("tools/list", {})["tools"]) == 9, "stdio initialization and tool discovery")
        expect(invoke("list_sources")["items"] == [], "MCP off by default")
        item = next(
            i
            for i in range(settings.shared.count())
            if settings.shared.item(i).data(Qt.UserRole) == key
        )
        settings.shared.item(item).setCheckState(Qt.Checked)
        app.processEvents()
        expect(
            not invoke("search_documents", query="privateword")["items"],
            "private folder stays private",
        )
        row = invoke("search_notes", query="radius")["items"][0]
        doc = {"document_id": row["document_id"]}
        expect(row["file"] == "résumé.md" and "Heading" in row["location"], "citation and Unicode")
        expect(
            invoke("search_handwriting", query="manuallycorrected")["items"][0]["corrected"],
            "OCR search",
        )
        expect(invoke("get_backlinks", **doc)["items"][0]["file"] == "Links.md", "vault backlink")
        expect(
            invoke("get_document_metadata", **doc)["properties"]["aliases"] == ["notebook"],
            "frontmatter",
        )
        for name, extra in [
            ("read_document", {}),
            ("parse_document", {}),
            ("read_page", {"page": 1}),
        ]:
            expect("radius" in invoke(name, **doc, **extra)["parts"][0]["text"], name)
        settings.shared.item(item).setCheckState(Qt.Unchecked)
        app.processEvents()
        expect(invoke("read_document", **doc) is None, "revocation while connected")
    finally:
        proc.stdin.close()
        if proc.wait(timeout=20):
            raise RuntimeError("MCP server failed")


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("This test requires the packaged Windows runtime.")
    os.environ["PATH"] = os.pathsep.join(
        [str(Path(os.environ["SystemRoot"]) / "System32"), os.environ["SystemRoot"]]
    )
    with tempfile.TemporaryDirectory(prefix="ELLA test ") as tmp:
        smoke(Path(tmp))
