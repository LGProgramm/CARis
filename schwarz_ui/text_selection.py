"""Text und Zeichenpositionen der aktuell bearbeiteten PDF-Seite."""

from dataclasses import dataclass

from schwaerzen import pdf


@dataclass
class TextLine:
    bounds: pdf.Rect
    direction: tuple
    chars: list

    def distance(self, point):
        """Zeilenabstand stärker als den seitlichen Abstand zum Text gewichten."""
        r = self.bounds
        dx = max(0, r.x0 - point.x, point.x - r.x1)
        dy = max(0, r.y0 - point.y, point.y - r.y1)
        cx = abs((r.x0 + r.x1) / 2 - point.x)
        cy = abs((r.y0 + r.y1) / 2 - point.y)
        if abs(self.direction[1]) > abs(self.direction[0]):
            dx, dy, cy = dy, dx, cx
        return (dy + dx * 0.2, cy)

    def caret(self, point):
        # Position zwischen den Zeichen in Schreibrichtung.
        dx, dy = self.direction
        for i, (_, (x0, y0, x1, y1)) in enumerate(self.chars):
            if dx * (x0 + x1 - 2 * point.x) + dy * (y0 + y1 - 2 * point.y) > 0:
                return i
        return len(self.chars)


class PageText:
    def __init__(self, page):
        flags = pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES
        self.lines = []
        try:
            blocks = page.get_text("rawdict", flags=flags)["blocks"]
        except (RuntimeError, ValueError):
            # Auch eine Seite ohne lesbare Textebene bleibt manuell markierbar.
            return
        for block in blocks:
            for line in block.get("lines", ()):
                chars = [(c["c"], c["bbox"]) for span in line["spans"] for c in span["chars"]]
                if chars:
                    self.lines.append(TextLine(pdf.Rect(line["bbox"]), line["dir"], chars))

    def contains(self, point):
        return any(point in line.bounds for line in self.lines)

    def endpoint(self, point, *, start=False):
        if not self.lines:
            return None
        i, line = min(enumerate(self.lines), key=lambda entry: entry[1].distance(point))
        # Eine leere Fläche oder ein Bild soll keinen weit entfernten Text auswählen.
        if start and line.distance(point)[0] > max(
            2, min(line.bounds.height, line.bounds.width) / 3
        ):
            return None
        return i, line.caret(point)

    def select(self, anchor, point):
        """Liefert Text und Markierungsflächen in ungedrehten Seitenkoordinaten."""
        if anchor is None:
            return "", []
        (first, left), (last, right) = sorted((anchor, self.endpoint(point)))
        parts, areas = [], []
        for index in range(first, last + 1):
            line = self.lines[index]
            start = left if index == first else 0
            stop = right if index == last else len(line.chars)
            chars = line.chars[start:stop]
            if not chars:
                continue
            parts.append("".join(c for c, _ in chars))
            if start == 0 and stop == len(line.chars):
                areas.append(line.bounds)
                continue
            area = pdf.Rect(chars[0][1])
            for _, rect in chars[1:]:
                area.include_rect(rect)
            areas.append(area)
        text = "\n".join(parts).strip()
        return text, areas if text else []
