"""Read-only preview of a passage and its original page, plus local OCR corrections."""

import re
import sqlite3

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtGui import QColor, QPixmap, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from . import catalog as c
from . import platforms
from .settings import actions, error, question
from .style import button, label


class Preview(QDialog):
    def __init__(self, owner, doc, seq, query):
        super().__init__(owner)
        self.owner = owner
        self.db = owner.db
        self.doc = doc
        self.query = query
        self.seq = 0
        self.picture = None
        self.zoomed = False
        self.renderer = None
        self.has_image = doc["ext"] in (c.IMAGES | {".pdf"}) and doc["state"] == "ready"
        self.setWindowTitle("Preview · " + doc["title"])
        screen = owner.screen().availableGeometry()
        self.resize(
            min(995 if self.has_image else 700, screen.width() - 50), min(682, screen.height() - 80)
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 17)
        layout.setSpacing(11)
        title = label("", "heading")
        title.setText(
            title.fontMetrics().elidedText(doc["title"], Qt.ElideMiddle, self.width() - 285)
        )
        title.setToolTip(doc["rel"])
        self.open_button = button("Open original", self.open_original, "primary")
        layout.addLayout(actions(title, None, self.open_button))
        path = label("", "muted")
        path.setText(path.fontMetrics().elidedText(doc["rel"], Qt.ElideMiddle, self.width() - 60))
        path.setToolTip(doc["rel"])
        layout.addWidget(path)
        self.count = self.db.execute(
            "SELECT count(*) FROM parts WHERE doc=?", (doc["id"],)
        ).fetchone()[0]
        self.location = label()
        self.prev = button("Previous", lambda: self.load(self.seq - 1))
        self.next = button("Next", lambda: self.load(self.seq + 1))
        self.number = QSpinBox()
        self.number.setAccessibleName("Go to page, slide or passage")
        self.number.setRange(1, self.count)
        self.number.setSuffix(f" of {self.count}")
        self.number.setKeyboardTracking(False)
        self.number.valueChanged.connect(self.load)
        self.zoom = button("Actual size", self.toggle_zoom, "flat")
        self.zoom.setVisible(self.has_image)
        self.links = button("Backlinks", self.show_links, "flat")
        self.links.setVisible(bool(doc["vault"]))
        for control in (self.prev, self.next, self.number):
            control.setVisible(self.count > 1)
        layout.addLayout(
            actions(self.location, None, self.links, self.zoom, self.prev, self.number, self.next)
        )
        self.warning = label(doc["warning"], "warning", True)
        self.warning.setVisible(bool(doc["warning"]))
        layout.addWidget(self.warning)
        panes = QSplitter()
        panes.setChildrenCollapsible(False)
        if self.has_image:
            self.canvas = QLabel()
            self.canvas.setAlignment(Qt.AlignCenter)
            self.scroll = QScrollArea()
            self.scroll.setAlignment(Qt.AlignCenter)
            self.scroll.setWidget(self.canvas)
            self.scroll.setMinimumWidth(215)
            panes.addWidget(self.scroll)
        right = QWidget()
        column = QVBoxLayout(right)
        column.setContentsMargins(7 if self.has_image else 0, 0, 0, 0)
        self.text = QPlainTextEdit()
        self.text.setAccessibleName("Indexed text")
        self.text.setPlaceholderText("No text for this passage.")
        self.text.setReadOnly(True)
        column.addWidget(self.text)
        panes.addWidget(right)
        panes.setSizes([560, 378])
        panes.splitterMoved.connect(self.fit)
        layout.addWidget(panes, 1)
        self.origin = label("", "muted", True)
        self.cancel = button("Cancel", lambda: self.load(self.seq, True), "flat")
        self.edit = button("Edit text", self.toggle_edit)
        self.close_button = button("Close", self.reject)
        layout.addLayout(actions(self.origin, None, self.cancel, self.edit, self.close_button))
        self.shortcuts = [
            QShortcut(key, self, callback)
            for key, callback in (
                ("Ctrl+Left", self.prev.click),
                ("Ctrl+Right", self.next.click),
                ("Ctrl+S", self.save),
                ("Ctrl+Return", self.open_original),
            )
        ]
        self.load(seq)
        self.finished.connect(self.stop_render)

    def load(self, seq, discard=False):
        if seq < 1 or seq > self.count or (self.seq == seq and not discard):
            return
        part = self.db.execute(
            "SELECT * FROM parts WHERE doc=? AND seq=?", (self.doc["id"], seq)
        ).fetchone()
        fresh = c.document(self.db, self.doc["id"])
        if not part or not fresh or fresh["digest"] != self.doc["digest"]:
            error(self, "The document changed. Refresh the search and preview it again.")
            self.accept()
            return
        self.seq = seq
        self.number.blockSignals(True)
        self.number.setValue(seq)
        self.number.blockSignals(False)
        self.prev.setEnabled(seq > 1)
        self.next.setEnabled(seq < self.count)
        self.number.setEnabled(True)
        self.open_button.setEnabled(True)
        self.edit.setVisible(bool(part["ocr"]))
        self.edit.setText("Edit text")
        self.cancel.hide()
        self.text.setReadOnly(True)
        self.text.setPlainText(part["body"])
        self.location.setText(
            self.location.fontMetrics().elidedText(
                part["label"],
                Qt.ElideRight,
                self.width() - 550 if self.has_image else self.width() - 400,
            )
        )
        self.location.setToolTip(part["label"])
        self.highlight(part["body"])
        self.origin.setText(
            "Corrected text"
            if part["corrected"]
            else "OCR transcript  ·  Check the original"
            if part["ocr"]
            else "Indexed text"
        )
        if self.has_image:
            self.load_picture()

    def highlight(self, text):
        terms = [re.escape(x) for x in re.findall(r"[^\W_]+", self.query)[:16]]
        selections = []
        if terms:
            for m in re.finditer("|".join(terms), text, re.IGNORECASE):
                pos = len(text[: m.start()].encode("utf-16-le")) // 2
                sel = QTextEdit.ExtraSelection()
                sel.cursor = self.text.textCursor()
                sel.cursor.setPosition(pos)
                sel.cursor.setPosition(
                    pos + len(m[0].encode("utf-16-le")) // 2, QTextCursor.KeepAnchor
                )
                sel.format.setBackground(QColor("#f9e8aa"))
                selections.append(sel)
                if len(selections) == 80:
                    break
        self.text.setExtraSelections(selections)
        if selections:
            cursor = selections[0].cursor
            cursor.clearSelection()
            self.text.setTextCursor(cursor)
            self.text.centerCursor()

    def stop_render(self):
        if self.renderer:
            process = self.renderer
            self.renderer = None
            if process.state() != QProcess.NotRunning:
                process.kill()
                process.waitForFinished(1200)
            process.deleteLater()

    def load_picture(self):
        self.stop_render()
        self.picture = None
        self.canvas.setText("Loading page…")
        self.canvas.adjustSize()
        proc = QProcess(self)
        self.renderer = proc
        cmd, args = platforms.module_command("ella.documents")
        proc.finished.connect(lambda *_: self.rendered(proc))
        proc.errorOccurred.connect(lambda *_: self.rendered(proc))
        proc.start(cmd, args + [self.doc["id"], str(self.seq), self.doc["digest"]])

    def rendered(self, proc):
        if self.renderer is not proc:
            return
        pic = QPixmap()
        if not pic.loadFromData(proc.readAllStandardOutput(), "PNG"):
            self.canvas.setText("Page unavailable")
            self.canvas.adjustSize()
        else:
            self.picture = pic
            self.fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self, self.fit)

    def toggle_zoom(self):
        self.zoomed = not self.zoomed
        self.zoom.setText("Fit page" if self.zoomed else "Actual size")
        self.fit()

    def fit(self):
        if self.picture:
            pix = self.picture
            if not self.zoomed:
                pix = pix.scaled(
                    self.scroll.viewport().size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
            self.canvas.setPixmap(pix)
            self.canvas.resize(pix.size())

    def toggle_edit(self):
        if not self.text.isReadOnly():
            self.save()
            return
        self.text.setReadOnly(False)
        self.text.setExtraSelections([])
        self.text.setFocus()
        self.edit.setText("Save text")
        self.origin.setText("Corrections are saved in ELLA only.")
        self.cancel.show()
        for control in (self.prev, self.next, self.number, self.open_button):
            control.setEnabled(False)

    def save(self):
        if self.text.isReadOnly():
            return
        try:
            c.correct(
                self.db, self.doc["id"], self.doc["digest"], self.seq, self.text.toPlainText()
            )
        except (ValueError, sqlite3.Error) as exc:
            error(self, exc)
            return
        self.load(self.seq, True)
        self.owner.refresh_results()

    def show_links(self):
        menu = QMenu(self)
        for key in c.backlinks(self.db, self.doc)[:50]:
            doc = c.document(self.db, key)
            if doc:
                menu.addAction(
                    doc["rel"].replace("&", "&&"), lambda d=doc: platforms.open_original(d, 1)
                )
        if not menu.actions():
            menu.addAction("No backlinks in this vault").setEnabled(False)
        menu.exec(self.links.mapToGlobal(self.links.rect().bottomLeft()))

    def open_original(self):
        if self.open_button.isEnabled() and self.owner.open_document(self.doc, self.seq):
            self.accept()

    def reject(self):
        if (
            not self.text.isReadOnly()
            and self.text.document().isModified()
            and not question(self, "Discard edits?", "Close without saving your changes?")
        ):
            return
        super().reject()
