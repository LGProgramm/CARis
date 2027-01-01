"""Ergänzende wörtliche Suche während der Prüfung."""

import re
from dataclasses import dataclass, field

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication, QLineEdit

import stand
from schwaerzen import analyse, compile_names


def phrase(text):
    # Wie in analyse() am Zeilenende getrennte Wörter zusammensetzen.
    text = re.sub(r"[-‐]\r?\n", "", text)
    return " ".join(text.split())


class QuickInput(QLineEdit):
    pasted = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("quickInput")
        self.setPlaceholderText("Text einfügen (Strg+V)")
        self.setToolTip(
            "Einfügen sucht sofort auf allen Seiten. Getippten Text mit Eingabe übernehmen. "
            "Bei Wortteilen kannst du die ganzen Wörter auswählen."
        )
        self.setAccessibleName("Suchbegriff auf allen Seiten schwärzen")
        self.setClearButtonEnabled(True)
        self.setMinimumWidth(84)
        self.setMaximumWidth(275)
        self.setFixedHeight(32)
        self.setAcceptDrops(False)

    def paste(self):
        value = phrase(QApplication.clipboard().text())
        if value:
            self.pasted.emit(value)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Paste):
            if not event.isAutoRepeat():
                self.paste()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu()
        for action in menu.actions():
            if action.objectName() == "edit-paste":
                paste = QAction("Einfügen und überall schwärzen", menu)
                paste.setEnabled(action.isEnabled())
                paste.triggered.connect(self.paste)
                menu.insertAction(action, paste)
                menu.removeAction(action)
                break
        menu.exec(event.globalPos())
        menu.deleteLater()


@dataclass
class QuickEdit:
    before: dict = field(default_factory=dict)
    after: dict = field(default_factory=dict)
    first_row: dict = field(default_factory=dict)
    parts: dict = field(default_factory=dict)
    matches: int = 0
    pages: int = 0
    activated: int = 0

    def summary(self):
        if not self.matches:
            return "Kein Treffer im Dokument"
        count = "1 Seite" if self.pages == 1 else f"{self.pages} Seiten"
        if not self.activated:
            return f"{self.matches} Treffer bereits aktiv"
        return f"{self.matches} Treffer auf {count} · {self.activated} neu aktiv"


def _key(boxes):
    return tuple(tuple(b) for b in boxes)


def _quick_hit(p, bounds, kind, areas):
    boxes = [b & bounds for b in areas]
    if not boxes or any(b.is_empty for b in boxes):
        raise ValueError(f"Treffer außerhalb der Seite {p + 1}. Bitte manuell prüfen.")
    label = stand.QUICK_KINDS[1] if kind.startswith("OCR") else stand.QUICK_KINDS[0]
    return label, boxes


def collect_parts(index, p, page, parts):
    if not parts:
        return
    bounds = page.rect * page.derotation_matrix
    for label, occurrences in parts.items():
        target = index.setdefault(label, [])
        for word, kind, areas in occurrences:
            target.append((word, p, *_quick_hit(p, bounds, kind, areas)))


def pending_groups(items, *sources):
    """Gleiche Fundstellen nur einmal anbieten, auch bei mehreren Suchbegriffen."""
    groups = {}
    labels = {}
    seen = set()
    existing = {}
    spellings = {}
    for index in sources:
        for label, occurrences in index.items():
            for word, p, kind, boxes in occurrences:
                key = _key(boxes)
                if (p, key) in seen:
                    continue
                seen.add((p, key))
                if p not in existing:
                    active, skipped, covered = [], {}, set()
                    for old_kind, areas, on in items[p][0]:
                        if on:
                            active.extend(areas)
                            covered.add(_key(areas))
                        elif old_kind != "Manuell":
                            skipped[_key(areas)] = (
                                "Entscheidung offen"
                                if old_kind.endswith("Konflikt")
                                else "ausgelassen"
                            )
                    existing[p] = active, skipped, covered
                active, skipped, covered = existing[p]
                # Auch ein ganzer Name oder ein größerer Rahmen kann das Wort abdecken.
                if key in covered or (
                    active and all(any(area.contains(b) for area in active) for b in boxes)
                ):
                    continue
                labels[label] = None
                name = spellings.setdefault(word.lower(), word)
                groups.setdefault((name, skipped.get(key, "")), []).append((p, kind, boxes))
    return groups, list(labels)


def part_edit(items, conflicts, selected):
    by_page = {}
    for occurrences in selected:
        for p, kind, boxes in occurrences:
            by_page.setdefault(p, []).append((kind, boxes))
    result = QuickEdit(pages=len(by_page))
    for p, found in by_page.items():
        result.matches += len(found)
        _merge(items[p][0], conflicts, p, found, result)
    return result


def _merge(hits, conflicts, page, found, result):
    """Unveränderte Treffer behalten ihre Reihenfolge und ihre Einzelentscheidungen."""
    split = next((i for i, hit in enumerate(hits) if hit[0] == "Manuell"), len(hits))
    automatic = hits[:split]
    existing = {}
    for i, (_, areas, _) in enumerate(automatic):
        conflict = conflicts.get((page, i))
        if conflict:
            existing[_key(conflict.boxes)] = (i, "part")
            if conflict.expanded:
                existing[_key(conflict.expanded)] = (i, "full")
        else:
            existing[_key(areas)] = (i, None)

    for kind, areas in found:
        key = _key(areas)
        if key in existing:
            i, choice = existing[key]
            old_kind, old_areas, on = automatic[i]
            if (
                on
                and not old_kind.endswith("Konflikt")
                and (choice != "full" or stand.CHOICES.get(old_kind) == "full")
            ):
                continue
            automatic[i] = (
                conflicts[page, i].resolve(choice) if choice else [old_kind, old_areas, True]
            )
        else:
            i = len(automatic)
            existing[key] = (i, None)
            automatic.append([kind, areas, True])
        result.first_row.setdefault(page, i)
        result.activated += 1
    if page in result.first_row:
        result.before[page] = hits.copy()
        result.after[page] = automatic + hits[split:]


def search_steps(doc, items, conflicts, value, ocr):
    """Erst nach der letzten Seite übernehmen. Abbruch lässt die Prüfung unberührt."""
    pattern = compile_names([], ocr=ocr, terms=[value])
    result = QuickEdit()
    for p, page in enumerate(doc):
        parts = {}
        hits, _ = analyse(page, pattern, word_parts=parts)
        collect_parts(result.parts, p, page, parts)
        if hits:
            bounds = page.rect * page.derotation_matrix
            found = [_quick_hit(p, bounds, kind, areas) for kind, areas in hits]
            result.matches += len(found)
            result.pages += 1
            _merge(items[p][0], conflicts, p, found, result)
        yield p + 1, len(doc), "Auf allen Seiten suchen"
    return result
