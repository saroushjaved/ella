"""ELLA desktop entry point."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import sys
from pathlib import Path

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from . import VERSION
from . import catalog as c
from .desktop import Palette
from .settings import error
from .style import SHEET


def application():
    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName("ELLA")
    app.setApplicationVersion(VERSION)
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("ella.ico"))))
    app.setStyle("Fusion")
    font = QFont()
    font.setFamilies(["Segoe UI", "DejaVu Sans", "Arial", "Liberation Sans"])
    font.setPixelSize(14)
    app.setFont(font)
    app.setStyleSheet(SHEET)
    app.setQuitOnLastWindowClosed(False)
    return app


def main():
    app = application()
    try:
        folder = c.home()
        folder.mkdir(exist_ok=True, parents=True)
        name = (
            "ella-search-"
            + hashlib.sha256(os.fsencode(os.path.normcase(folder.resolve()))).hexdigest()[:24]
        )
        lock = QLockFile(str(folder / "desktop.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(250):
            sock = QLocalSocket()
            sock.connectToServer(name)
            if sock.waitForConnected(1800):
                sock.disconnectFromServer()
                return 0
            error(None, "ELLA could not reach the running app. Please try again.")
            return 1
        db = c.connect()
        c.initialize(db)
        palette = Palette(db)
        server = QLocalServer()
        server.setSocketOptions(QLocalServer.UserAccessOption)
        QLocalServer.removeServer(name)
        if not server.listen(name):
            error(None, "Could not start the local ELLA session.")
            return 1
    except (sqlite3.Error, OSError, RuntimeError) as exc:
        error(
            None,
            f"Could not open the ELLA index. Check folder permissions and available disk space.\n\n{exc}",
        )
        return 1

    def activate():
        while server.hasPendingConnections():
            peer = server.nextPendingConnection()
            peer.disconnectFromServer()
            peer.deleteLater()
        palette.summon()

    server.newConnection.connect(activate)
    if (
        "--background" not in sys.argv
        or not palette.roots
        or palette.shortcut_problem
        or not QSystemTrayIcon.isSystemTrayAvailable()
    ):
        QTimer.singleShot(0, palette, palette.summon)
    app.aboutToQuit.connect(palette.shutdown)
    try:
        return app.exec()
    finally:
        server.close()
        db.close()
        lock.unlock()


if __name__ == "__main__":
    raise SystemExit(main())
