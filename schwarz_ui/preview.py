"""Read-only view of the verified export bytes. No source pages or mask overlays."""

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QIntValidator, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QVBoxLayout,
)

from schwaerzen import pdf

from .design import box, btn, lab
from .sheet import Sheet, page_pixmap


class Thumbnails(QListWidget):
    """Render only visible thumbnails and keep the result while the proof is active."""

    def __init__(self):
        super().__init__()
        self.document = None
        self.setAccessibleName("Seiten der Exportvorschau")
        self.setMinimumHeight(55)
        self.setUniformItemSizes(True)
        self.setIconSize(QSize(64, 88))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.timer = QTimer(self, singleShot=True, interval=20)
        self.timer.timeout.connect(self.visible_pages)
        self.verticalScrollBar().valueChanged.connect(lambda _: self.timer.start())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "timer"):
            self.timer.start()

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()

    def populate(self, document):
        self.blockSignals(True)
        self.timer.stop()
        self.document = document
        self.clear()
        if document is not None:
            for i in range(len(document)):
                item = QListWidgetItem(f"  {i + 1}")
                item.setSizeHint(QSize(110, 100))
                item.setToolTip(f"Seite {i + 1}")
                self.addItem(item)
        self.blockSignals(False)
        self.timer.start()

    def visible_pages(self):
        if self.document is None or not self.isVisible():
            return
        first = self.indexAt(QPoint(2, 2)).row()
        if first < 0:
            return
        for n in range(first, min(self.count(), first + self.height() // 100 + 2)):
            row = self.item(n)
            if row.icon().isNull():
                try:
                    page = self.document[n]
                    pix = page_pixmap(page, min(128 / page.rect.width, 176 / page.rect.height))
                    pix.setDevicePixelRatio(2)
                    row.setIcon(QIcon(pix))
                except Exception:
                    row.setToolTip(f"Seite {n + 1} ohne Miniaturansicht")
                    continue
                self.timer.start()
                break


class ExportPreview(QFrame):
    edit_requested = Signal()
    save_requested = Signal()
    misses_requested = Signal()
    failed = Signal(str)
    page_changed = Signal(int)

    def __init__(self):
        super().__init__()
        self.document = None
        self.proof = None
        self.index = 0
        self.counts = []
        self.thumbs = Thumbnails()
        self.thumbs.currentRowChanged.connect(self.show_page)
        self.setObjectName("desk")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header, h = box(False, "bar", (20, 12, 16, 12), 12)
        info, v = box(gap=3)
        v.addWidget(lab("Exportvorschau", "section"))
        self.details = lab("", "caption")
        self.details.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        v.addWidget(self.details)
        h.addWidget(info, 1)
        self.edit = btn("Seite bearbeiten", self.edit_requested.emit, "draw")
        self.save = btn(
            "PDF speichern unter …",
            self.save_requested.emit,
            "save",
            "primary",
            "Dateinamen und Speicherort wählen (Strg+S)",
        )
        self.save.setEnabled(False)
        h.addWidget(self.edit)
        h.addWidget(self.save)
        layout.addWidget(header)
        tools, t = box(False, "bar", (12, 6, 12, 6), 4)
        self.before = btn(
            "", lambda: self.show_page(self.index - 1), "back", "tool", "Vorherige Seite"
        )
        self.after = btn(
            "", lambda: self.show_page(self.index + 1), "next", "tool", "Nächste Seite"
        )
        self.number = QLineEdit()
        self.number.setAlignment(Qt.AlignCenter)
        self.number.setAccessibleName("Vorschauseite")
        self.number.setFixedWidth(52)
        self.number.setValidator(QIntValidator(1, 999999, self))
        self.number.returnPressed.connect(self.enter_page)
        self.number.editingFinished.connect(lambda: self.number.setText(str(self.index + 1)))
        self.total = lab("", "muted")
        for control in (self.before, self.number, self.total, self.after):
            t.addWidget(control)
        t.addStretch()
        self.sheet = Sheet()
        self.sheet.set_mode("eye")
        self.sheet.fit_whole = True
        self.sheet.setAccessibleName("Fertiges PDF vor dem Speichern")
        self.sheet.failed.connect(self.failed.emit)
        self.sheet.page_changed.connect(self.update_controls)
        self.zoom = lab("", "caption")
        self.zoom.setMinimumWidth(48)
        self.zoom.setAlignment(Qt.AlignCenter)
        self.sheet.scaled.connect(self.zoom_label)
        t.addWidget(
            btn(
                "",
                lambda: self.sheet.set_scale(self.sheet.factor / 1.2),
                "minus",
                "tool",
                "Verkleinern",
            )
        )
        t.addWidget(self.zoom)
        t.addWidget(
            btn(
                "",
                lambda: self.sheet.set_scale(self.sheet.factor * 1.2),
                "plus",
                "tool",
                "Vergrößern",
            )
        )
        self.width_button = btn("Seitenbreite", lambda: self.fit(False), "fit", "tool")
        self.whole_button = btn("Ganze Seite", lambda: self.fit(True), "file", "tool")
        for control in [self.width_button, self.whole_button]:
            control.setCheckable(True)
            t.addWidget(control)
        layout.addWidget(tools)
        layout.addWidget(self.sheet, 1)
        footer, f = box(False, "bar", (16, 9, 16, 9), 16)
        self.status = lab("", "muted", True)
        f.addWidget(self.status, 1)
        self.misses = btn("", self.misses_requested.emit, "warn", "attention")
        f.addWidget(self.misses)
        self.note = lab("Noch nicht gespeichert", "caption")
        f.addWidget(self.note)
        layout.addWidget(footer)
        for key, fn in [
            ("PgDown", lambda: self.show_page(self.index + 1)),
            ("PgUp", lambda: self.show_page(self.index - 1)),
            ("Escape", self.edit_requested.emit),
        ]:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(fn)

    def zoom_label(self, percent):
        self.zoom.setText(f"{percent} %")
        self.width_button.setChecked(self.sheet.fit and not self.sheet.fit_whole)
        self.whole_button.setChecked(self.sheet.fit and self.sheet.fit_whole)

    def fit(self, whole):
        self.sheet.fit_whole = whole
        self.sheet.set_scale(None)
        if self.sheet.document is not None:
            self.sheet.align_page(self.index)

    def clear(self, *, keep_proof=False):
        self.save.setEnabled(False)
        self.sheet.reset()
        self.thumbs.populate(None)
        if self.document is not None:
            self.document.close()
        self.document = None
        if not keep_proof:
            self.proof = None
        self.counts = []

    def prepare(self, proof, items):
        self.clear()
        self.document = pdf.open(stream=proof.pdf_bytes, filetype="pdf")
        if len(self.document) != len(items):
            raise ValueError("Seitenzahl der Vorschau stimmt nicht überein.")
        self.proof = proof
        self.counts = [sum(on for _, _, on in hits) for hits, _ in items]
        self.thumbs.populate(self.document)
        self.total.setText(f"von {len(items)}")
        size = f"{len(proof.pdf_bytes) / 1_000_000:.2f}".replace(".", ",")
        count = sum(self.counts)
        masks = "1 Schwärzung" if count == 1 else f"{count} Schwärzungen"
        self.details.setText(f"PDF    ·    {size} MB    ·    {masks}")
        self.sheet.fit = True
        self.sheet.fit_whole = True

    def enter_page(self):
        self.show_page(int(self.number.text() or "0") - 1)
        self.number.setText(str(self.index + 1))

    def show_page(self, n):
        if self.document is None or not 0 <= n < len(self.document):
            return
        self.save.setEnabled(False)
        try:
            self.sheet.load(self.document, n)
        except Exception as exc:
            self.failed.emit(str(exc))
            return
        self.update_controls(n)

    def update_controls(self, n):
        self.index = n
        self.number.setText(str(n + 1))
        self.before.setEnabled(n > 0)
        self.after.setEnabled(n + 1 < len(self.document))
        self.thumbs.blockSignals(True)
        self.thumbs.setCurrentRow(n)
        self.thumbs.scrollToItem(self.thumbs.item(n))
        self.thumbs.blockSignals(False)
        count = self.counts[n]
        self.status.setText(
            f"Seite {n + 1}   ·   "
            + (
                "Keine Schwärzung"
                if not count
                else "1 Schwärzung"
                if count == 1
                else f"{count} Schwärzungen"
            )
        )
        self.save.setEnabled(True)
        self.page_changed.emit(n)
