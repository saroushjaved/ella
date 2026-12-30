import json
import os
import shutil
import sqlite3
from contextlib import closing

import pytest
from docx import Document
from pptx import Presentation

from ella import catalog as c
from ella import documents, mcp, worker

from .samples import handwriting, make_pdf, printed


def check_index(db):
    # Check the durable files independently of any FTS cursor cached by a reader.
    with closing(c.connect(readonly=True)) as disk:
        assert disk.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert not db.execute("SELECT id FROM parts EXCEPT SELECT rowid FROM lookup").fetchall()
    assert not db.execute("SELECT rowid FROM lookup EXCEPT SELECT id FROM parts").fetchall()


def test_incremental_changes_and_restart(db, vault, monkeypatch, tmp_path):
    root = c.add_source(db, vault, True)
    worker.scan(db)
    link = c.search(db, "switching")[0]
    assert link["label"] == "Line 6 · March"
    assert c.OPEN + "Switching" + c.CLOSE in link["excerpt"]
    assert c.search(db, "unshareable") == []
    assert c.search(db, "#power") and c.search(db, "circuits")
    assert c.search(db, "resume") and c.search(db, "labbook")
    assert c.search(db, '"Switching capacitor"')
    assert c.search(db, '"capacitor Switching"') == []
    with closing(c.connect(readonly=True)) as reader:
        assert c.search(reader, "switch")[0]["id"] == link["id"]
        with pytest.raises(sqlite3.OperationalError):
            c.share(reader, root, True)
    calls = []
    original = worker.extract

    def tracked(path, *args):
        calls.append(path)
        return original(path, *args)

    monkeypatch.setattr(worker, "extract", tracked)
    worker.scan(db)
    assert not calls
    path = vault / "résumé.md"
    path.write_text("modified voltage", encoding="utf-8")
    assert not c.document(db, link["id"])
    worker.scan(db)
    assert calls == [path] and c.search(db, "switching") == []
    assert c.search(db, "modif volt")[0]["id"] == link["id"]
    sub = vault / "实验"
    sub.mkdir()
    path = path.rename(sub / "α β 2026.md")
    worker.scan(db)
    result = c.search(db, "α β")[0]
    assert c.verified_path(result) == path and result["id"] == link["id"]
    copy = vault / "second.txt"
    shutil.copyfile(path, copy)
    worker.scan(db)
    assert len(c.search(db, "voltage")) == 1
    assert c.search(db, "second")[0]["rel"] == "second.txt"
    path.unlink()
    worker.scan(db)
    assert c.search(db, "voltage")[0]["rel"] == "second.txt"
    assert not c.document(db, link["id"])
    copy.unlink()
    worker.scan(db)
    assert not c.search(db, "voltage")
    previous = vault.rename(tmp_path / "offline")
    worker.scan(db)
    assert c.sources(db)[0]["warning"]
    assert c.search(db, "Links")
    previous.rename(vault)
    worker.scan(db)
    assert not c.sources(db)[0]["warning"]
    c.remove_source(db, root)
    assert not c.sources(db) and not c.search(db, "")
    check_index(db)


def test_pending_recovery(db, vault):
    key = c.add_source(db, vault, True)
    worker.reconcile(db, key, worker.discover(c.sources(db)[0]))
    assert c.search(db, "links")[0]["state"] == "pending"
    c.share(db, key, True)
    assert not c.search(db, "links", shared=True)
    with closing(c.connect()) as reopened:
        c.initialize(reopened)
        worker.scan(reopened)
        assert c.search(reopened, "switching", shared=True)
    assert c.search(db, "switching", shared=True)
    assert not c.search(db, "Indexing")
    check_index(db)


def test_office_content_and_corrupt_files(db, vault):
    doc = Document()
    doc.core_properties.author = "Marie Sensor"
    doc.add_paragraph("A test")
    doc.add_paragraph("unique zinc material")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "gain capacitance"
    doc.save(vault / "power.docx")
    deck = Presentation()
    for title in ("First concept", "Second concept", "Third concept"):
        slide = deck.slides.add_slide(deck.slide_layouts[0])
        slide.shapes.title.text = title
    # Display order differs from ZIP part numbering.
    slides = deck.slides._sldIdLst
    slides.insert(0, slides[2])
    deck.save(vault / "manager.pptx")
    for ext in ("pdf", "pptx", "jpg", "docx"):
        (vault / f"broken.{ext}").write_bytes(b"broken document")
    worker.scan(db)
    assert not c.sources(db)
    key = c.add_source(db, vault)
    c.share(db, key, True)
    worker.scan(db)
    assert c.search(db, "zinc")[0]["label"] == "Paragraph 2"
    assert c.search(db, "Marie Sensor")[0]["ext"] == ".docx"
    assert c.search(db, "capacitance")[0]["label"] == "Paragraph 3"
    assert c.search(db, "third concept")[0]["label"] == "Slide 1"
    assert c.search(db, "second concept")[0]["label"] == "Slide 3"
    assert c.sources(db)[0]["problems"] == 4
    assert not c.search(db, "broken", shared=True)
    assert all(r["state"] == "error" and r["warning"] for r in c.search(db, "broken"))
    check_index(db)


def test_ocr_corrections_rescan_and_move(db, vault):
    make_pdf(vault / "mixed.pdf")
    handwriting("GAIN 24").save(vault / "Drawing.png")
    printed().save(vault / "scan.pdf", "PDF")
    key = c.add_source(db, vault, True)
    c.share(db, key, True)
    hashes = {p.name: c.digest_file(p) for p in vault.iterdir() if p.is_file()}
    worker.scan(db)
    scans = c.search(db, "842", kind="ocr")
    assert {row["rel"]: row["seq"] for row in scans} == {"mixed.pdf": 2, "scan.pdf": 1}
    assert c.search(db, "inductance")[0]["seq"] == 1
    assert not c.search(db, "inductance", kind="ocr")
    hit = c.search(db, "filter response", kind="ocr")[0]
    assert hit["seq"] == 3 and hit["label"] == "Page 3"
    hand = c.search(db, "gain 24", kind="ocr")[0]
    assert c.backlinks(db, hand) == [c.search(db, "Links.md")[0]["id"]]
    assert documents.preview(vault / "Drawing.png", 1).width > 100
    assert documents.preview(vault / "mixed.pdf", 3).height > 100
    assert c.search(db, "notebook")[0]["rel"] == "mixed.pdf"
    c.correct(db, hit["id"], hit["digest"], 3, "Signal response\nFILTER R7 manualresistor")
    assert c.search(db, "manualresistor")[0]["corrected"]
    assert json.loads(
        mcp.call("search_handwriting", {"query": "manualresistor"})["content"][0]["text"]
    )["items"][0]["corrected"]
    assert hashes == {p.name: c.digest_file(p) for p in vault.iterdir() if p.is_file()}
    path = (vault / "mixed.pdf").rename(vault / "moved.pdf")
    with closing(c.connect()) as reopened:
        c.initialize(reopened)
        worker.scan(reopened, full=True)
    saved = c.search(db, "manualresistor", shared=True)[0]
    assert saved["rel"] == "moved.pdf" and saved["corrected"]
    assert saved["id"] == hit["id"]
    make_pdf(path, mixed=False)
    with pytest.raises(ValueError):
        c.correct(db, hit["id"], hit["digest"], 3, "should not be applied")
    worker.scan(db)
    assert not c.search(db, "manualresistor")
    assert not c.search(db, "filter")
    check_index(db)


def test_ocr_off_and_multipage_tiff(db, vault, monkeypatch):
    make_pdf(vault / "test.pdf")
    printed().save(vault / "scan.tiff", save_all=True, append_images=[handwriting("GAIN")])
    c.save_setting(db, "ocr", "off")
    c.add_source(db, vault)
    worker.scan(db)
    assert c.search(db, "inductance") and not c.search(db, "842")
    assert not c.search(db, "", kind="ocr")
    hit = c.search(db, "scan.tiff")[0]
    assert db.execute("SELECT COUNT(*) FROM parts WHERE doc=?", (hit["id"],)).fetchone()[0] == 2
    assert documents.preview(vault / "scan.tiff", 2).size == handwriting("GAIN").size

    def unavailable(_):
        raise RuntimeError

    monkeypatch.setattr(documents, "recognize", unavailable)
    c.save_setting(db, "ocr", "all")
    worker.scan(db, full=True)
    assert c.search(db, "inductance", kind="ocr")[0]["warning"]
    c.correct(db, hit["id"], hit["digest"], 2, "gain delta")
    assert c.search(db, "delta")[0]["seq"] == 2


def test_filename_ranking_legacy_metadata(db, vault):
    (vault / "Inductor.md").write_text("A coil", encoding="utf-8")
    (vault / "lab.ellanote").write_text(
        "---\ntitle: Ideas\nauthor: Jamil\nsubject: ferrite\ndomain: design\n---\nInductor windings\n"
    )
    (vault / "literature.txt").write_text("Inductor design in electronics")
    (vault / "zero.txt").write_text("   ")
    (vault / "measurements.txt").write_text("simulation ξ δοκιμή", encoding="utf-16")
    c.add_source(db, vault, True)
    worker.scan(db)
    hits = c.search(db, "induct")
    assert hits[0]["rel"] == "Inductor.md"
    assert len(hits) == 3
    assert c.search(db, "Jamil ferrite")[0]["title"] == "Ideas"
    assert c.search(db, "δοκιμή")[0]["ext"] == ".txt"
    assert c.search(db, "zero")
    assert not c.search(db, "$@&")
    for text in ('r"x', "C++", "' OR 1;", 'NEAR(* "test")', "gain:12", "☂", "ΔV"):
        c.search(db, text)


def test_links_and_approval_boundaries(db, vault, tmp_path):
    personal = vault / "private"
    personal.mkdir()
    (personal / "note.md").write_text("protectedContent")
    root = c.add_source(db, vault, True)
    c.share(db, root, True)
    worker.scan(db)
    assert c.search(db, "protectedContent", shared=True)
    # Simulate an in-flight worker with an older snapshot of the roots.
    old = worker.discover(c.sources(db)[0])
    nested = c.add_source(db, personal, True)
    worker.reconcile(db, root, old)
    assert not c.search(db, "protectedContent", shared=True)
    worker.scan(db)
    assert c.search(db, "protectedContent")
    assert not c.search(db, "protectedContent", shared=True)
    c.share(db, nested, True)
    ident = c.search(db, "protectedContent", shared=True)[0]["id"]
    c.remove_source(db, nested)
    worker.scan(db)
    assert not c.document(db, ident, shared=True)
    assert not c.search(db, "protectedContent")
    new = c.add_source(db, personal)
    assert new != nested
    worker.scan(db)
    assert not c.search(db, "protectedContent", shared=True)
    with pytest.raises(ValueError):
        c.add_source(db, vault)
    with pytest.raises(ValueError):
        c.add_source(db, c.home())
    check_index(db)


def test_no_follow_stale_or_redirected_paths(db, vault, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "not_shared.md"
    secret.write_text("restrictedcontent")
    file = vault / "Links.md"
    key = c.add_source(db, vault, True)
    c.share(db, key, True)
    worker.scan(db)
    hit = c.search(db, "Links.md", shared=True)[0]
    assert c.verified_path(hit) == file
    for invalid in ("../outside/not_shared.md", str(secret), ".obsidian/settings.md"):
        assert c.verified_path({**hit, "rel": invalid}) is None
    file.unlink()
    assert not c.search(db, "Links.md", shared=True)
    assert mcp.call("read_document", {"document_id": hit["id"]})["isError"]
    try:
        file.symlink_to(secret)
        (vault / "jump").symlink_to(outside, target_is_directory=True)
        os.link(secret, vault / "mirror.txt")
    except OSError:
        pytest.skip("Cannot create links on this filesystem")
    worker.scan(db, full=True)
    assert not c.search(db, "restrictedcontent")
    assert not c.search(db, "Links.md", shared=True)
    check_index(db)


def test_literal_legacy_frontmatter_and_vault_links(db, vault):
    (vault / "n.ellanote").write_text("---\ntitle: Scope: Trace #14\nauthor: Example\n---\nfixture")
    (vault / "Track.v3.md").write_text("# Bench\nFrequencies")
    (vault / "test.md").write_text("See [[Track.v3#Bench|bench]]")
    c.add_source(db, vault, True)
    worker.scan(db)
    assert c.search(db, "scope")[0]["title"] == "Scope: Trace #14"
    hit = c.search(db, "Frequencies")[0]
    assert c.backlinks(db, hit) == [c.search(db, "test.md")[0]["id"]]


def test_yaml_and_archives_never_load_external_references(db, vault, tmp_path):
    from zipfile import ZipFile

    outside = tmp_path / "outside.txt"
    outside.write_text("privateExternalEntity")
    path = vault / "hostile.docx"
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "word/document.xml",
            f"""<!DOCTYPE document [
        <!ENTITY f SYSTEM "{outside.as_uri()}">]>
        <document><p><t>&f;</t></p></document>""",
        )
    (vault / "alias.md").write_text("---\nproblem: &one [1,2]\nbad: *one\n---\nvisible")
    c.add_source(db, vault, True)
    worker.scan(db)
    assert c.search(db, "hostile")[0]["state"] == "error"
    assert not c.search(db, "privateExternalEntity")
    assert c.search(db, "visible")
    assert outside.read_text() == "privateExternalEntity"
