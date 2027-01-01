from dataclasses import dataclass

from schwaerzen import pdf

QUICK_KINDS = ("Schnellsuche", "OCR Schnellsuche")


CHOICES = {
    "Ganzer Name": "full",
    "Nur Nachname": "part",
    "Treffer schwärzen": "part",
    "Sichtbar lassen": "keep",
}


@dataclass(frozen=True, slots=True)
class Conflict:
    """Unveränderte Fundstelle aus der Analyse, auch nach mehreren Entscheidungen."""

    kind: str
    boxes: list[pdf.Rect]
    full: str = ""
    part: str = ""
    expanded: list[pdf.Rect] | None = None

    def resolve(self, choice):
        if choice == "full" and self.expanded:
            return ["Ganzer Name", self.expanded, True]
        if choice == "part":
            return ["Nur Nachname" if self.expanded else "Treffer schwärzen", self.boxes, True]
        if choice == "keep":
            return ["Sichtbar lassen", self.boxes, False]
        raise ValueError("Diese Entscheidung passt nicht zur Fundstelle.")
