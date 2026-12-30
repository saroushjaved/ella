"""One resident search palette and a short-lived indexing process."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QFileSystemWatcher,
    QObject,
    QProcess,
    QRunnable,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import QCursor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from . import catalog as c
from . import platforms
from .preview import Preview
from .settings import Settings, actions, error
from .style import TEAL, ResultDelegate, button, glyph, icon_button, label


class QuerySignals(QObject):
    complete = Signal(int, object)


class Query(QRunnable):
    def __init__(self, number, text, limit, signals):
        super().__init__()
        self.number, self.text, self.limit = number, text, limit
        self.signals = signals

    def run(self):
        try:
            with closing(c.connect(readonly=True)) as db:
                matches = c.search(db, self.text, limit=self.limit + 1)
        except sqlite3.Error:
            matches = None
        self.signals.complete.emit(self.number, matches)


class Palette(QWidget):
    scan_complete = Signal()
    status_changed = Signal(str)

    def __init__(self, db):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.db = db
        self.setWindowTitle("ELLA")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(748, 536)
        self.setMinimumSize(500, 365)
        self.shortcut = c.setting(db, "shortcut", platforms.DEFAULT_KEY)
        self.shortcut_problem = ""
        self.shutting_down = False
        self.limit = 50
        self.more = False
        self.serial = 0
        self.pending_action = None
        self.last = None
        self.ready = -1
        self.progress = ""
        self.scan_error = ""
        self.rescan = False
        self.full_rescan = False
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.refresh_results)
        self.queries = QThreadPool(self)
        self.queries.setMaxThreadCount(1)
        self.signals = QuerySignals(self)
        self.signals.complete.connect(self.show_results)
        self.setup_controls()
        self.setup_tray()
        self.hotkey = platforms.Hotkey(self.summon)
        QApplication.instance().installNativeEventFilter(self.hotkey)
        self.shortcut_problem = self.hotkey.change(self.shortcut)
        self.tray.setToolTip(
            "ELLA  ·  " + (self.shortcut if not self.shortcut_problem else "Open settings")
        )
        self.worker = QProcess(self)
        self.worker.readyReadStandardOutput.connect(self.receive_progress)
        self.worker.finished.connect(self.finished_scan)
        self.worker.errorOccurred.connect(self.worker_error)
        self.watcher = QFileSystemWatcher(self)
        self.debounce = QTimer(self, singleShot=True, interval=650)
        self.debounce.timeout.connect(self.scan)
        self.watcher.directoryChanged.connect(lambda _: self.debounce.start())
        self.check = QTimer(self, interval=45000)
        self.check.timeout.connect(self.periodic)
        self.live = QTimer(self, interval=1300)
        self.live.timeout.connect(self.refresh_if_visible)
        self.sources_changed(launch=False)
        QTimer.singleShot(100, self, self.scan)

    def setup_controls(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.panel = QWidget()
        self.panel.setObjectName("palette")
        outer.addWidget(self.panel)
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(11, 9, 11, 9)
        layout.setSpacing(6)
        top = QHBoxLayout()
        top.setContentsMargins(10, 4, 3, 5)
        top.setSpacing(11)
        lens = label()
        lens.setPixmap(glyph("lens", TEAL).pixmap(24, 24))
        self.query = QLineEdit()
        self.query.setObjectName("query")
        self.query.setAccessibleName("Search")
        self.query.setPlaceholderText("Search your documents and notes")
        self.query.setMaxLength(512)
        self.query.setClearButtonEnabled(True)
        self.query.setMinimumHeight(40)
        self.query.textChanged.connect(self.changed)
        self.query.installEventFilter(self)
        top.addWidget(lens)
        top.addWidget(self.query, 1)
        top.addWidget(label("ELLA", "tag"))
        top.addWidget(icon_button("settings", "Settings  (Ctrl+,)", self.settings))
        top.addWidget(icon_button("close", "Dismiss  (Esc)", self.dismiss))
        layout.addLayout(top)
        layout.addWidget(label("", "rule"))
        section = QHBoxLayout()
        section.setContentsMargins(12, 3, 12, 0)
        self.caption = label("RECENT FILES", "tag")
        self.status = label("", "status")
        section.addWidget(self.caption)
        section.addStretch()
        section.addWidget(self.status)
        layout.addLayout(section)
        self.pages = QStackedWidget()
        self.results = QListWidget()
        self.results.setAccessibleName("Search results")
        self.results.setObjectName("results")
        self.results.setUniformItemSizes(True)
        self.results.setMouseTracking(True)
        self.results.setItemDelegate(ResultDelegate(self.results))
        self.results.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.results.itemDoubleClicked.connect(self.activate)
        self.results.installEventFilter(self)
        self.results.verticalScrollBar().valueChanged.connect(self.scroll_more)
        self.pages.addWidget(self.results)
        empty = QWidget()
        welcome = QVBoxLayout(empty)
        welcome.setSpacing(12)
        welcome.addStretch()
        self.symbol = label()
        self.symbol.setPixmap(QApplication.windowIcon().pixmap(54, 54))
        welcome.addWidget(self.symbol, 0, Qt.AlignCenter)
        self.message = label("Find your files in one place", "heading")
        self.detail = label("", "muted", True)
        self.detail.setAlignment(Qt.AlignCenter)
        self.detail.setFixedWidth(442)
        self.detail.setMinimumHeight(52)
        welcome.addWidget(self.message, 0, Qt.AlignCenter)
        welcome.addWidget(self.detail, 0, Qt.AlignCenter)
        self.adds = QWidget()
        buttons = actions(
            None,
            button("Add folder", lambda: self.choose_folder(False), "primary"),
            button("Add Obsidian vault", lambda: self.choose_folder(True)),
            None,
        )
        self.adds.setLayout(buttons)
        welcome.addWidget(self.adds)
        welcome.addStretch()
        self.pages.addWidget(empty)
        layout.addWidget(self.pages, 1)
        layout.addWidget(label("", "rule"))
        self.footer_settings = button("Settings", self.settings, "flat")
        self.hints = label("↑ ↓  Navigate      Space  Preview      Enter  Open", "status")
        self.preview_button = button("Preview", self.preview, "flat")
        self.open_button = button("Open", self.activate, "primary")
        footer = actions(
            self.hints, None, self.footer_settings, self.preview_button, self.open_button
        )
        footer.setContentsMargins(12, 1, 4, 1)
        layout.addLayout(footer)
        self.shortcuts = [
            QShortcut(QKeySequence(key), self, fn)
            for key, fn in (
                ("Ctrl+,", self.settings),
                ("Escape", self.dismiss),
                ("Ctrl+Space", self.preview),
                ("Ctrl+L", self.focus_search),
                ("Ctrl+Q", self.exit_app),
                ("F5", self.scan),
            )
        ]
        self.setTabOrder(self.query, self.results)

    def setup_tray(self):
        self.tray = QSystemTrayIcon(QApplication.windowIcon(), self)
        self.tray.setToolTip("ELLA  ·  Local search")
        self.menu = QMenu(self)
        self.menu.addAction("Search", self.summon)
        self.menu.addAction("Settings", self.settings)
        self.menu.addSeparator()
        self.menu.addAction("Quit ELLA", self.exit_app)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_action)
        self.tray.show()

    def tray_action(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.summon()

    def focus_search(self):
        self.query.setFocus()
        self.query.selectAll()

    def summon(self):
        target = QApplication.activeModalWidget()
        if target:
            target.raise_()
            target.activateWindow()
            return
        screen = QApplication.screenAt(QCursor.pos()) or self.screen()
        bounds = screen.availableGeometry()
        self.resize(min(748, bounds.width() - 24), min(536, bounds.height() - 30))
        self.move(
            bounds.x() + (bounds.width() - self.width()) // 2,
            bounds.y() + int((bounds.height() - self.height()) * 0.36),
        )
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.focus_search()
        self.refresh_results()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()

    def dismiss(self):
        self.pending_action = None
        self.hide()
        self.timer.stop()

    def closeEvent(self, event):
        self.dismiss()
        event.ignore()

    def exit_app(self):
        QApplication.quit()

    def shutdown(self):
        self.shutting_down = True
        for timer in (self.timer, self.live, self.check, self.debounce):
            timer.stop()
        if self.watcher.directories():
            self.watcher.removePaths(self.watcher.directories())
        self.tray.hide()
        QApplication.instance().removeNativeEventFilter(self.hotkey)
        self.hotkey.release()
        self.queries.clear()
        self.queries.waitForDone()
        if self.worker.state() != QProcess.NotRunning:
            self.worker.kill()
            self.worker.waitForFinished(2500)

    def settings(self):
        if QApplication.activeModalWidget():
            self.summon()
            return
        if not self.isVisible():
            self.summon()
        dialog = Settings(self)
        dialog.exec()
        dialog.deleteLater()
        self.query.setFocus()

    def choose_folder(self, vault=False, parent=None):
        parent = parent or self
        title = (
            "Select the root folder of your Obsidian vault" if vault else "Select a folder to index"
        )
        path = QFileDialog.getExistingDirectory(
            parent, title, "", QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks
        )
        if path:
            try:
                c.add_source(self.db, path, vault)
            except (ValueError, OSError, sqlite3.Error) as exc:
                error(parent, exc)
                return
            self.sources_changed()

    def sources_changed(self, launch=True):
        self.roots = c.sources(self.db)
        directories = self.watcher.directories()
        if directories:
            self.watcher.removePaths(directories)
        if self.roots:
            self.watcher.addPaths([row["path"] for row in self.roots])
            self.check.start()
        else:
            self.check.stop()
        self.update_status()
        self.refresh_results()
        self.scan_complete.emit()
        if launch:
            self.scan()

    def periodic(self):
        if self.worker.state() == QProcess.NotRunning:
            self.scan()

    def scan(self, full=False):
        if not self.roots or self.shutting_down:
            return
        if self.worker.state() != QProcess.NotRunning:
            self.rescan = True
            self.full_rescan |= full
            return
        self.scan_error = ""
        cmd, args = platforms.module_command("ella.worker")
        if full:
            args.append("--full")
        if not platforms.BUNDLED:
            self.worker.setWorkingDirectory(str(Path(__file__).resolve().parents[1]))
        self.worker.start(cmd, args)
        self.live.start()
        QTimer.singleShot(350, self, self.show_scanning)

    def show_scanning(self):
        if not self.progress and self.worker.state() != QProcess.NotRunning:
            self.progress = "Checking folders…"
            self.update_status()

    def receive_progress(self):
        last = None
        while self.worker.canReadLine():
            line = bytes(self.worker.readLine()).split()
            if len(line) == 4 and all(x.isdigit() for x in line):
                last = list(map(int, line))
        if last:
            i, n, pg, total = last
            self.progress = f"Indexing {min(i + 1, n):,} of {n:,}" if n else ""
            if pg:
                self.progress += f"  ·  Page {pg} of {total}"
            self.update_status()

    def worker_error(self, reason):
        if reason == QProcess.FailedToStart:
            self.finished_scan(1)

    def finished_scan(self, code):
        if self.shutting_down:
            return
        self.live.stop()
        self.progress = ""
        self.worker.readAllStandardError()
        if code:
            self.scan_error = "Update failed. Check storage and press F5."
        self.roots = c.sources(self.db)
        self.update_status()
        self.refresh_if_visible()
        self.scan_complete.emit()
        if self.rescan:
            full = self.full_rescan
            self.rescan = self.full_rescan = False
            self.scan(full=full)

    def update_status(self):
        total = sum(item["total"] for item in self.roots)
        issues = sum(item["problems"] + bool(item["warning"]) for item in self.roots)
        text = f"{total:,} files" if self.roots else "Local search"
        if issues:
            text += f"  ·  {issues} issues in Settings"
        text = self.scan_error or self.progress or text
        if self.shortcut_problem:
            text = "Shortcut unavailable  ·  Open Settings"
        self.status.setText(text)
        self.status_changed.emit(text)

    def refresh_if_visible(self):
        if self.isVisible():
            self.refresh_results()

    def changed(self):
        self.pending_action = None
        self.serial += 1
        self.limit = 50
        self.more = False
        self.timer.start(38)
        self.preview_button.setEnabled(False)
        self.open_button.setEnabled(False)

    def refresh_results(self):
        if self.shutting_down:
            return
        self.timer.stop()
        self.serial += 1
        self.queries.clear()
        if not self.roots:
            self.show_results(self.serial, [])
            return
        self.queries.start(Query(self.serial, self.query.text(), self.limit, self.signals))

    def scroll_more(self, value):
        bar = self.results.verticalScrollBar()
        if self.more and value and value >= bar.maximum() - 100:
            self.more = False
            self.limit += 50
            self.refresh_results()

    @Slot(int, object)
    def show_results(self, serial, matches):
        if serial != self.serial or self.shutting_down:
            return
        selected = self.results.currentItem()
        repeat = self.query.text() == self.last
        self.last = self.query.text()
        keep = selected.data(Qt.UserRole)["id"] if selected and repeat else None
        scroll = self.results.verticalScrollBar().value()
        self.ready = serial
        self.more = False
        self.results.clear()
        self.pages.setCurrentIndex(0 if matches else 1)
        self.caption.setText("RESULTS" if self.query.text().strip() else "RECENT FILES")
        self.preview_button.setVisible(bool(matches))
        self.open_button.setVisible(bool(matches))
        self.footer_settings.setVisible(not matches)
        self.preview_button.setEnabled(bool(matches))
        self.open_button.setEnabled(bool(matches))
        self.hints.setText(
            "↑ ↓  Navigate      Space  Preview      Enter  Open"
            if matches
            else self.shortcut.replace("+", " + ") + "  ·  Show search"
        )
        self.symbol.setVisible(not self.roots)
        self.adds.setVisible(not self.roots)
        if matches is None:
            self.message.setText("Index unavailable")
            self.detail.setText("Press F5 to refresh your library.")
        elif not self.roots:
            self.caption.clear()
            self.message.setText("Find your files in one place")
            self.detail.setText(
                "Choose where ELLA should look. Documents and notes are indexed on this computer. Sharing is off by default."
            )
        elif not matches and self.query.text().strip():
            self.message.setText("No matches yet")
            self.detail.setText(
                "Try fewer words or a different spelling. Check Settings for any indexing issues."
            )
        elif not matches:
            self.message.setText("Waiting for documents")
            self.detail.setText(
                "PDFs, Word files, slides, text, notes and images will appear here as ELLA indexes your folders."
            )
        else:
            current = 0
            self.results.setUpdatesEnabled(False)
            for i, row in enumerate(matches[: self.limit]):
                item = QListWidgetItem()
                item.setData(Qt.UserRole, row)
                item.setData(Qt.AccessibleTextRole, row["title"] + ", " + row["label"])
                item.setToolTip(str(Path(row["path"]) / row["rel"]))
                self.results.addItem(item)
                if row["id"] == keep:
                    current = i
            self.results.setCurrentRow(current)
            if keep:
                self.results.verticalScrollBar().setValue(scroll)
            else:
                self.results.scrollToTop()
            self.results.setUpdatesEnabled(True)
            self.more = len(matches) > self.limit
        action, self.pending_action = self.pending_action, None
        if matches and action and self.isVisible() and not QApplication.activeModalWidget():
            action()

    def eventFilter(self, widget, event):
        if event.type() == QEvent.KeyPress:
            key = event.key()
            if key in (Qt.Key_Return, Qt.Key_Enter):
                self.activate()
                return True
            if widget == self.query:
                if key in (Qt.Key_Down, Qt.Key_Up) and self.results.count():
                    self.results.setFocus()
                    row = self.results.currentRow()
                    self.results.setCurrentRow(
                        max(
                            0,
                            min(self.results.count() - 1, row + (1 if key == Qt.Key_Down else -1)),
                        )
                    )
                    return True
                if key == Qt.Key_Space and not self.query.text() and self.results.count():
                    self.preview()
                    return True
            elif widget == self.results:
                if key == Qt.Key_Space:
                    self.preview()
                    return True
                if key == Qt.Key_Up and self.results.currentRow() == 0:
                    self.query.setFocus()
                    return True
                if key == Qt.Key_Backspace or (
                    event.text()
                    and event.text().isprintable()
                    and not event.modifiers() & (Qt.AltModifier | Qt.ControlModifier)
                ):
                    self.query.setFocus()
                    QApplication.sendEvent(self.query, event)
                    return True
        return super().eventFilter(widget, event)

    def selected(self):
        item = self.results.currentItem()
        if not item or self.ready != self.serial:
            return None
        match = item.data(Qt.UserRole)
        doc = c.document(self.db, match["id"])
        if not doc or doc["digest"] != match["digest"]:
            self.scan()
            error(self, "This file moved or changed. ELLA is checking your folders.")
            return None
        return doc, match["seq"]

    def preview(self):
        if self.ready != self.serial:
            self.pending_action = self.preview
        elif pair := self.selected():
            doc, seq = pair
            dialog = Preview(self, doc, seq, self.query.text())
            dialog.exec()
            dialog.deleteLater()

    def activate(self):
        if self.ready != self.serial:
            self.pending_action = self.activate
        elif pair := self.selected():
            self.open_document(*pair)

    def open_document(self, doc, seq):
        if platforms.open_original(doc, seq):
            self.dismiss()
            return True
        error(
            self,
            "Could not open this file. Check that it exists and Windows has an app for this format.",
        )
        return False
