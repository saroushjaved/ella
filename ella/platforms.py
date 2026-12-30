"""Windows shell integration. No command prompt, shell interpolation or path search."""

from __future__ import annotations

import ctypes
import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter, QProcess, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence

from . import catalog

WINDOWS = sys.platform == "win32"
DEFAULT_KEY = "Ctrl+Alt+Space"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "ELLA Search"
RUNTIME = Path(sys.executable).parent
LAUNCHER = RUNTIME.parent / "ELLA.exe"
BUNDLED = WINDOWS and (RUNTIME / "python313._pth").is_file()


def module_command(module):
    if BUNDLED:
        return str(RUNTIME / "python.exe"), ["-I", "-B", "-m", module]
    return sys.executable, ["-B", "-m", module]


def mcp_config(codex=False):
    command, args = module_command("ella.mcp")
    env = {} if BUNDLED else {"PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    if os.getenv("ELLA_HOME"):
        env["ELLA_HOME"] = str(catalog.home())
    if codex:
        lines = [
            "[mcp_servers.ella]",
            "command = " + json.dumps(command, ensure_ascii=False),
            "args = " + json.dumps(args),
        ]
        if env:
            lines.append("[mcp_servers.ella.env]")
            lines.extend(k + " = " + json.dumps(v, ensure_ascii=False) for k, v in env.items())
        return "\n".join(lines)
    target = {"command": command, "args": args}
    if env:
        target["env"] = env
    return json.dumps({"mcpServers": {"ella": target}}, indent=2, ensure_ascii=False)


def startup_enabled():
    if not BUNDLED:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, RUN_NAME)[0] == f'"{LAUNCHER}" --background'
    except OSError:
        return False


def startup(enabled):
    if not BUNDLED:
        raise OSError("Startup requires the Windows app.")
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, f'"{LAUNCHER}" --background')
        elif startup_enabled():
            winreg.DeleteValue(key, RUN_NAME)


def shortcut_codes(sequence):
    seq = QKeySequence(sequence)
    if seq.count() != 1:
        raise ValueError
    combination = seq[0]
    key = combination.key()
    if Qt.Key_F1 <= key <= Qt.Key_F24:
        code = 0x70 + int(key) - int(Qt.Key_F1)
    elif Qt.Key_0 <= key <= Qt.Key_9 or Qt.Key_A <= key <= Qt.Key_Z or key == Qt.Key_Space:
        code = int(key)
    else:
        raise ValueError
    flags = combination.keyboardModifiers()
    modifiers = sum(
        value
        for flag, value in (
            (Qt.AltModifier, 1),
            (Qt.ControlModifier, 2),
            (Qt.ShiftModifier, 4),
            (Qt.MetaModifier, 8),
        )
        if flags & flag
    )
    if not modifiers & (1 | 2 | 8):
        raise ValueError
    return modifiers | 0x4000, code


class Hotkey(QAbstractNativeEventFilter):
    """Keep the old key registered until Windows accepts the replacement."""

    def __init__(self, callback):
        super().__init__()
        self.callback = callback
        self.registered = None
        self.slot = 0x4511

    def change(self, sequence):
        try:
            codes = shortcut_codes(sequence)
        except ValueError:
            return "Use Ctrl, Alt or Win with a letter, number, function key or Space."
        if codes == self.registered:
            return ""
        new_slot = self.slot ^ 1
        if WINDOWS and not ctypes.windll.user32.RegisterHotKey(None, new_slot, *codes):
            return "That shortcut is in use. Please choose a different one."
        self.release()
        self.slot, self.registered = new_slot, codes
        return ""

    def release(self):
        if self.registered and WINDOWS:
            ctypes.windll.user32.UnregisterHotKey(None, self.slot)
        self.registered = None

    def nativeEventFilter(self, kind, message):
        if WINDOWS and kind in (b"windows_dispatcher_MSG", b"windows_generic_MSG"):
            from ctypes.wintypes import MSG

            msg = MSG.from_address(int(message))
            if msg.message == 0x0312 and msg.wParam == self.slot:
                self.callback()
                return True, 0
        return False, 0


def default_pdf_reader():
    """Ask Windows for the current PDF association. Never parse a command string."""
    if not WINDOWS:
        return None
    buf = ctypes.create_unicode_buffer(32768)
    size = ctypes.c_ulong(len(buf))
    result = ctypes.windll.shlwapi.AssocQueryStringW(0, 2, ".pdf", "open", buf, ctypes.byref(size))
    if not result and Path(buf.value).is_absolute() and Path(buf.value).is_file():
        return Path(buf.value)
    return None


def pdf_arguments(reader, path, seq):
    name = reader.name.lower()
    if name == "sumatrapdf.exe":
        return ["-page", str(seq), str(path)]
    if name in ("acrord32.exe", "acrobat.exe"):
        return ["/A", f"page={seq}", str(path)]
    if name in ("msedge.exe", "chrome.exe", "firefox.exe", "brave.exe"):
        return [path.as_uri() + f"#page={seq}"] if path.is_absolute() else None
    return None


def open_original(doc, seq):
    path = catalog.verified_path(doc)
    if not path:
        return False
    if doc["vault"] and doc["ext"] in (".md", ".markdown"):
        if QDesktopServices.openUrl(QUrl.fromEncoded(catalog.obsidian_uri(path).encode())):
            return True
    if doc["ext"] == ".pdf" and (reader := default_pdf_reader()):
        if args := pdf_arguments(reader, path, seq):
            if QProcess.startDetached(str(reader), args)[0]:
                return True
    if WINDOWS and doc["ext"] == ".ellanote":
        editor = Path(os.environ["SystemRoot"]) / "System32" / "notepad.exe"
        if editor.is_file() and QProcess.startDetached(str(editor), [str(path)])[0]:
            return True
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
