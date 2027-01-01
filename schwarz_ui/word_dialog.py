"""Vollständige Wörter zur Schwärzung im ganzen Dokument auswählen."""

from PySide6.QtCore import QEvent, QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QStyledItemDelegate,
    QVBoxLayout,
)

from .design import btn, lab


def places(n):
    return "1 Stelle" if n == 1 else f"{n} Stellen"


def pages(rows):
    numbers = sorted({p + 1 for p, _, _ in rows})
    if len(numbers) > 4:
        return f"auf {len(numbers)} Seiten"
    return "auf Seite " + ", ".join(map(str, numbers))


class WordRows(QStyledItemDelegate):
    """Ein Klick auf den Text hat dieselbe Wirkung wie auf das Kästchen."""

    def editorEvent(self, event, model, option, index):
        if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            checked = index.data(Qt.CheckStateRole) == Qt.Checked.value
            return model.setData(index, Qt.Unchecked if checked else Qt.Checked, Qt.CheckStateRole)
        return super().editorEvent(event, model, option, index)


class WordDialog(QDialog):
    def __init__(self, view, labels, groups, unmatched=()):
        super().__init__(view)
        if view.window().testAttribute(Qt.WA_DontShowOnScreen):
            self.setAttribute(Qt.WA_DontShowOnScreen)
        self.setWindowTitle("Wortteile prüfen")
        self.setMinimumWidth(490)
        self.groups = groups
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)
        title = f"„{labels[0]}“ als Wortteil" if len(labels) == 1 else "Wortteile gefunden"
        title = self.fontMetrics().elidedText(title, Qt.ElideMiddle, 340)
        layout.addWidget(lab(title, "section", True))
        if len(labels) > 1:
            layout.addWidget(
                lab(" · ".join(labels[:4]) + (" …" if len(labels) > 4 else ""), "muted", True)
            )
        layout.addWidget(
            lab(
                "Die Auswahl gilt für alle Seiten. Ausgewählte Wörter und E-Mail-Adressen werden vollständig geschwärzt.",
                "muted",
                True,
            )
        )
        header = QHBoxLayout()
        header.addWidget(lab(places(sum(map(len, groups.values()))) + " gefunden", "head"))
        header.addStretch()
        self.all_button = btn("Auswahl aufheben", self.toggle_all, role="link")
        header.addWidget(self.all_button)
        layout.addLayout(header)
        self.rows = QListWidget()
        self.rows.setItemDelegate(WordRows(self.rows))
        self.rows.setAccessibleName("Gefundene Wörter und E-Mail-Adressen")
        self.rows.setWordWrap(True)
        self.rows.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rows.setStyleSheet(
            f"QListWidget {{background:{view.p['surface']};border-radius:7px;padding:4px;}}"
            "QListWidget::item {padding:8px;}"
            "QListWidget::indicator {width:17px;height:17px;}"
        )
        for (word, status), occurrences in groups.items():
            description = f"{word}    ·    {places(len(occurrences))} {pages(occurrences)}"
            if status:
                description += f"    ·    {status}"
            item = QListWidgetItem(description, self.rows)
            item.setData(Qt.UserRole, word)
            item.setToolTip(description)
            item.setCheckState(Qt.Unchecked if status else Qt.Checked)
        self.rows.itemChanged.connect(self.update_buttons)
        layout.addWidget(self.rows, 1)
        if unmatched:
            layout.addWidget(lab("Ohne Treffer im Dokument", "head"))
            missing = QPlainTextEdit()
            missing.setPlainText("\n".join(unmatched))
            missing.setReadOnly(True)
            missing.setFixedHeight(64)
            layout.addWidget(missing)
        footer = QHBoxLayout()
        footer.addStretch()
        cancel = btn("Abbrechen", self.reject)
        footer.addWidget(cancel)
        self.apply_button = btn("", self.accept, role="primary")
        footer.addWidget(self.apply_button)
        layout.addLayout(footer)
        self.update_buttons()
        self.resize(540, 226 + min(264, 44 * len(groups)) + (105 if unmatched else 0))
        self.rows.setCurrentRow(0)
        self.rows.setFocus()

    def selected(self):
        return [
            occurrences
            for i, occurrences in enumerate(self.groups.values())
            if self.rows.item(i).checkState() == Qt.Checked
        ]

    def update_buttons(self):
        selected = self.selected()
        self.all_button.setText(
            "Auswahl aufheben" if len(selected) == len(self.groups) else "Alle auswählen"
        )
        self.apply_button.setEnabled(bool(selected))
        self.apply_button.setText(f"{places(sum(map(len, selected)))} schwärzen")

    def toggle_all(self):
        state = Qt.Unchecked if len(self.selected()) == len(self.groups) else Qt.Checked
        with QSignalBlocker(self.rows):
            for i in range(self.rows.count()):
                self.rows.item(i).setCheckState(state)
        self.update_buttons()
