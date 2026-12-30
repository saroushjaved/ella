import json
import time
import tomllib
from pathlib import Path
from urllib.parse import unquote

import pytest
from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ella import catalog as c
from ella import platforms, worker
from ella.__main__ import Palette, application
from ella.preview import Preview
from ella.settings import Settings

from .samples import make_pdf


def until(predicate, timeout=12):
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "Timed out waiting for the UI"
        QTest.qWait(25)


@pytest.fixture
def app():
    return application()


@pytest.fixture
def desktop(db, app):
    window = Palette(db)
    window.summon()
    QTest.qWait(50)
    yield window
    window.shutdown()
    window.hide()
    window.deleteLater()
    app.processEvents()


def settled(w):
    until(
        lambda: (
            w.worker.state() == QProcess.NotRunning
            and w.serial == w.ready
            and not w.timer.isActive()
        )
    )


def test_palette_shortcuts_and_background_changes(db, desktop, vault, monkeypatch):
    w = desktop
    assert w.adds.isVisible()
    c.add_source(db, vault, True)
    w.sources_changed()
    settled(w)
    assert w.results.count() == 2
    QTest.keyClicks(w.query, "switch cap")
    settled(w)
    assert w.results.count() == 1
    assert w.results.currentItem().data(Qt.UserRole)["rel"] == "résumé.md"
    QTest.keyClick(w.query, Qt.Key_Down)
    assert w.results.hasFocus()
    opened = []

    def take_preview():
        modal = QApplication.activeModalWidget()
        if isinstance(modal, Preview):
            opened.append((modal.doc["rel"], modal.seq, modal.text.toPlainText()))
            modal.reject()

    QTimer.singleShot(100, take_preview)
    QTest.keyClick(w.results, Qt.Key_Space)
    assert len(opened) == 1 and "capacitor" in opened[0][2]
    urls = []

    def launch(url):
        urls.append(unquote(bytes(url.toEncoded()).decode()))
        return True

    monkeypatch.setattr(platforms.QDesktopServices, "openUrl", launch)
    QTest.keyClick(w.results, Qt.Key_Return)
    assert not w.isVisible()
    assert urls == ["obsidian://open?path=" + (vault / "résumé.md").as_posix()]
    w.summon()
    QTest.qWait(75)
    QTest.keyClick(w.query, Qt.Key_Escape)
    assert not w.isVisible()
    w.summon()
    (vault / "new.md").write_text("automaticrefresh")
    w.query.setText("automat")
    until(lambda: w.results.count() == 1 and w.results.item(0).data(Qt.UserRole)["rel"] == "new.md")
    assert not w.scan_error
    (vault / "new.md").unlink()
    until(lambda: w.results.count() == 0)
    assert w.message.text() == "No matches yet"


def test_settings_access_and_config(desktop, vault, db, app):
    w = desktop
    c.add_source(db, vault, True)
    w.sources_changed()
    settled(w)
    dialog = Settings(w)
    dialog.show()
    dialog.tabs.setCurrentIndex(2)
    assert not c.sources(db)[0]["shared"]
    dialog.shared.item(0).setCheckState(Qt.Checked)
    app.processEvents()
    assert c.sources(db)[0]["shared"]
    dialog.copy_config()
    target = json.loads(app.clipboard().text())["mcpServers"]["ella"]
    assert target["args"][-1] == "ella.mcp"
    dialog.client.setCurrentIndex(1)
    assert tomllib.loads(dialog.config.toPlainText())["mcp_servers"]["ella"] == target
    dialog.shared.item(0).setCheckState(Qt.Unchecked)
    app.processEvents()
    assert not c.sources(db)[0]["shared"]
    dialog.sequence.setKeySequence(QKeySequence("Ctrl+Alt+F6"))
    dialog.set_shortcut()
    assert c.setting(db, "shortcut") == "Ctrl+Alt+F6"
    dialog.reset_shortcut()
    assert c.setting(db, "shortcut") == platforms.DEFAULT_KEY
    dialog.close()
    dialog.deleteLater()


def test_preview_navigation_and_save(desktop, vault, db, monkeypatch):
    w = desktop
    path = vault / "page.pdf"
    make_pdf(path)
    c.add_source(db, vault, True)
    from ella import documents

    monkeypatch.setattr(documents, "recognize", lambda _: "sample")
    worker.scan(db)
    w.sources_changed(launch=False)
    row = c.search(db, "inductance")[0]
    original = c.document(db, row["id"])
    preview = Preview(w, original, 1, "inductance")
    preview.show()
    until(lambda: preview.picture is not None)
    assert preview.text.isReadOnly() and not preview.edit.isVisible()
    preview.next.click()
    until(lambda: preview.picture is not None)
    assert preview.seq == 2 and preview.edit.isVisible()
    preview.edit.click()
    assert not preview.number.isEnabled()
    preview.text.setPlainText("Measured result with manual correction")
    preview.edit.click()
    assert preview.text.isReadOnly()
    assert c.search(db, "manual")[0]["seq"] == 2
    preview.toggle_zoom()
    preview.number.setValue(3)
    assert preview.seq == 3 and "Signal" in preview.text.toPlainText()
    preview.reject()
    assert not preview.isVisible()


def test_windows_commands():
    assert platforms.shortcut_codes("Ctrl+Alt+Space") == (0x4003, 32)
    assert platforms.shortcut_codes("Meta+K") == (0x4008, 75)
    with pytest.raises(ValueError):
        platforms.shortcut_codes("X")
    path = Path("/documents/20%+ & #.pdf").absolute()
    for reader in ("SumatraPDF.exe", "AcroRd32.exe", "Acrobat.exe", "msedge.exe"):
        args = platforms.pdf_arguments(Path(reader), path, 24)
        assert "24" in " ".join(args)
    assert platforms.pdf_arguments(Path("unknown.exe"), path, 1) is None
    assert platforms.pdf_arguments(Path("chrome.exe"), path, 1)[0].endswith(
        "%25%2B%20%26%20%23.pdf#page=1"
    )


def test_immediate_enter_opens_only_latest_query(desktop, db, vault, monkeypatch):
    w = desktop
    c.add_source(db, vault, True)
    w.sources_changed()
    settled(w)
    opened = []
    monkeypatch.setattr(
        platforms, "open_original", lambda doc, seq: opened.append((doc["rel"], seq)) or True
    )
    w.query.setText("Links.md")
    settled(w)
    w.query.setText("switching")
    QTest.keyClick(w.query, Qt.Key_Return)
    until(lambda: bool(opened))
    assert opened == [("résumé.md", 1)]
