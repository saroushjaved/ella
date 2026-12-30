"""Small settings dialog. Sharing a folder is always a separate, explicit action."""

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QKeySequenceEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import VERSION, platforms
from . import catalog as c
from .style import button, label


def actions(*buttons):
    layout = QHBoxLayout()
    layout.setSpacing(8)
    for item in buttons:
        if item is None:
            layout.addStretch()
        else:
            layout.addWidget(item)
    return layout


def question(parent, title, body):
    box = QMessageBox(QMessageBox.Question, title, "", QMessageBox.Yes | QMessageBox.Cancel, parent)
    box.setTextFormat(Qt.PlainText)
    box.setText(body)
    box.setDefaultButton(QMessageBox.Cancel)
    return box.exec() == QMessageBox.Yes


def error(parent, text):
    box = QMessageBox(QMessageBox.Warning, "ELLA", "", QMessageBox.Ok, parent)
    box.setTextFormat(Qt.PlainText)
    box.setText(str(text))
    box.exec()


class Settings(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle("ELLA settings")
        self.resize(676, 535)
        self.owner = owner
        self.db = owner.db
        layout = QVBoxLayout(self)
        layout.setContentsMargins(23, 19, 23, 18)
        layout.setSpacing(12)
        self.tabs = QTabWidget()
        layout.addWidget(label("Settings", "heading"))
        layout.addWidget(self.tabs, 1)
        self.folders_tab()
        self.ocr_tab()
        self.mcp_tab()
        self.general_tab()
        self.status = label(owner.status.text(), "status", True)
        layout.addLayout(actions(self.status, None, button("Done", self.accept, "primary")))
        self.refresh()
        owner.scan_complete.connect(self.refresh)
        owner.status_changed.connect(self.status.setText)

    def tab(self, name):
        page = QWidget()
        self.tabs.addTab(page, name)
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        layout.setContentsMargins(0, 16, 0, 6)
        return layout

    def folders_tab(self):
        tab = self.tab("Folders")
        tab.addWidget(
            label(
                "Choose local folders or an existing Obsidian vault. Hidden files and linked folders are skipped. Your originals stay in place.",
                "muted",
                True,
            )
        )
        self.folders = QListWidget()
        self.folders.setAccessibleName("Indexed folders")
        tab.addWidget(self.folders, 1)
        self.remove = button("Remove", self.remove_current, "flat")
        self.issues = button("View issues", self.show_issues, "flat")
        self.folders.currentItemChanged.connect(self.selection_changed)
        tab.addLayout(
            actions(
                button("Add folder", lambda: self.owner.choose_folder(False, self), "primary"),
                button("Add vault", lambda: self.owner.choose_folder(True, self)),
                None,
                self.issues,
                self.remove,
            )
        )
        tab.addWidget(label("", "rule"))
        tab.addLayout(
            actions(
                label("ELLA checks for changes automatically.", "muted"),
                None,
                button("Refresh", lambda: self.owner.scan()),
                button("Rescan all", self.full_scan),
            )
        )

    def full_scan(self):
        if question(
            self,
            "Rescan all folders?",
            "This rebuilds extracted text in the background. Saved OCR corrections are kept for unchanged files.",
        ):
            self.owner.scan(full=True)

    def selection_changed(self, current):
        self.remove.setEnabled(current is not None)
        self.issues.setEnabled(bool(current and current.data(Qt.UserRole)["problems"]))

    def refresh(self):
        current = self.folders.currentItem()
        selected = current.data(Qt.UserRole)["id"] if current else None
        self.folders.clear()
        self.shared.blockSignals(True)
        self.shared.clear()
        for row in c.sources(self.db):
            item = dict(row)
            kind = "Obsidian vault" if item["vault"] else "Folder"
            count = f"{item['total']:,} files"
            summary = f"{kind}    ·    {count}"
            if item["warning"]:
                summary += "    ·    Offline"
            elif item["problems"]:
                summary += f"    ·    {item['problems']} with issues"
            if item["shared"]:
                summary += "    ·    MCP"
            folder = QListWidgetItem(summary + "\n" + item["path"])
            folder.setToolTip(item["warning"] or item["path"])
            folder.setData(Qt.UserRole, item)
            self.folders.addItem(folder)
            if item["id"] == selected:
                self.folders.setCurrentItem(folder)
            access = QListWidgetItem(item["path"])
            access.setToolTip(item["path"])
            access.setData(Qt.UserRole, item["id"])
            access.setCheckState(Qt.Checked if item["shared"] else Qt.Unchecked)
            self.shared.addItem(access)
        if self.folders.currentRow() < 0 and self.folders.count():
            self.folders.setCurrentRow(0)
        self.selection_changed(self.folders.currentItem())
        self.shared.blockSignals(False)

    def remove_current(self):
        item = self.folders.currentItem().data(Qt.UserRole)
        prompt = (
            "Remove " + item["path"] + " from ELLA and revoke access? Originals are kept. "
            "This deletes its index and saved corrections. Separate nested folders remain independent."
        )
        if question(self, "Remove folder?", prompt):
            try:
                c.remove_source(self.db, item["id"])
            except sqlite3.Error:
                error(self, "Could not remove this folder. Check disk space and try again.")
            self.owner.sources_changed()

    def show_issues(self):
        item = self.folders.currentItem().data(Qt.UserRole)
        dialog = QDialog(self)
        dialog.setWindowTitle("Indexing issues")
        dialog.resize(580, 345)
        box = QVBoxLayout(dialog)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        rows = self.db.execute(
            "SELECT rel,warning FROM docs WHERE root=? AND warning!='' ORDER BY rel LIMIT 100",
            (item["id"],),
        )
        text.setPlainText("\n\n".join(f"{r[0]}\n{r[1]}" for r in rows))
        box.addWidget(
            label("First 100 issues. Fix the source file, or try Rescan all.", "muted", True)
        )
        box.addWidget(text)
        box.addLayout(actions(None, button("Close", dialog.accept)))
        dialog.exec()

    def ocr_tab(self):
        tab = self.tab("OCR")
        tab.addWidget(label("Text recognition", "heading"))
        tab.addWidget(
            label(
                "Recognition runs locally on your CPU. The first scan can take time, especially for large PDFs.",
                "muted",
                True,
            )
        )
        self.mode = QComboBox()
        self.mode.setAccessibleName("Recognition mode")
        for name, value in (
            ("Automatic  —  photos, scans and PDF pages with images", "auto"),
            ("Thorough  —  photos and every PDF page, including digital ink", "all"),
            ("Off  —  index embedded text and filenames only", "off"),
        ):
            self.mode.addItem(name, value)
        self.mode.setCurrentIndex(max(0, self.mode.findData(c.setting(self.db, "ocr", "auto"))))
        tab.addWidget(self.mode)
        tab.addLayout(actions(button("Apply and rescan", self.set_ocr, "primary"), None))
        tab.addWidget(label("", "rule"))
        tab.addWidget(label("Correct a transcript"))
        tab.addWidget(
            label(
                "Find an image or scan and open Preview. Compare the page with the transcript, choose Edit text and save your corrections. Originals never change. Check formulas and handwriting carefully.",
                "muted",
                True,
            )
        )
        tab.addStretch()

    def set_ocr(self):
        value = self.mode.currentData()
        if value == c.setting(self.db, "ocr", "auto"):
            self.full_scan()
            return
        c.save_setting(self.db, "ocr", value)
        self.owner.scan(full=True)

    def mcp_tab(self):
        tab = self.tab("MCP access")
        tab.setSpacing(9)
        tab.addWidget(
            label(
                "Check folders to share with every connected MCP client. Access is read-only. A client may send excerpts to its AI provider. Uncheck to stop future reads.",
                "muted",
                True,
            )
        )
        self.shared = QListWidget()
        self.shared.setAccessibleName("Folders shared with MCP")
        self.shared.itemChanged.connect(self.set_access)
        self.shared.setMinimumHeight(85)
        tab.addWidget(self.shared, 1)
        self.client = QComboBox()
        self.client.addItems(["Claude Desktop / JSON", "Codex / TOML"])
        self.client.setAccessibleName("MCP configuration format")
        self.copy = button("Copy configuration", self.copy_config, "primary")
        tab.addLayout(actions(self.client, None, self.copy))
        self.config = QPlainTextEdit()
        self.config.setReadOnly(True)
        self.config.setAccessibleName("MCP configuration")
        self.config.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.config.setMinimumHeight(95)
        tab.addWidget(self.config, 1)
        self.destination = label("", "status", True)
        tab.addWidget(self.destination)
        self.client.currentIndexChanged.connect(self.show_config)
        self.show_config()

    def show_config(self):
        codex = self.client.currentIndex() == 1
        self.config.setPlainText(platforms.mcp_config(codex))
        file = r"~\.codex\config.toml" if codex else r"%APPDATA%\Claude\claude_desktop_config.json"
        self.destination.setText("Merge into " + file + " and restart the client.")
        self.copy.setText("Copy configuration")

    def copy_config(self):
        QApplication.clipboard().setText(self.config.toPlainText())
        self.copy.setText("Copied")

    def set_access(self, item):
        try:
            c.share(self.db, item.data(Qt.UserRole), item.checkState() == Qt.Checked)
        except sqlite3.Error:
            error(self, "Unable to update sharing. Check your disk and try again.")
        # Rebuild only after the itemChanged callback has returned.
        from PySide6.QtCore import QTimer

        QTimer.singleShot(0, self, self.refresh)

    def general_tab(self):
        tab = self.tab("General")
        tab.addWidget(label("Global shortcut"))
        self.sequence = QKeySequenceEdit(QKeySequence(self.owner.shortcut))
        self.sequence.setMaximumSequenceLength(1)
        self.sequence.setAccessibleName("Global search shortcut")
        tab.addLayout(
            actions(
                self.sequence,
                button("Apply", self.set_shortcut, "primary"),
                button("Default", self.reset_shortcut),
            )
        )
        self.key_hint = label(
            "Click the field and press a new combination. Default is Ctrl + Alt + Space.",
            "muted",
            True,
        )
        tab.addWidget(self.key_hint)
        self.login = QCheckBox("Start ELLA in the tray when I sign in to Windows")
        self.login.setEnabled(platforms.BUNDLED)
        self.login.setChecked(platforms.startup_enabled())
        self.login.clicked.connect(self.set_startup)
        tab.addWidget(self.login)
        tab.addWidget(label("", "rule"))
        tab.addWidget(label("Local data"))
        info = f"ELLA {VERSION} stores the search index, settings and corrections in\n{c.home()}"
        tab.addWidget(label(info, "muted", True))
        tab.addStretch()
        tab.addLayout(actions(button("Quit ELLA", self.quit_app, "flat"), None))

    def quit_app(self):
        self.accept()
        self.owner.exit_app()

    def set_startup(self, enabled):
        try:
            platforms.startup(enabled)
        except OSError:
            self.login.setChecked(platforms.startup_enabled())
            error(self, "Windows prevented the startup setting from changing.")

    def reset_shortcut(self):
        self.sequence.setKeySequence(QKeySequence(platforms.DEFAULT_KEY))
        self.set_shortcut()

    def set_shortcut(self):
        shortcut = self.sequence.keySequence().toString(QKeySequence.PortableText)
        failure = self.owner.hotkey.change(shortcut)
        if failure:
            error(self, failure)
            return
        c.save_setting(self.db, "shortcut", shortcut)
        self.owner.shortcut = shortcut
        self.owner.shortcut_problem = ""
        self.owner.tray.setToolTip("ELLA  ·  " + shortcut)
        self.owner.update_status()
        self.owner.refresh_results()
        self.key_hint.setText("Shortcut saved. Press " + shortcut + " to open ELLA.")
