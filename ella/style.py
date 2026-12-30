"""Shared native controls and search result painting."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QTextCharFormat,
    QTextLayout,
    QTextOption,
)
from PySide6.QtWidgets import QLabel, QPushButton, QStyle, QStyledItemDelegate

from . import catalog as c

TEAL = "#116759"
INK = "#182e2c"
MUTED = "#596c69"
SHEET = """
QWidget { color:#182e2c; selection-background-color:#146c5d; selection-color:white; }
QDialog, QWidget#palette, QMenu { background:#fcfdfc; }
QWidget#palette { border:1px solid #c0cfca; border-radius:15px; }
QLabel { background:transparent; }
QLabel#heading { font-weight:600; font-size:21px; }
QLabel#tag { font-weight:700; font-size:11px; letter-spacing:1.3px; color:#166859; }
QLabel#muted { color:#596c69; font-size:13px; }
QLabel#status { color:#596c69; font-size:12px; }
QLabel#warning { color:#8a460d; font-size:13px; }
QLabel#rule { background:#dce6e1; max-height:1px; min-height:1px; }
QPushButton { border:1px solid #cbd9d4; border-radius:8px; background:#fff; padding:7px 13px; font-weight:500; }
QPushButton:hover { background:#edf5f2; border-color:#94b4ab; }
QPushButton:pressed { background:#dcece6; }
QPushButton:focus { border-color:#138272; }
QPushButton#primary { background:#116759; border-color:#116759; color:white; font-weight:600; }
QPushButton#primary:hover { background:#0b5146; }
QPushButton#primary:focus { border-color:#46d4ab; }
QPushButton#flat, QPushButton#icon { border:1px solid transparent; background:transparent; color:#355d56; padding:6px 9px; }
QPushButton#icon { padding:6px; }
QPushButton#flat:hover, QPushButton#icon:hover, QPushButton#flat:focus, QPushButton#icon:focus { background:#e7f1ed; }
QPushButton:disabled, QPushButton#flat:disabled, QPushButton#primary:disabled { color:#849590; background:#edf2f0; border-color:#e0e9e5; }
QLineEdit, QListWidget, QPlainTextEdit, QComboBox, QSpinBox {
    background:#ffffff; border:1px solid #ccd9d4; border-radius:8px; padding:6px; }
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QListWidget:focus { border-color:#418878; }
QLineEdit#query { background:transparent; border:0; padding:0; font-size:21px; }
QListWidget#results { background:transparent; padding:0; border:none; outline:0; }
QListWidget::item { padding:6px 4px; border-radius:5px; }
QListWidget::item:selected { color:#0b5146; background:#e4f2ec; }
QListWidget::item:hover:!selected { background:#f0f4f2; }
QListWidget#results::item { padding:0; }
QPlainTextEdit { padding:10px; }
QCheckBox { spacing:8px; }
QScrollArea { border:1px solid #dce6e1; border-radius:7px; background:#e9eeec; }
QScrollBar:vertical { background:transparent; width:10px; margin:2px 1px; }
QScrollBar::handle:vertical { background:#c8d7d1; border-radius:4px; min-height:26px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background:none; }
QTabWidget::pane { border:0; border-top:1px solid #dce6e1; }
QTabBar::tab { padding:10px 15px; margin-right:4px; color:#586e69; border-bottom:2px solid transparent; }
QTabBar::tab:selected { color:#0f6456; border-bottom:2px solid #146c5d; font-weight:600; }
QTabBar::tab:hover { background:#eef6f3; }
QToolTip, QMenu { background:#fcfdfc; color:#182e2c; border:1px solid #ccd9d4; padding:4px; }
QMenu::item { padding:6px 18px; }
QMenu::item:selected { background:#e4f2ec; }
"""


def label(text="", name="", wrap=False):
    widget = QLabel()
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(name)
    widget.setText(text)
    widget.setWordWrap(wrap)
    return widget


def button(text, action, name=""):
    widget = QPushButton(text)
    widget.setAutoDefault(False)
    widget.setCursor(Qt.PointingHandCursor)
    widget.setObjectName(name)
    widget.clicked.connect(action)
    return widget


def glyph(name, color=MUTED):
    """Simple 24-unit line icons, rendered at double resolution."""
    import math

    canvas = QPixmap(48, 48)
    canvas.setDevicePixelRatio(2)
    canvas.fill(Qt.transparent)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(color), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if name == "lens":
        p.drawEllipse(QRectF(3, 3, 14.6, 14.6))
        p.drawLine(16, 16, 21, 21)
    elif name == "close":
        p.drawLine(6, 6, 18, 18)
        p.drawLine(6, 18, 18, 6)
    elif name == "settings":
        p.drawEllipse(QPointF(12, 12), 3.1, 3.1)
        path = QPainterPath()
        for i in range(8):
            for step, r in ((-0.5, 8), (-0.29, 8), (-0.18, 10), (0.18, 10), (0.29, 8)):
                angle = math.pi * (i + step) / 4
                point = QPointF(12 + math.cos(angle) * r, 12 + math.sin(angle) * r)
                if path.elementCount() == 0:
                    path.moveTo(point)
                else:
                    path.lineTo(point)
        path.closeSubpath()
        p.drawPath(path)
    p.end()
    return QIcon(canvas)


def icon_button(name, description, action):
    widget = button("", action, "icon")
    widget.setIcon(glyph(name))
    widget.setIconSize(QSize(19, 19))
    widget.setToolTip(description)
    widget.setAccessibleName(description)
    return widget


def marked_line(painter, x, y, width, value, font, color):
    """Lay out literal text and style the spans identified by SQLite."""
    spans = []
    text = ""
    for piece in " ".join(value[:1600].split()).split(c.OPEN):
        word, close, rest = piece.partition(c.CLOSE)
        if close:
            mark = QTextLayout.FormatRange()
            mark.start = len(text.encode("utf-16-le")) // 2
            mark.length = len(word.encode("utf-16-le")) // 2
            fmt = QTextCharFormat()
            fmt.setBackground(QColor("#f9e8aa"))
            fmt.setForeground(QColor("#3a361b"))
            mark.format = fmt
            spans.append(mark)
        text += word + rest
    painter.save()
    painter.setFont(font)
    painter.setPen(QColor(color))
    text = painter.fontMetrics().elidedText(text, Qt.ElideRight, max(0, width))
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.NoWrap)
    layout.setTextOption(option)
    layout.setFormats(spans)
    layout.beginLayout()
    line = layout.createLine()
    if line.isValid():
        line.setLineWidth(width)
    layout.endLayout()
    layout.draw(painter, QPointF(x, y))
    painter.restore()


def file_type(hit):
    ext = hit["ext"]
    if ext == ".pdf":
        return "PDF", "#aa4234", "#fae9e5"
    if ext == ".docx":
        return "DOC", "#325c9b", "#e5edf9"
    if ext == ".pptx":
        return "PPT", "#a34c1e", "#fcf0de"
    if ext in c.IMAGES:
        return "IMG", "#257263", "#dcf2ea"
    if ext in (".md", ".markdown"):
        return "MD", "#6950a2", "#eee9f9"
    return ("TXT" if ext == ".txt" else "ELLA"), "#44605f", "#e5edeb"


class ResultDelegate(QStyledItemDelegate):
    def sizeHint(self, _option, _index):
        return QSize(200, 76)

    def paint(self, p, option, index):
        row = index.data(Qt.UserRole)
        if not row:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        rect = option.rect
        p.translate(rect.left(), rect.top())
        w = rect.width()
        selected = option.state & QStyle.State_Selected
        if selected or option.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#e1f1eb" if selected else "#f1f6f4"))
            p.drawRoundedRect(QRectF(0, 1, w, 74), 9, 9)
        tag, color, bg = file_type(row)
        p.setBrush(QColor(bg))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(12, 15, 42, 46), 8, 8)
        p.setPen(QPen(QColor(color), 1.4))
        p.drawLine(25, 27, 41, 27)
        p.drawLine(25, 31, 36, 31)
        font = QFont(option.font)
        font.setWeight(QFont.Bold)
        font.setPixelSize(10)
        p.setFont(font)
        p.drawText(12, 35, 42, 20, Qt.AlignCenter, tag)
        font.setWeight(QFont.Normal)
        font.setPixelSize(12)
        location = row["label"]
        if row["corrected"]:
            location += "  ·  Corrected"
        elif row["ocr"]:
            location += "  ·  OCR"
        p.setFont(font)
        location = p.fontMetrics().elidedText(location, Qt.ElideRight, w // 3)
        start = w - 15 - p.fontMetrics().horizontalAdvance(location)
        p.setPen(QColor(TEAL if selected else MUTED))
        p.drawText(start, 7, w - start, 21, Qt.AlignVCenter | Qt.AlignLeft, location)
        font.setPixelSize(15)
        font.setWeight(QFont.DemiBold)
        marked_line(p, 66, 7, start - 78, row["marked"], font, INK)
        font.setPixelSize(13)
        font.setWeight(QFont.Normal)
        excerpt = row["excerpt"] or row["warning"] or "No text in this passage"
        marked_line(p, 66, 30, w - 82, excerpt, font, "#344e49")
        font.setPixelSize(11)
        p.setFont(font)
        p.setPen(QColor(MUTED))
        path = row["path"].rstrip("/\\").replace("\\", "/").split("/")[-1] + "  /  " + row["rel"]
        p.drawText(
            66,
            50,
            w - 82,
            18,
            Qt.AlignVCenter | Qt.AlignLeft,
            p.fontMetrics().elidedText(path, Qt.ElideMiddle, w - 82),
        )
        p.restore()
