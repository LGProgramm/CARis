"""Gemeinsames Kontextmenü für die PDF und die Trefferliste der Prüfung."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QMenu

from .design import icon


class HitMenu(QMenu):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setObjectName("hitMenu")
        self.keys = {}
        self.sources = (view.sheet.viewport(), view.hits.viewport())
        for source in self.sources:
            source.installEventFilter(self)
        view.sheet.page_changed.connect(self.hide)
        view.stack.currentChanged.connect(self.hide)

    def keyPressEvent(self, event):
        command = self.keys.get((event.key(), event.modifiers()))
        if command is not None:
            self.hide()
            if not event.isAutoRepeat():
                command.trigger()
            return
        super().keyPressEvent(event)

    def eventFilter(self, source, event):
        if source not in self.sources:
            return super().eventFilter(source, event)
        if event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
            if event.button() != Qt.RightButton:
                return False
            # Keine Auswahl, Zeichnung oder Namensentscheidung beim Drücken auslösen.
            if event.type() == QEvent.MouseButtonRelease:
                self.open_at(source, event.position().toPoint())
            return True
        if event.type() == QEvent.ContextMenu:
            if event.reason() == QContextMenuEvent.Keyboard:
                self.open_at(source, event.pos(), keyboard=True)
            elif not self.isVisible():
                self.open_at(source, event.pos())
            return True
        return False

    def open_at(self, source, pos, keyboard=False):
        v = self.view
        if (
            v.busy
            or v.decision is not None
            or v.stack.currentIndex() != 1
            or v.sheet.page is None
            or v.sheet.mode == "eye"
        ):
            return
        v.sheet.cancel_drag()
        from_list = source is v.hits.viewport()
        text = v.sheet.selected_text() if not from_list else ""
        if keyboard:
            row = v.hits.currentRow()
            if row < 0 and not text:
                return
            pos = (
                v.hits.visualItemRect(v.hits.item(row)).center()
                if from_list
                else source.rect().center()
            )
        elif from_list:
            row = v.hits.indexAt(pos).row()
            if row < 0:
                return
        else:
            point = v.sheet.activate_at(pos)
            if point is None:
                return
            row = v.sheet.hit_at(point)
            if not v.sheet.selection_contains(point):
                text = ""
        if not text:
            v.sheet.clear_text_selection()
        v.highlight_hit(row, scroll=from_list)
        (v.hits if from_list else v.sheet).setFocus(Qt.MouseFocusReason)
        self.keys.clear()
        self.clear()
        page = v.page
        hits = v.items[page][0]
        hit = hits[row] if row >= 0 else None

        def action(label, picture, callback, key=None, modifiers=Qt.NoModifier):
            def invoke():
                # Der Bildlauf darf einen Befehl nie auf einen anderen Treffer umleiten.
                if (
                    v.busy
                    or v.stack.currentIndex() != 1
                    or v.sheet.mode == "eye"
                    or v.page != page
                    or v.items[page][0] is not hits
                ):
                    return
                if hit is None or (row < len(hits) and hits[row] is hit):
                    callback()

            color = v.p["danger" if picture == "trash" else "text"]
            command = self.addAction(icon(picture, color), label)
            command.triggered.connect(invoke)
            if key is not None:
                self.keys[key, modifiers] = command

        if text:
            action(
                "Text kopieren\tStrg+C",
                "copy",
                v.sheet.copy_selection,
                Qt.Key_C,
                Qt.ControlModifier,
            )
            action("Auf allen Seiten schwärzen", "plus", lambda: v.quick_search(text))
            self.addSeparator()
        if hit is not None:
            manual = hit[0] == "Manuell"
            title = v.hits.item(row).data(Qt.UserRole)[0] if manual else "Treffer"
            self.addAction(f"{title}   ·   Seite {page + 1}").setEnabled(False)
            if (page, row) in v.conflicts:
                label = (
                    "Schwärzung festlegen" if hit[0].endswith("Konflikt") else "Entscheidung ändern"
                )
                action(label, "review", lambda: v.edit_conflict(row))
            else:
                label = "Schwärzung deaktivieren" if hit[2] else "Schwärzung aktivieren"
                action(
                    label + "\tLeertaste",
                    "minus" if hit[2] else "tick",
                    lambda: v.toggle(row),
                    Qt.Key_Space,
                )
            if manual:
                action(
                    "Markierung löschen\tEntf", "trash", lambda: v.delete_area(row), Qt.Key_Delete
                )
            self.addSeparator()
        if v.sheet.mode == "draw":
            action("Zur Auswahl", "pointer", lambda: v.mode("pointer"))
        else:
            action("Bereich markieren", "draw", lambda: v.mode("draw"))
        action("Vorschau anzeigen", "eye", lambda: v.mode("eye"))
        if v.history:
            self.addSeparator()
            action("Rückgängig\tStrg+Z", "undo", v.undo, Qt.Key_Z, Qt.ControlModifier)
        self.setAttribute(Qt.WA_DontShowOnScreen, v.window().testAttribute(Qt.WA_DontShowOnScreen))
        self.popup(source.mapToGlobal(pos))
