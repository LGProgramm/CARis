"""Eine mehrdeutige Fundstelle anhand des Originalausschnitts entscheiden."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QVBoxLayout

from schwaerzen import fold, pdf
from stand import CHOICES

from .design import btn, lab


def explanation(conflict, names):
    if conflict.expanded:
        matching = [n for n in names if fold(n.split()[-1]) == fold(conflict.part)]
        if len(matching) == 1:
            return f"Gesucht wurde „{matching[0]}“. Hier stimmt nur der Nachname überein."
        return "Der Nachname passt zur Suche. Prüfe, wer hier gemeint ist."
    kind = conflict.kind.removeprefix("OCR ")
    return {
        "Firma / Konflikt": "Der Name könnte zu einer Firma gehören.",
        "Vorname / Konflikt": "Hier steht nur ein Vorname aus deiner Suche.",
        "Kontext / Konflikt": "Die Wörter könnten zu unterschiedlichen Personen gehören.",
    }.get(kind, "Der markierte Text lässt sich keiner Person sicher zuordnen.")


def sample(page, area, masks):
    """Ausschnitt mit der gleichen Zugabe von zwei Punkten wie beim Export."""
    clip = (area + (-3, -3, 3, 3)) * page.rotation_matrix & page.rect
    if clip.is_empty:
        raise ValueError("Ausschnitt liegt außerhalb der Seite.")
    scale = min(320 / clip.width, 68 / clip.height, 5)
    matrix = pdf.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=matrix, clip=clip, alpha=False)
    for mask in masks:
        box = (mask + (-2, -2, 2, 2)) * page.rotation_matrix * matrix
        rect = box.irect & pix.irect
        if not rect.is_empty:
            if not pix.set_rect(rect, (0, 0, 0)):
                raise ValueError("Ausschnitt konnte nicht geschwärzt werden.")
    result = QPixmap.fromImage(
        QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
    )
    result.setDevicePixelRatio(2)
    return result


class DecisionDialog(QDialog):
    def __init__(self, view, location, count):
        super().__init__(view)
        if view.window().testAttribute(Qt.WA_DontShowOnScreen):
            self.setAttribute(Qt.WA_DontShowOnScreen)
        self.setWindowTitle("Schwärzung festlegen")
        self.setFixedWidth(490)
        self.choice = None
        self.buttons = {}
        p, n = location
        conflict = view.conflicts[location]
        hits = view.items[p][0]
        kind, _, on = hits[n]
        current = CHOICES.get(kind)
        name = conflict.full or view.hits.item(n).data(Qt.UserRole)[0]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 21, 24, 20)
        layout.setSpacing(10)
        layout.addWidget(lab(f"Seite {p + 1}   ·   Schwärzung festlegen", "caption"))
        layout.addWidget(lab(name, "section", True))
        layout.addWidget(lab(explanation(conflict, view.config[0]), "muted", True))

        area = conflict.expanded or conflict.boxes
        others = [
            b for i, (_, boxes, active) in enumerate(hits) if i != n and active for b in boxes
        ]
        overlaps = any((b + (-2, -2, 2, 2)).intersects(a) for b in others for a in area)
        if overlaps:
            layout.addWidget(
                lab("Weitere aktive Markierungen überdecken diese Stelle.", "alert", True)
            )
        if current:
            layout.addWidget(lab(f"Aktuelle Wahl · {kind}", "good"))
        elif on:
            previous = f"„{conflict.part}“" if conflict.part else "der Treffer"
            layout.addWidget(
                lab(
                    f"Aktuell ist {previous} zur Schwärzung markiert.",
                    "caption",
                    True,
                )
            )
        layout.addSpacing(3)
        options = (
            [("full", "Ganzen Namen schwärzen"), ("part", "Nur Nachnamen schwärzen")]
            if conflict.expanded
            else [("part", "Markierten Text schwärzen")]
        )
        options.append(("keep", "Hier nicht schwärzen" if overlaps else "Sichtbar lassen"))
        samples = {}
        if len(area) == 1:
            try:
                page = view.doc[p]
                for choice, _ in options:
                    _, boxes, active = conflict.resolve(choice)
                    samples[choice] = sample(page, area[0], others + (boxes if active else []))
            except (ValueError, RuntimeError):
                samples.clear()
        if not samples:
            layout.addWidget(
                lab("Bitte die markierte Stelle auf der PDF-Seite kontrollieren.", "caption", True)
            )
        for choice, label in options:
            button = btn(label, lambda key=choice: self.choose(key))
            button.setStyleSheet("text-align:left; padding-left:14px; min-height:38px;")
            if samples:
                preview = lab()
                preview.setAttribute(Qt.WA_TransparentForMouseEvents)
                preview.setPixmap(samples[choice])
                row = QHBoxLayout(button)
                row.setContentsMargins(0, 0, 14, 0)
                row.addWidget(preview, 0, Qt.AlignRight | Qt.AlignVCenter)
            layout.addWidget(button)
            self.buttons[choice] = button
        self.repeat = QCheckBox(self)
        if count:
            extra = (
                "eine weitere offene Stelle" if count == 1 else f"{count} weitere offene Stellen"
            )
            self.repeat.setText(f"Auch für {extra} mit genau diesem Namen")
            layout.addWidget(self.repeat)
        else:
            self.repeat.hide()
        cancel = btn("Abbrechen", self.reject)
        layout.addWidget(cancel, 0, Qt.AlignRight)
        cancel.setFocus()

    def choose(self, choice):
        self.choice = choice
        self.accept()
