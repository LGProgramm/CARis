"""Qt controls for the searchable hit list and the setup area."""

from PySide6.QtCore import QEvent, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFrame,
    QStyle,
    QStyledItemDelegate,
)

from stand import CHOICES

from .design import icon


class Drop(QFrame):
    dropped = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("drop")
        self.setAcceptDrops(True)

    def state(self, value):
        self.setProperty("drag", value)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        urls = e.mimeData().urls()
        if (
            len(urls) == 1
            and urls[0].isLocalFile()
            and urls[0].toLocalFile().lower().endswith(".pdf")
        ):
            e.setDropAction(Qt.CopyAction)
            e.accept()
            self.state(True)

    def dragLeaveEvent(self, e):
        self.state(False)

    def dropEvent(self, e):
        self.state(False)
        e.setDropAction(Qt.CopyAction)
        e.accept()
        self.dropped.emit(e.mimeData().urls()[0].toLocalFile())


class HitRows(QStyledItemDelegate):
    toggled = Signal(int)

    def __init__(self, view, palette):
        super().__init__(view)
        self.view = view
        self.p = palette
        view.setItemDelegate(self)
        view.setMouseTracking(True)
        view.setUniformItemSizes(True)
        view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def sizeHint(self, option, index):
        return QSize(100, 58)

    def paint(self, painter, opt, index):
        name, kind, on = index.data(Qt.UserRole)
        p = self.p
        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing)
        r = opt.rect.adjusted(0, 1, -1, -1)
        if opt.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            painter.setBrush(QColor(p["soft"] if opt.state & QStyle.State_Selected else p["alt"]))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(r, 6, 6)
        x, y = r.left() + 10, r.top()
        box = QRect(x, y + 18, 18, 18)
        pending = kind.endswith("Konflikt")
        if pending:
            icon("warn", p["warn"]).paint(painter, box)
        else:
            painter.setPen(QPen(QColor(p["action"] if on else p["border"]), 1.4))
            painter.setBrush(QColor(p["action"] if on else p["field"]))
            painter.drawRoundedRect(box, 4, 4)
            if on:
                icon("tick", "#ffffff", 16).paint(painter, box.adjusted(1, 1, -1, -1))
        painter.setPen(QColor(p["text"]))
        font = QFont(opt.font)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        w = r.width() - 54
        painter.drawText(
            QRect(x + 30, y + 6, w, 23),
            Qt.AlignVCenter,
            painter.fontMetrics().elidedText(name, Qt.ElideRight, w),
        )
        font.setWeight(QFont.Normal)
        font.setPointSize(9)
        painter.setFont(font)
        painter.setPen(
            QColor(p["warn"] if pending else p["link"] if kind in CHOICES else p["muted"])
        )
        category = {
            "direkt": "Direkter Treffer",
            "Ähnlich": "Ähnliche Schreibweise",
            "Manuell": "Manuell markiert",
        }.get(kind, kind)
        if pending:
            text = "Jetzt entscheiden"
        elif kind in CHOICES:
            text = kind + "   ·   Ändern"
        else:
            text = category + ("   ·   Schwärzen" if on else "   ·   Ausgelassen")
        painter.drawText(
            QRect(x + 30, y + 27, w, 21),
            Qt.AlignVCenter,
            painter.fontMetrics().elidedText(text, Qt.ElideRight, w),
        )
        painter.restore()

    def editorEvent(self, event, model, opt, index):
        if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            _, kind, _ = index.data(Qt.UserRole)
            if (
                kind.endswith("Konflikt")
                or kind in CHOICES
                or event.position().x() - opt.rect.x() < 38
            ):
                self.toggled.emit(index.row())
                return True
        return False


class Toggle(QCheckBox):
    """Accessible checkbox with a high contrast on/off state in either theme."""

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Lokale Windows-Texterkennung")
        self.setToolTip("Nach Namen in Bildern und Scans suchen")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(52, 30)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.hasFocus():
            p.setPen(QPen(QColor("#2d7ff9"), 1.5))
            p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 14, 14)
        p.setPen(Qt.NoPen)
        if not self.isEnabled():
            p.setOpacity(0.55)
        p.setBrush(QColor("#246cd9" if self.isChecked() else "#707885"))
        p.drawRoundedRect(4, 4, 44, 22, 11, 11)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(29 if self.isChecked() else 7, 7, 16, 16)
        p.end()
