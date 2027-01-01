"""Eigenständige, auch als QWidget verwendbare PDF-Prüfung."""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QSignalBlocker, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIntValidator, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFileDialog,
    QFrame,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import stand
from ausgabe import pdf_target, preview_steps, same_file_version, save_preview_steps
from schwaerzen import analyse, compile_names, pdf

from .controls import Drop, HitRows, Toggle
from .decision import DecisionDialog
from .design import (
    DARK,
    LIGHT,
    box,
    btn,
    color_icons,
    icon,
    illustration,
    lab,
    logo,
    style,
)
from .hit_menu import HitMenu
from .preview import ExportPreview
from .quick_search import (
    QuickEdit,
    QuickInput,
    collect_parts,
    part_edit,
    pending_groups,
    phrase,
    search_steps,
)
from .sheet import Sheet, page_pixmap
from .word_dialog import WordDialog, places

BASE = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class DeletedArea:
    hit: list


def progress_bar():
    w = QProgressBar()
    w.setTextVisible(False)
    w.setValue(0)
    return w


def flexible(w):
    w.setMinimumWidth(0)
    w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return w


def line():
    w = QFrame()
    w.setObjectName("line")
    return w


def warning_text(hits, risks, ocr):
    parts = []
    if any(k.endswith("Konflikt") for k, b, on in hits):
        parts.append("Entscheidung zur Schwärzung offen.")
    if "Bild" in risks or "Kein Text" in risks:
        parts.append("Bildtext prüfen." if ocr else "OCR aus. Bilder von Hand prüfen.")
    if "OCR ohne Text" in risks:
        parts.append("OCR fand keinen Text.")
    if "Zeichencodierung" in risks:
        parts.append("Unlesbare Zeichen prüfen.")
    if "Vektorgrafik" in risks:
        parts.append("Grafiken prüfen.")
    if "Annotation/Formular" in risks:
        parts.append("Formular oder Anmerkung prüfen.")
    return " ".join(parts)


def needs_review(hits, risks):
    return risks or any(
        kind not in ("direkt", "Suchbegriff") and kind not in stand.CHOICES for kind, _, _ in hits
    )


class RedactionView(QFrame):
    def __init__(self, parent=None, dark=True):
        super().__init__(parent)
        self.setObjectName("Workspace")
        self.p = DARK if dark else LIGHT
        self.doc = None
        self.path = None
        self.items = []
        self.conflicts = {}
        self.decision = None
        self.page = 0
        self.checked = set()
        self.history = []
        self.busy = False
        self.dirty = False
        self.dest = None
        self.saved_version = None
        self.config = None
        self.unmatched = []
        self.initial_parts = {}
        self.quick_parts = {}
        self.part_dialog = None
        self.job = None
        self._running = QTimer(self, singleShot=True)
        self._running.timeout.connect(self.step)
        self._show_wait = QTimer(self, singleShot=True)
        self._show_wait.timeout.connect(lambda: self.stack.setCurrentIndex(3))
        from PySide6.QtWidgets import QHBoxLayout

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.stack = QStackedWidget()
        self.preview = ExportPreview()
        self.preview.edit_requested.connect(lambda: self.go(1))
        self.preview.save_requested.connect(self.choose_dest)
        self.preview.misses_requested.connect(self.show_misses)
        self.preview.failed.connect(self.proof_error)
        self.proof_index = 0
        self.side = self.sidebar()
        row.addWidget(self.side)
        row.addWidget(self.stack, 1)
        self.stack.addWidget(self.setup_view())
        self.stack.addWidget(self.review_view())
        self.stack.addWidget(self.export_view())
        self.stack.addWidget(self.wait_view())
        self.stack.addWidget(self.preview)
        self.apply_theme(self.p)
        self.bindings = {}
        for key, fn in [
            ("Ctrl+S", self.save_pdf),
            ("Ctrl+O", self.choose),
            ("Ctrl+Z", self.undo),
            ("Ctrl+Return", self.confirm),
            ("PgDown", lambda: self.jump(self.page + 1)),
            ("PgUp", lambda: self.jump(self.page - 1)),
            ("Escape", lambda: self.mode("pointer")),
        ]:
            shortcut = QShortcut(QKeySequence(key), self)
            self.bindings[key] = shortcut
            shortcut.setAutoRepeat(False)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda f=fn: self.shortcut(f))
        self.go(0)
        self.hits.installEventFilter(self)
        self.sheet.installEventFilter(self)
        self.hit_menu = HitMenu(self)

    def sidebar(self):
        w, s = box(True, "side", (12, 16, 12, 12), 4)
        w.setFixedWidth(220)
        brand, b = box(False, "brand", (13, 10, 12, 10), 10)
        mark = lab()
        mark.setPixmap(logo())
        b.addWidget(mark)
        words, c = box(gap=0)
        c.addWidget(lab("PDF-PRÜFUNG", "origin"))
        c.addWidget(lab("CARis", "product"))
        b.addWidget(words, 1)
        s.addWidget(brand)
        s.addSpacing(19)
        s.addWidget(lab("Arbeitsbereich", "group"))
        self.nav = []
        for i, (text, pic) in enumerate(
            [("Dokument", "file"), ("Seiten prüfen", "review"), ("Exportvorschau", "eye")]
        ):
            button = btn(text, lambda n=i: self.go(n), pic, "nav")
            button.setCheckable(True)
            self.nav.append(button)
            s.addWidget(button)
        s.addSpacing(10)
        self.pages_box, layout = box(gap=5)
        self.progress_label = lab("", "group")
        layout.addWidget(self.progress_label)
        self.progress = progress_bar()
        layout.addWidget(self.progress)
        self.pages = QListWidget()
        self.pages.setAccessibleName("Seitenübersicht")
        self.pages.setUniformItemSizes(True)
        self.pages.setIconSize(QSize(16, 16))
        self.pages.setMinimumHeight(40)
        self.pages.currentRowChanged.connect(lambda i: self.jump(i) if i != self.page else None)
        layout.addWidget(self.pages, 1)
        self.riskbtn = btn("Nächster Hinweis", self.next_risk, "warn", "flat")
        layout.addWidget(self.riskbtn)
        s.addWidget(self.pages_box, 1)
        self.preview_pages, pane = box(gap=8)
        pane.addWidget(lab("PDF-Seiten", "group"))
        pane.addWidget(self.preview.thumbs, 1)
        s.addWidget(self.preview_pages, 1)
        self.spacer = QWidget()
        s.addWidget(self.spacer, 1)
        self.pdf_button = btn(
            "PDF speichern …",
            self.save_pdf,
            "save",
            "flat",
            "Geschwärzte PDF über die Exportvorschau speichern (Strg+S)",
        )
        s.addWidget(self.pdf_button)
        s.addWidget(line())
        self.theme = btn("", self.switch_theme, "sun", "flat")
        s.addWidget(self.theme)
        s.addWidget(btn("Bedienhilfe", self.help, "help", "flat"))
        return w

    def setup_view(self):
        content, layout = box(True, "Workspace", 32, 18)
        self.setup_layout = layout
        title, t = box(False)
        col, c = box(gap=4)
        c.addWidget(lab("PDF schwärzen", "title"))
        c.addWidget(
            lab(
                "Trage Namen, Adressen oder andere Suchbegriffe ein. Ein Eintrag pro Zeile.",
                "muted",
                True,
            )
        )
        title.setMinimumHeight(65)
        t.addWidget(col, 1)
        t.addWidget(btn("Musterakte öffnen", self.example, "demo"))
        layout.addWidget(title)
        layout.addSpacing(4)
        cards, row = box(False, gap=18)
        left, a = box(True, "card", 22, 10)
        right, b = box(True, "card", 22, 10)
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        a.addWidget(lab("Dokument", "section"))
        a.addWidget(lab("Eine PDF-Datei von diesem Gerät", "muted"))
        self.drop = Drop()
        self.drop.dropped.connect(self.load_path)
        dl = QVBoxLayout(self.drop)
        dl.setSpacing(10)
        dl.setContentsMargins(14, 14, 14, 14)
        dl.addStretch()
        self.drop_image = lab()
        self.drop_image.setAlignment(Qt.AlignCenter)
        dl.addWidget(self.drop_image)
        self.filename = flexible(lab("PDF hier ablegen", "head"))
        self.filename.setAlignment(Qt.AlignCenter)
        dl.addWidget(self.filename)
        self.filesize = lab("", "caption")
        self.filesize.setAlignment(Qt.AlignCenter)
        self.filesize.hide()
        dl.addWidget(self.filesize)
        self.openbutton = btn("Datei auswählen", self.choose, "open")
        dl.addWidget(self.openbutton, 0, Qt.AlignHCenter)
        dl.addStretch()
        self.drop.setMinimumHeight(205)
        self.drop_layout = dl
        self.card_layouts = [a, b]
        a.addSpacing(5)
        a.addWidget(self.drop, 1)

        def search_input(title, hint, example):
            header, buttons = box(False, gap=4)
            buttons.addWidget(lab(title, "section"))
            buttons.addStretch()
            edit = QPlainTextEdit()
            edit.setAccessibleName(title)
            edit.setPlaceholderText(example)
            edit.setTabChangesFocus(True)
            edit.textChanged.connect(self.update_setup)
            edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
            edit.setMinimumHeight(72)
            buttons.addWidget(
                btn(
                    "",
                    lambda: self.import_list(edit),
                    "open",
                    "tool",
                    title + " aus Textdatei ergänzen",
                )
            )
            b.addWidget(header)
            b.addWidget(lab(hint, "caption", True))
            b.addWidget(edit, 1)
            return edit

        self.names = search_input(
            "Bekannte Namen",
            "Sucht auch nach Initialen und Namensvarianten.",
            "Alpha Testfall\nBeta Muster",
        )
        b.addSpacing(3)
        self.terms = search_input(
            "Adressen und Begriffe",
            "Ganze Einträge werden markiert. Wortteile kannst du prüfen.",
            "Testobjekt 17\nProjekt Speicherhof\nSH-26-018",
        )
        layout.addWidget(cards, 1)
        opt, o = box(False, "card", (22, 16, 22, 16), 16)
        self.ocr_layout = o
        self.ocr_icon = lab()
        o.addWidget(self.ocr_icon)
        col, c = box(gap=3)
        c.addWidget(lab("Texterkennung für Bilder", "head"))
        c.addWidget(
            lab("Windows-OCR sucht zusätzlich in Scans und eingebetteten Bildern.", "muted", True)
        )
        o.addWidget(col, 1)
        self.ocr = Toggle()
        self.ocr.setCursor(Qt.PointingHandCursor)
        self.ocr.toggled.connect(self.update_setup)
        o.addWidget(self.ocr)
        layout.addWidget(opt)
        footer, f = box(False, gap=9)
        self.lock = lab()
        f.addWidget(self.lock)
        self.local = lab(
            "Die Verarbeitung erfolgt lokal. Das Original bleibt erhalten.", "muted", True
        )
        f.addWidget(self.local, 1)
        self.revert = btn(
            "Verwerfen",
            self.revert_inputs,
            "undo",
            "link",
            "Suchangaben der letzten Analyse wiederherstellen",
        )
        f.addWidget(self.revert)
        self.start = btn("Analyse starten", self.begin, "review", "primary")
        f.addWidget(self.start)
        layout.addWidget(footer)
        return content

    def review_view(self):
        w, layout = box(gap=0)
        heading, h = box(False, "bar", (20, 11, 14, 11), 6)
        self.doc_label = flexible(lab("", "section"))
        h.addWidget(self.doc_label, 1)
        self.quick_result = lab("", "caption")
        self.quick_result.hide()
        h.addWidget(self.quick_result)
        self.misses = btn("", self.show_misses, "warn", "attention")
        h.addWidget(self.misses)
        self.before = btn("", lambda: self.jump(self.page - 1), "back", "tool", "Vorherige Seite")
        h.addWidget(self.before)
        self.num = QLineEdit()
        self.num.setFixedWidth(50)
        self.num.setAlignment(Qt.AlignCenter)
        self.num.setAccessibleName("Seitenzahl")
        self.num.setValidator(QIntValidator(1, 999999, self))
        self.num.returnPressed.connect(self.jump_input)
        h.addWidget(self.num)
        self.pages_total = lab("", "muted")
        h.addWidget(self.pages_total)
        self.after = btn("", lambda: self.jump(self.page + 1), "next", "tool", "Nächste Seite")
        h.addWidget(self.after)
        h.addSpacing(16)
        self.page_status = lab("", "caption")
        h.addWidget(self.page_status)
        layout.addWidget(heading)
        body, m = box(False, gap=0)
        layout.addWidget(body, 1)
        desk, d = box(True, "desk", 0, 0)
        m.addWidget(desk, 1)
        tools, t = box(False, "bar", (10, 6, 10, 6), 2)
        d.addWidget(tools)
        self.modes = {}
        self.modegroup = QButtonGroup(self)
        for pic, text in [("pointer", "Auswahl"), ("draw", "Markieren"), ("eye", "Vorschau")]:
            button = btn(
                text,
                lambda k=pic: self.mode(k),
                pic,
                "tool",
                {
                    "pointer": "Auf Treffer klicken oder mit der linken Maustaste Text auswählen",
                    "draw": "Rechteck zum Schwärzen aufziehen",
                    "eye": "Schwärzungen als schwarze Flächen anzeigen",
                }[pic],
            )
            self.modegroup.addButton(button)
            button.setCheckable(True)
            self.modes[pic] = button
            t.addWidget(button)
        t.addSpacing(8)
        self.quick_input = QuickInput()
        self.quick_input.pasted.connect(self.quick_search)
        self.quick_input.returnPressed.connect(self.quick_search)
        self.quick_input.textEdited.connect(lambda _: self.quick_result.hide())
        t.addWidget(self.quick_input, 3)
        self.quick_button = btn(
            "Alle schwärzen",
            self.quick_search,
            "plus",
            "quick",
            "Eingabe oder ausgewählten PDF-Text auf allen Seiten schwärzen",
        )
        self.quick_button.setEnabled(False)
        self.quick_input.textChanged.connect(self.update_quick)
        t.addWidget(self.quick_button)
        t.addStretch()
        self.undo_button = btn(
            "", self.undo, "undo", "tool", "Letzte Änderung zurücknehmen (Strg+Z)"
        )
        t.addWidget(self.undo_button)
        t.addWidget(
            btn(
                "",
                lambda: self.sheet.set_scale(self.sheet.factor / 1.2),
                "minus",
                "tool",
                "Verkleinern",
            )
        )
        self.zoom = lab("100 %", "caption")
        self.zoom.setMinimumWidth(47)
        self.zoom.setAlignment(Qt.AlignCenter)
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
        t.addWidget(
            btn("", lambda: self.sheet.set_scale(None), "fit", "tool", "Seitenbreite einpassen")
        )
        self.sheet = Sheet()
        self.sheet.text_selected.connect(self.selection_changed)
        self.sheet.scaled.connect(lambda n: self.zoom.setText(f"{n} %"))
        self.sheet.selected.connect(self.select_on_page)
        self.sheet.drawn.connect(self.add_area)
        self.sheet.failed.connect(self.page_error)
        self.sheet.page_changed.connect(lambda i: self.jump(i, scroll=True))
        self.sheet.coverage_changed.connect(self.update_batch, Qt.QueuedConnection)
        d.addWidget(self.sheet, 1)
        self.inspector, r = box(True, "panel", (16, 18, 16, 16), 9)
        self.inspector.setFixedWidth(300)
        m.addWidget(self.inspector)
        self.hit_count = lab("", "section")
        r.addWidget(self.hit_count)
        self.hit_summary = lab("", "muted", True)
        r.addWidget(self.hit_summary)
        self.decision_button = btn(
            "Jetzt entscheiden",
            self.decide_next,
            "warn",
            "attention",
            "Offene Schwärzung auf dieser Seite bearbeiten",
        )
        r.addWidget(self.decision_button)
        self.notice = lab("", "alert", True)
        r.addWidget(self.notice)
        self.hits = QListWidget()
        self.hits.setAccessibleName("Treffer dieser Seite")
        self.delegate = HitRows(self.hits, self.p)
        self.delegate.toggled.connect(self.toggle)
        self.hits.currentRowChanged.connect(self.select_from_list)
        r.addWidget(self.hits, 1)
        self.empty_hits = lab(
            "Keine Treffer. Prüfe auch unmarkierten Text und Bilder.", "muted", True
        )
        r.addWidget(self.empty_hits, 1)
        r.addWidget(line())
        self.instruction = lab("", "caption", True)
        r.addWidget(self.instruction)
        self.check_button = btn(
            "Seite bestätigen",
            self.confirm,
            "tick",
            "primary",
            "Seite nach Sichtprüfung bestätigen (Strg+Eingabe)",
        )
        self.batch_button = btn(
            "Gelesene Seiten bestätigen",
            self.confirm_batch,
            "pages",
            "",
            "Nur vollständig angezeigte Seiten ohne offene Entscheidungen gemeinsam bestätigen",
        )
        r.addWidget(self.batch_button)
        r.addWidget(self.check_button)
        return w

    def export_view(self):
        w, layout = box(margin=32, gap=16)
        layout.addWidget(lab("Export", "title"))
        self.out_name = flexible(lab("", "muted"))
        layout.addWidget(self.out_name)
        layout.addSpacing(8)
        row, t = box(False, gap=12)
        self.stats = []
        for caption in ("Seiten geprüft", "Schwärzungen", "Ausgelassen"):
            card, s = box(True, "card", 18, 4)
            count = lab("", "count")
            self.stats.append(count)
            s.addWidget(count)
            s.addWidget(lab(caption, "muted"))
            t.addWidget(card, 1)
        layout.addWidget(row)
        card, c = box(True, "card", 22, 12)
        self.out_title = lab("", "section")
        self.out_text = lab("", "muted", True)
        c.addWidget(self.out_title)
        c.addWidget(self.out_text)
        self.out_misses = btn("", self.show_misses, "warn", "attention")
        c.addWidget(self.out_misses, 0, Qt.AlignLeft)
        self.out_path = lab("", "good", True)
        self.out_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        c.addWidget(self.out_path)
        bar, b = box(False)
        self.resume = btn("Zur Prüfung", self.resume_review, "back")
        b.addWidget(self.resume)
        b.addStretch()
        self.save_again = btn(
            "Speichern unter …",
            self.choose_dest,
            "save",
            tip="Geprüfte PDF erneut speichern (Strg+S)",
        )
        b.addWidget(self.save_again)
        self.export_button = btn("Vorschau erstellen", self.open_export, "eye", "primary")
        b.addWidget(self.export_button)
        c.addWidget(bar)
        layout.addWidget(card)
        layout.addWidget(
            lab(
                "Die Bildprüfung kontrolliert die gespeicherten Pixel. Übersehene Namen und falsch gesetzte Markierungen erkennt sie nicht.",
                "muted",
                True,
            )
        )
        layout.addStretch()
        return w

    def wait_view(self):
        w, layout = box(margin=32, gap=14)
        layout.addStretch()
        self.task_title = lab("", "title")
        self.task_text = lab("", "muted")
        self.task_bar = progress_bar()
        layout.addWidget(self.task_title)
        layout.addWidget(self.task_text)
        layout.addWidget(self.task_bar)
        self.cancel = btn("Abbrechen", self.abort, "x")
        layout.addWidget(self.cancel, 0, Qt.AlignRight)
        layout.addStretch()
        return w

    def apply_theme(self, p):
        self.p = p
        self.setStyleSheet(style(p))
        self.theme.setText("Heller Modus" if p is DARK else "Dunkler Modus")
        self.theme.setProperty("pic", "sun" if p is DARK else "moon")
        self.lock.setPixmap(icon("lock", p["muted"]).pixmap(18, 18))
        self.ocr_icon.setPixmap(icon("ocr", p["link"], 26).pixmap(26, 26))
        self.delegate.p = p
        self.hits.viewport().update()
        if self.doc is None:
            self.drop_image.setPixmap(illustration(p))
        if self.items:
            self.fill_pages()
        color_icons(self, p)

    def switch_theme(self):
        self.apply_theme(LIGHT if self.p is DARK else DARK)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = self.width()
        compact = self.height() < 715
        for layout, pad in [
            (self.setup_layout, 18 if compact else 32),
            *((layout, 14 if compact else 22) for layout in self.card_layouts),
        ]:
            layout.setContentsMargins(pad, pad, pad, pad)
        self.setup_layout.setSpacing(7 if compact else 18)
        for card in self.card_layouts:
            card.setSpacing(6 if compact else 10)
        self.ocr_layout.setContentsMargins(18, 9 if compact else 16, 18, 9 if compact else 16)
        self.drop_layout.setSpacing(5 if compact else 10)
        self.side.setFixedWidth(220 if width >= 1160 else 192)
        self.inspector.setFixedWidth(302 if width >= 1240 else 262)
        for k, title in zip(("pointer", "draw", "eye"), ("Auswahl", "Markieren", "Vorschau")):
            self.modes[k].setText(title if width >= 1260 else "")
        self.quick_button.setText("Alle schwärzen" if width >= 1380 else "")
        self.update_quick()
        if self.path:
            QTimer.singleShot(0, self.update_filename)

    def ask(self, title, text, action="Fortfahren"):
        dlg = QMessageBox(QMessageBox.Question, title, text, parent=self)
        dlg.setTextFormat(Qt.PlainText)
        yes = dlg.addButton(action, QMessageBox.AcceptRole)
        no = dlg.addButton("Abbrechen", QMessageBox.RejectRole)
        dlg.setDefaultButton(no)
        dlg.exec()
        return dlg.clickedButton() == yes

    def error(self, exc):
        dlg = QMessageBox(QMessageBox.Warning, "CARis", "", parent=self)
        dlg.setTextFormat(Qt.PlainText)
        dlg.setText(str(exc) or "Vorgang fehlgeschlagen.")
        dlg.exec()

    def update_search_notice(self):
        groups, _ = pending_groups(self.items, self.initial_parts, self.quick_parts)
        count = len(self.unmatched)
        message = ""
        if groups:
            message = f"Wortteile prüfen ({sum(map(len, groups.values()))})"
            if count:
                message += f" · {count} ohne Treffer"
        elif count:
            message = "1 Begriff ohne Treffer" if count == 1 else f"{count} Begriffe ohne Treffer"
        for button in (self.misses, self.out_misses, self.preview.misses):
            button.setText(message)
            button.setVisible(bool(message))

    def show_parts(self, groups, labels, unmatched=()):
        if self.busy or self.part_dialog is not None or self.decision is not None:
            return
        dialog = WordDialog(self, labels, groups, unmatched)
        self.part_dialog = dialog

        def finish(result):
            self.part_dialog = None
            dialog.deleteLater()
            if result == QDialog.Accepted:
                edit = part_edit(self.items, self.conflicts, dialog.selected())
                if self.stack.currentIndex() != 1:
                    self.go(1)
                if self.sheet.mode == "eye":
                    self.mode("pointer")
                self.finish_quick(edit)

        dialog.finished.connect(finish)
        dialog.open()

    def show_misses(self):
        groups, labels = pending_groups(self.items, self.initial_parts, self.quick_parts)
        if groups:
            return self.show_parts(groups, labels, self.unmatched)
        dlg = QDialog(self)
        dlg.setWindowTitle("Adressen und Begriffe ohne Treffer")
        dlg.resize(490, 320)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addWidget(
            lab(
                "Diese Eingaben wurden auf keiner Seite gefunden. Prüfe Schreibweise, Zeilenumbrüche und Bilder. Die Namenssuche wird hier nicht ausgewertet.",
                "muted",
                True,
            )
        )
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText("\n".join(self.unmatched))
        layout.addWidget(text)
        layout.addWidget(btn("Schließen", dlg.accept), 0, Qt.AlignRight)
        dlg.exec()

    def help(self):
        QMessageBox.information(
            self,
            "Bedienhilfe",
            "1. Namen oben eintragen. Für Adressen, Aktenzeichen und andere Begriffe unten den vollständigen Suchtext eingeben. Ein Eintrag pro Zeile. Die optionale Windows-OCR kann Bildtext übersehen.\n\n"
            "2. In „Auswahl“ mit der Maus über Text ziehen. Strg+C kopiert ihn. Strg+V im Feld der Prüfleiste schwärzt die Wortfolge auf allen Seiten. Alternativ die Auswahl direkt mit + übernehmen. Bei Wortteilen wie „Wohn“ die ganzen Wörter unter „Wortteile prüfen“ auswählen. Strg+Z nimmt die Ergänzung zurück. Bei reinen Bildern den Text eintippen und gegebenenfalls OCR einschalten.\n\n"
            "Das Kästchen schaltet die Schwärzung um. Rot bedeutet aktiv, blau gestrichelt bedeutet ausgelassen. Bei gelben Hinweisen den Namen anklicken und die Schwärzung festlegen. Andere Flächen können darüberliegen.\n\n"
            "3. Mit „Markieren“ fehlende Stellen einrahmen. Per Rechtsklick auf den Rahmen oder den Listeneintrag kannst du eine eigene Markierung löschen. Ein entferntes Häkchen lässt den Rahmen zum späteren Aktivieren stehen. Die Vorschau zeigt die schwarzen Flächen. Vollständig angezeigte Seiten können nach dem Lesen gemeinsam bestätigt werden.\n\n"
            "4. Nach der letzten Bestätigung öffnet sich die Exportvorschau. Mit „Seite bearbeiten“ kannst du korrigieren. Mit „PDF speichern unter …“ wählst du Dateinamen und Speicherort. Gespeichert wird nur die angezeigte PDF.\n\n"
            "Die Markierungen lassen sich nur in der laufenden Sitzung bearbeiten. Beim Speichern wird „_geschwärzt“ an den ursprünglichen Dateinamen angehängt.\n\n"
            "Strg+S   Zum PDF-Export, in der Vorschau PDF speichern\nStrg+Z   Änderung zurücknehmen\nStrg+Eingabe   Seite bestätigen\nBild ↑ / ↓   Seite wechseln\nLeertaste   Treffer umschalten\nEntf   Ausgewählte eigene Markierung löschen\n\n"
            "Entwürfe vor Weitergabe unabhängig prüfen. Dateien nur an zugelassenen Speicherorten ablegen.",
        )

    def saved_pdf_available(self):
        try:
            return self.dest is not None and same_file_version(
                self.dest.lstat(), self.saved_version
            )
        except OSError:
            return False

    def may_leave(self):
        if self.busy:
            return False
        if not self.dirty or self.saved_pdf_available():
            return True
        return self.ask(
            "Prüfung verwerfen?",
            "Die gespeicherte PDF fehlt oder wurde verändert. Mit „Abbrechen“ kannst du die geprüfte PDF erneut speichern."
            if self.dest
            else "Die letzte Fassung wurde noch nicht als PDF gespeichert. Beim Verwerfen gehen deine Änderungen verloren.",
            "Verwerfen",
        )

    def shortcut(self, fn):
        if self.busy:
            return
        if self.hit_menu.isVisible():
            self.hit_menu.hide()
            if fn != self.undo:
                return
        if fn == self.choose:
            if self.stack.currentIndex() == 0:
                fn()
        elif fn == self.save_pdf or self.stack.currentIndex() == 1:
            fn()

    def selection_changed(self, text):
        if text:
            self.quick_result.hide()
            self.quick_input.setText("")
        self.update_quick()

    def update_quick(self):
        selected = self.sheet.selected_text()
        editable = self.sheet.mode != "eye"
        self.quick_input.setEnabled(editable)
        if self.width() < 1030:
            placeholder = "Auswahl" if selected else "Strg+V"
        elif selected:
            placeholder = "Strg+V oder + drücken"
        elif self.width() < 1140:
            placeholder = "Text einfügen"
        else:
            placeholder = "Text einfügen (Strg+V)"
        self.quick_input.setPlaceholderText(placeholder)
        enabled = editable and bool(self.quick_input.text().strip() or selected)
        self.quick_button.setEnabled(enabled)
        self.quick_button.setIcon(icon("plus", "#ffffff" if enabled else self.p["muted"]))

    def quick_search(self, text=""):
        if (
            self.busy
            or self.decision is not None
            or self.part_dialog is not None
            or self.stack.currentIndex() != 1
            or self.sheet.mode == "eye"
            or self.sheet.page is None
        ):
            return
        value = phrase(text or self.quick_input.text().strip() or self.sheet.selected_text())
        if not value:
            return
        if len(value) > self.quick_input.maxLength():
            return self.show_quick_result("Bitte kürzeren Text auswählen", True)
        self.quick_result.hide()
        self.quick_input.setText(value)
        self.sheet.cancel_drag()
        self.start_job(
            search_steps(self.doc, self.items, self.conflicts, value, self.config[2]),
            "Suchbegriff ergänzen",
            1,
        )

    def finish_quick(self, result, from_search=False):
        self._show_wait.stop()
        self.stack.widget(1).setEnabled(True)
        self.stack.setCurrentIndex(1)
        if result is None:
            self.quick_input.setFocus()
            self.quick_input.selectAll()
            return
        if from_search:
            self.quick_parts, result.parts = result.parts, {}
            self.update_search_notice()
            if self.quick_parts and not result.matches:
                groups, labels = pending_groups(self.items, self.quick_parts)
                if groups:
                    self.quick_input.setFocus()
                    self.quick_input.selectAll()
                    self.show_quick_result("Nur als Wortteil gefunden")
                    self.show_parts(groups, labels)
                else:
                    count = sum(map(len, self.quick_parts.values()))
                    self.quick_input.clear()
                    self.sheet.clear_text_selection()
                    self.sheet.setFocus()
                    self.show_quick_result(f"{places(count)} bereits aktiv")
                return
        if result.after:
            # Trefferlisten bleiben dieselben Objekte, auch auf sichtbaren Nachbarseiten.
            for page, hits in result.after.items():
                self.items[page][0][:] = hits
            result.after.clear()
            self.history.append((self.page, -1, result))
            self.sheet.active = -1
            self.jump(self.page, scroll=True)
            self.changed(result.before)
            if self.page in result.first_row and self.sheet.page is not None:
                # Nur die Liste zum Treffer rollen. Die Leseposition im PDF bleibt gleich.
                row = result.first_row[self.page]
                self.highlight_hit(row)
                self.hits.scrollToItem(self.hits.item(row))
        if result.matches:
            self.sheet.clear_text_selection()
            self.quick_input.setText("")
            self.sheet.setFocus()
        else:
            self.quick_input.setFocus()
            self.quick_input.selectAll()
        self.show_quick_result(result.summary(), not result.matches)

    def show_quick_result(self, message, warning=False):
        self.quick_result.setText(message)
        self.quick_result.setStyleSheet("color:" + self.p["warn" if warning else "good"])
        self.quick_result.show()
        QTimer.singleShot(0, self.update_filename)

    def reset_quick(self):
        self.quick_parts = {}
        self.quick_input.setText("")
        self.quick_result.hide()
        self.sheet.clear_text_selection()

    def eventFilter(self, obj, event):
        if (
            event.type() == QEvent.KeyPress
            and obj in (self.sheet, self.hits)
            and (
                event.key() == Qt.Key_Menu
                or (event.key() == Qt.Key_F10 and event.modifiers() == Qt.ShiftModifier)
            )
        ):
            self.hit_menu.open_at(obj.viewport(), obj.viewport().rect().center(), keyboard=True)
            return True
        if (
            event.type() == QEvent.KeyPress
            and obj in (self.sheet, self.hits)
            and event.key() == Qt.Key_Delete
            and event.modifiers() == Qt.NoModifier
        ):
            if not event.isAutoRepeat():
                self.delete_area(self.hits.currentRow())
            return True
        if (
            event.type() == QEvent.KeyPress
            and obj in (self.sheet, self.hits)
            and (
                event.key() == Qt.Key_Space
                or (
                    event.key() in (Qt.Key_Return, Qt.Key_Enter)
                    and event.modifiers() == Qt.NoModifier
                    and (self.page, self.hits.currentRow()) in self.conflicts
                )
            )
        ):
            if not event.isAutoRepeat():
                self.toggle(self.hits.currentRow())
            return True
        return super().eventFilter(obj, event)

    def go(self, index, build=True):
        if self.busy or (index and (not self.items or self.current_inputs() != self.config)):
            return
        if self.stack.currentIndex() == 4 and index != 2:
            self.proof_index = self.preview.index
            self.page = self.preview.index
            self.preview.sheet.timer.stop()
        for n, b in enumerate(self.nav):
            b.setEnabled(n == 0 or bool(self.items))
            b.setChecked(n == index)
        show_proof = (
            index == 2
            and self.preview.proof is not None
            and not self.dest
            and len(self.checked) == len(self.items)
        )
        self.preview_pages.setVisible(show_proof)
        self.pages_box.setVisible(index == 1)
        self.spacer.setVisible(index != 1 and not show_proof)
        self.pdf_button.setVisible(index == 1)
        for key, shortcut in self.bindings.items():
            shortcut.setEnabled(index == 1 or key in ("Ctrl+O", "Ctrl+S"))
        if show_proof:
            if self.stack.currentIndex() != 4:
                self.stack.setCurrentIndex(4)
                self.preview.show_page(min(self.proof_index, len(self.items) - 1))
                self.preview.sheet.setFocus()
            color_icons(self, self.p)
            return
        self.stack.setCurrentIndex(index)
        if index == 0:
            self.update_setup()
        elif index == 1:
            self.jump(self.page)
            self.sheet.setFocus()
        else:
            self.update_export()
            if build and not self.dest and len(self.checked) == len(self.items):
                self.open_export()
        color_icons(self, self.p)

    def revert_inputs(self):
        names, terms, ocr = self.config
        self.names.setPlainText("\n".join(names))
        self.terms.setPlainText("\n".join(terms))
        self.ocr.setChecked(ocr)
        self.update_setup()

    def current_inputs(self):
        names = tuple(
            dict.fromkeys(t.strip() for t in self.names.toPlainText().splitlines() if t.strip())
        )
        terms = tuple(
            dict.fromkeys(t.strip() for t in self.terms.toPlainText().splitlines() if t.strip())
        )
        return names, terms, self.ocr.isChecked()

    def update_setup(self):
        names, terms, ocr = self.current_inputs()
        unchanged = self.items and self.current_inputs() == self.config
        self.start.setText(
            "Zur Prüfung"
            if unchanged
            else "Analyse starten"
            if names or terms or not self.path
            else "Manuell prüfen"
        )
        self.start.setEnabled(self.doc is not None)
        changed = bool(self.items and not unchanged)
        for button in self.nav[1:]:
            button.setEnabled(bool(self.items) and not changed)
        self.revert.setVisible(changed)
        if changed:
            self.local.setText("Geänderte Eingaben gelten erst nach einer neuen Analyse.")
        elif self.path and not names and not terms:
            self.local.setText("Ohne Suchangaben markierst du alle Stellen von Hand.")
        else:
            self.local.setText("Die Verarbeitung erfolgt lokal. Das Original bleibt erhalten.")
        if self.path:
            QTimer.singleShot(0, self.update_filename)
        color_icons(self, self.p)

    def update_filename(self):
        if not self.path:
            return
        for field in (self.filename, self.doc_label, self.out_name):
            path = self.dest if field is self.out_name and self.dest else self.path
            width = max(100, field.width() - 4)
            field.setText(field.fontMetrics().elidedText(path.name, Qt.ElideMiddle, width))
            field.setToolTip(str(path))

    def import_list(self, edit):
        path, _ = QFileDialog.getOpenFileName(
            self, "Einträge aus Textdatei ergänzen", "", "Textdateien (*.txt)"
        )
        if path:
            try:
                edit.appendPlainText(Path(path).read_text(encoding="utf-8-sig"))
            except Exception as exc:
                self.error(exc)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "PDF auswählen", "", "PDF (*.pdf)")
        if path:
            self.load_path(path)

    def example(self):
        if (
            not self.items
            and (self.names.toPlainText().strip() or self.terms.toPlainText().strip())
            and not self.ask(
                "Musterakte", "Eingaben durch die Suchangaben der Musterakte ersetzen?"
            )
        ):
            return
        if self.load_path(BASE / "Musterakte.pdf"):
            self.terms.setPlainText("Testobjekt 17\nSH-26-018")
            self.names.setPlainText("Alpha Testfall\nBeta Muster\nGamma Beispiel")
            self.begin()

    def load_path(self, path):
        if self.busy:
            return False
        path = Path(path)
        doc = None
        try:
            data = path.read_bytes()
            doc = pdf.open(stream=data, filetype="pdf")
            if not doc.is_pdf or doc.needs_pass or len(doc) == 0:
                raise ValueError("Bitte eine gültige, nicht passwortgeschützte PDF auswählen.")
            cover = doc[0]
            thumb = page_pixmap(cover, min(275 / cover.rect.width, 228 / cover.rect.height))
            thumb.setDevicePixelRatio(2)
        except Exception as exc:
            if doc is not None:
                doc.close()
            self.error(exc)
            return False
        if self.items and not self.ask(
            "Dokument wechseln",
            "Die bisherige Prüfung wird geschlossen. Nicht gespeicherte Änderungen gehen verloren.",
            "Dokument wechseln",
        ):
            doc.close()
            return False
        self.sheet.reset()
        self.reset_quick()
        if self.doc is not None:
            self.doc.close()
        self.drop_proof()
        self.proof_index = 0
        self.doc, self.path = doc, path
        self.sheet.fit = True
        self.items = []
        self.initial_parts = {}
        self.unmatched = []
        self.conflicts.clear()
        self.page = 0
        self.dest = self.config = None
        self.checked.clear()
        self.history.clear()
        self.hits.clear()
        self.pages.clear()
        self.dirty = False
        self.drop_image.setPixmap(thumb)
        self.filesize.setText(
            f"{len(doc)} "
            + ("Seite" if len(doc) == 1 else "Seiten")
            + f"    ·    {max(1, len(data) // 1024):,} KB".replace(",", ".")
        )
        self.filesize.show()
        self.openbutton.setText("Andere PDF wählen")
        self.go(0)
        return True

    def begin(self):
        if self.busy or self.doc is None:
            return
        if self.items and self.config == self.current_inputs():
            return self.go(1)
        if self.items and not self.ask(
            "Neue Analyse",
            "Eine neue Analyse ersetzt alle Entscheidungen und manuellen Markierungen.",
            "Neu analysieren",
        ):
            return
        self.pending_config = self.current_inputs()
        self.start_job(self.analyse_steps(), "Dokument analysieren", 0)

    def analyse_steps(self):
        names, terms, ocr = self.pending_config
        pattern = compile_names(names, ocr, terms) if names or terms else None
        result = []
        conflicts = {}
        parts = {}
        for i, page in enumerate(self.doc):
            if pattern:
                pairs = {}
                page_parts = {}
                hits, risks = analyse(page, pattern, conflicts=pairs, word_parts=page_parts)
                collect_parts(parts, i, page, page_parts)
                for n, (kind, boxes) in enumerate(hits):
                    if kind.endswith("Konflikt"):
                        conflicts[i, n] = stand.Conflict(kind, boxes, *pairs.get(n, ()))
            else:
                hits, risks = [], ["Manuelle Prüfung"]
            result.append(([[k, b, not k.endswith("Konflikt")] for k, b in hits], risks))
            yield i + 1, len(self.doc), "Textsuche" if pattern else "Seiten vorbereiten"
        self.drop_proof()
        self.proof_index = 0
        self.reset_quick()
        self.items = result
        self.conflicts = conflicts
        self.config = self.pending_config
        missing = list(pattern.unmatched) if pattern else []
        self.initial_parts = parts
        self.unmatched = [label for label in missing if label not in parts]
        self.update_search_notice()
        self.history.clear()
        self.checked.clear()
        self.dest = None
        self.dirty = False
        self.page = 0

    def start_job(self, steps, title, origin):
        self.sheet.timer.stop()
        self.preview.sheet.timer.stop()
        self.origin = origin
        self.busy = True
        self.side.setEnabled(False)
        if origin == 1:
            # Kurze Suchen lassen den Prüfbereich stehen. Längere bleiben abbrechbar.
            self.stack.widget(1).setEnabled(False)
            self._show_wait.start(300)
        else:
            self.stack.setCurrentIndex(3)
        self.task_title.setText(title)
        self.task_text.setText("Vorbereitung …")
        self.task_bar.setValue(0)
        self.job = steps
        self._running.start(1)

    def step(self):
        try:
            done, total, phase = next(self.job)
            self.task_bar.setValue(round(done * 100 / total))
            self.task_text.setText(
                f"{phase}   ·   Seite {(done - 1) % len(self.doc) + 1} von {len(self.doc)}"
            )
            if done == total:
                self.cancel.setEnabled(False)
            self._running.start(0 if self.origin == 1 else 1)
        except StopIteration as finished:
            self.end_job(True, finished.value)
        except Exception as exc:
            self.end_job(False)
            self.error(exc)

    def abort(self):
        if not self.busy:
            return
        self._running.stop()
        try:
            self.job.close()
        except Exception as exc:
            self.error(exc)
        finally:
            self.end_job(False)

    def end_job(self, success, result=None):
        self.cancel.setEnabled(True)
        self.job = None
        self.busy = False
        self.side.setEnabled(True)
        if success and self.origin == 0:
            self.fill_pages()
            self.go(1)
        elif self.origin == 0:
            self.go(0)
        elif self.origin == 1:
            self.finish_quick(result if success else None, from_search=True)
        elif self.origin == 2:
            if success:
                try:
                    self.preview.prepare(result, self.items)
                except Exception as exc:
                    self.proof_error(str(exc))
                    return
            self.go(2, build=False)
        else:
            if success:
                self.dest = self.pending_dest
                self.saved_version = result
                # Nur die geprüften Bytes für „Speichern unter“ behalten.
                self.preview.clear(keep_proof=True)
            self.go(2, build=False)
            if self.dest:
                self.save_again.setFocus()
        QTimer.singleShot(0, self.update_filename)

    def fill_pages(self):
        self.pages.blockSignals(True)
        self.pages.clear()
        for i, (hits, risks) in enumerate(self.items):
            item = QListWidgetItem()
            item.setSizeHint(QSize(110, 31))
            self.pages.addItem(item)
            self.style_page(i)
        self.pages.setCurrentRow(self.page)
        self.pages.blockSignals(False)
        self.update_status()

    def style_page(self, i):
        hits, risks = self.items[i]
        info = warning_text(hits, risks, self.config[2])
        item = self.pages.item(i)
        sym, col = (
            ("tick", "good")
            if i in self.checked
            else ("warn", "warn")
            if info
            else ("file", "muted")
        )
        item.setIcon(icon(sym, self.p[col], 16))
        item.setText(f"  Seite {i + 1}")
        item.setToolTip(
            f"{len(hits)} Treffer  ·  "
            + ("Geprüft" if i in self.checked else "Offen")
            + "  "
            + info
        )

    def update_status(self):
        i = self.page
        self.style_page(i)
        self.progress_label.setText(f"{len(self.checked)} von {len(self.items)} geprüft")
        self.progress.setRange(0, len(self.items))
        self.progress.setValue(len(self.checked))
        self.update_batch()
        self.page_status.setText("Geprüft" if i in self.checked else "Offen")
        self.page_status.setStyleSheet("color:" + self.p["good" if i in self.checked else "muted"])
        self.check_button.setText(
            ("Zum Export" if self.dest else "Zur Vorschau")
            if len(self.checked) == len(self.items)
            else "Nächste offene Seite"
            if i in self.checked
            else "Bestätigen und ansehen"
            if len(self.checked) == len(self.items) - 1
            else "Seite bestätigen"
        )
        self.undo_button.setEnabled(bool(self.history) and self.sheet.mode != "eye")
        self.riskbtn.setEnabled(
            any(j not in self.checked and needs_review(h, r) for j, (h, r) in enumerate(self.items))
        )
        self.hit_count.setText(f"Treffer auf Seite {i + 1}")
        hits, risks = self.items[i]
        active = sum(on for _, _, on in hits)
        pending = self.pending_hits(i)
        if pending:
            row = pending[0]
            name = self.conflicts[i, row].full
            text = f"{len(pending)} Stellen bearbeiten" if len(pending) > 1 else "Jetzt entscheiden"
            if len(pending) == 1 and name:
                label = f"{name} bearbeiten"
                if (
                    self.decision_button.fontMetrics().horizontalAdvance(label)
                    < self.inspector.width() - 94
                ):
                    text = label.replace("&", "&&")
            self.decision_button.setText(text)
            self.check_button.setText("Schwärzung festlegen")
        self.decision_button.setVisible(bool(pending))
        self.decision_button.setEnabled(self.sheet.page is not None)
        self.hit_summary.setText(
            f"{len(hits)} Treffer    ·    {len(pending)} offen"
            if pending
            else f"{active} aktiv    ·    {len(hits) - active} ausgelassen"
        )
        notice = warning_text([], risks, self.config[2])
        self.notice.setVisible(bool(notice))
        self.notice.setText(notice)
        color_icons(self, self.p)

    def jump_input(self):
        self.jump(int(self.num.text() or "0") - 1)
        self.num.setText(str(self.page + 1))

    def jump(self, i, scroll=False):
        if not 0 <= i < len(self.items) or self.busy:
            return
        self.page = i
        self.before.setEnabled(i > 0)
        self.after.setEnabled(i + 1 < len(self.items))
        self.num.setText(str(i + 1))
        self.pages_total.setText(f"von {len(self.items)}")
        self.pages.setCurrentRow(i)
        self.pages.scrollToItem(self.pages.item(i))
        self.check_button.setEnabled(False)
        try:
            # Beim Leeren einer fokussierten Liste wählt Qt kurz eine Nachbarzeile.
            # Dieser Zwischenstand darf den PDF-Bildlauf nicht versetzen.
            with QSignalBlocker(self.hits):
                self.show_page(i, scroll)
        except Exception as exc:
            self.page_error(str(exc))
            return
        self.check_button.setEnabled(True)

    def page_error(self, reason):
        self.sheet.reset()
        self.check_button.setEnabled(False)
        self.hits.clear()
        self.hits.hide()
        self.empty_hits.setText(
            "Seite konnte nicht angezeigt werden. Zum erneuten Laden die Seitenzahl eingeben."
        )
        self.empty_hits.show()
        self.drop_proof()
        self.checked.discard(self.page)
        self.dirty = True
        self.dest = None
        self.update_status()
        self.error(f"Fehler auf Seite {self.page + 1}. {reason}")

    def show_page(self, i, scroll=False):
        page = self.doc[i]
        hits, _ = self.items[i]
        if not scroll:
            self.sheet.load(self.doc, i, self.items)
        self.hits.clear()
        textpage = page.get_textpage()
        # Eigene Flächen folgen immer auf die automatischen Treffer.
        self.first_manual = next((n for n, h in enumerate(hits) if h[0] == "Manuell"), len(hits))
        for n, hit in enumerate(hits):
            kind, areas, on = hit
            name = (
                " ".join(page.get_textbox(b, textpage=textpage).strip() for b in areas)
                if not kind.startswith("OCR") and kind != "Manuell"
                else ""
            )
            self.append_hit(n, " ".join(name.split()) or "Bildtext")
        self.empty_hits.setText("Keine Treffer. Prüfe auch unmarkierten Text und Bilder.")
        self.empty_hits.setVisible(not hits)
        self.hits.setVisible(bool(hits))
        if scroll:
            self.update_status()
        else:
            self.mode("pointer")
        self.update_filename()

    def append_hit(self, n, name=""):
        item = QListWidgetItem()
        self.hits.addItem(item)
        self.set_item(n, name)

    def set_item(self, n, name=""):
        kind, _, on = self.items[self.page][0][n]
        if kind == "Manuell":
            name = f"Eigene Markierung {n - self.first_manual + 1}"
        conflict = self.conflicts.get((self.page, n))
        if conflict and conflict.full:
            name = conflict.full
        item = self.hits.item(n)
        item.setData(Qt.UserRole, (name, kind, on))
        label = name + " · " + kind + " · " + ("Schwärzen" if on else "Ausgelassen")
        if conflict:
            action = "Jetzt entscheiden" if kind.endswith("Konflikt") else f"{kind} · Ändern"
            label = f"{name} · {action}"
        if kind == "Manuell":
            label += "\nRechtsklick für Aktionen · Entf zum Löschen"
        item.setData(Qt.AccessibleTextRole, label)
        item.setToolTip(label)

    def mode(self, key):
        self.modes[key].setChecked(True)
        self.sheet.set_mode(key)
        self.hits.setEnabled(key != "eye")
        self.update_quick()
        self.instruction.setText(
            {
                "pointer": "Text mit der Maus auswählen. Mit Strg+C kopieren oder oben mit + überall schwärzen.",
                "draw": "Rahmen aufziehen. Rechtsklick zum Löschen. Esc für die Auswahl.",
                "eye": "Vorschau der aktiven Flächen. Zum Ändern zurück zur Auswahl.",
            }[key]
        )
        if self.items:
            self.update_status()

    def highlight_hit(self, i, scroll=False):
        with QSignalBlocker(self.hits):
            self.hits.setCurrentRow(i)
        self.sheet.highlight(i, scroll)

    def select_on_page(self, i):
        self.highlight_hit(i)
        if i >= 0:
            self.hits.setFocus()
            if (self.page, i) in self.conflicts:
                self.edit_conflict(i)

    def select_from_list(self, i):
        if i >= 0:
            self.sheet.highlight(i)

    def changed(self, pages=None):
        self.quick_result.hide()
        if self.initial_parts or self.quick_parts:
            self.update_search_notice()
        self.dirty = True
        self.dest = None
        self.drop_proof()
        for page in pages if pages is not None else (self.page,):
            self.checked.discard(page)
            self.sheet.invalidate(page)
            if page != self.page:
                self.style_page(page)
        self.sheet.overlay()
        self.update_status()

    def pending_hits(self, p):
        return [i for i, (kind, _, _) in enumerate(self.items[p][0]) if kind.endswith("Konflikt")]

    def decide_next(self):
        pending = self.pending_hits(self.page)
        if pending:
            if self.sheet.mode != "pointer":
                self.mode("pointer")
            self.edit_conflict(pending[0])

    def edit_conflict(self, i):
        if self.busy or self.decision is not None or self.sheet.page is None:
            return
        location = self.page, i
        conflict = self.conflicts[location]
        self.hits.setCurrentRow(i)
        self.sheet.highlight(i)
        others = []
        if conflict.expanded:
            others = [
                (p, n)
                for (p, n), other in self.conflicts.items()
                if (p, n) != location
                and other.expanded
                and (other.kind, other.full, other.part)
                == (conflict.kind, conflict.full, conflict.part)
                and self.items[p][0][n][0].endswith("Konflikt")
            ]
        dialog = DecisionDialog(self, location, len(others))
        self.decision = dialog

        def finish(result):
            self.decision = None
            dialog.deleteLater()
            if result == QDialog.Accepted:
                targets = [location, *others] if dialog.repeat.isChecked() else [location]
                self.apply_decision(targets, dialog.choice)

        dialog.finished.connect(finish)
        dialog.open()

    def apply_decision(self, targets, choice):
        previous = {}
        for p, n in targets:
            hit = self.items[p][0][n]
            if stand.CHOICES.get(hit[0]) == choice:
                continue
            previous[p, n] = hit.copy()
            hit[:] = self.conflicts[p, n].resolve(choice)
            if p == self.page:
                self.set_item(n, self.hits.item(n).data(Qt.UserRole)[0])
        if previous:
            self.history.append((*targets[0], previous))
            self.changed({p for p, _ in previous})

    def toggle(self, i):
        if self.busy or self.sheet.page is None or self.sheet.mode == "eye" or i < 0:
            return
        if (self.page, i) in self.conflicts:
            return self.edit_conflict(i)
        hit = self.items[self.page][0][i]
        self.history.append((self.page, i, hit[2]))
        hit[2] = not hit[2]
        self.set_item(i, self.hits.item(i).data(Qt.UserRole)[0])
        self.changed()

    def add_area(self, rect):
        if self.busy or rect.is_empty:
            return
        hits = self.items[self.page][0]
        self.history.append((self.page, len(hits), None))
        hits.append(["Manuell", [rect], True])
        self.append_hit(len(hits) - 1)
        self.empty_hits.hide()
        self.hits.show()
        self.select_on_page(len(hits) - 1)
        self.changed()

    def delete_area(self, i):
        if (
            self.busy
            or self.decision is not None
            or self.stack.currentIndex() != 1
            or self.sheet.page is None
            or self.sheet.mode == "eye"
        ):
            return
        hits = self.items[self.page][0]
        if not 0 <= i < len(hits) or hits[i][0] != "Manuell":
            return
        self.history.append((self.page, i, DeletedArea(hits.pop(i))))
        with QSignalBlocker(self.hits):
            self.hits.setCurrentRow(-1)
            self.hits.takeItem(i)
            for n in range(i, len(hits)):
                self.set_item(n)
        self.sheet.active = -1
        self.empty_hits.setVisible(not hits)
        self.hits.setVisible(bool(hits))
        self.changed()

    def undo(self):
        if not self.history or self.sheet.mode == "eye" or self.busy:
            return
        page, i, previous = self.history.pop()
        hits = self.items[page][0]
        pages = {page}
        if isinstance(previous, QuickEdit):
            pages = previous.before.keys()
            for p, original in previous.before.items():
                self.items[p][0][:] = original
        elif isinstance(previous, DeletedArea):
            hits.insert(i, previous.hit)
        elif isinstance(previous, dict):
            pages = {p for p, _ in previous}
            for (p, n), hit in previous.items():
                self.items[p][0][n][:] = hit
        elif previous is None:
            hits.pop(i)
        else:
            hits[i][2] = previous
        same_page = page == self.page and self.sheet.page is not None
        self.sheet.cancel_drag()
        self.sheet.active = -1
        self.jump(page, scroll=same_page)
        self.changed(pages)
        if isinstance(previous, QuickEdit):
            self.show_quick_result("Schnellsuche zurückgenommen")
        elif previous is not None:
            self.hits.setCurrentRow(i)

    def next_open(self, risky=False):
        for step in range(1, len(self.items) + 1):
            j = (self.page + step) % len(self.items)
            hits, risks = self.items[j]
            if j not in self.checked and (not risky or needs_review(hits, risks)):
                return j
        return None

    def next_risk(self):
        n = self.next_open(True)
        if n is not None:
            self.jump(n)

    def batch_pages(self):
        return [p for p in self.sheet.covered - self.checked if not self.pending_hits(p)]

    def update_batch(self):
        count = len(self.batch_pages())
        self.batch_button.setEnabled(count > 1 and self.sheet.page is not None)
        self.batch_button.setText(
            f"{count} Seiten bestätigen" if count > 1 else "Mehrere Seiten bestätigen"
        )

    def confirm_batch(self):
        if self.busy or self.stack.currentIndex() != 1 or self.sheet.page is None:
            return
        pending = sorted(self.batch_pages())
        if not pending:
            return
        runs = []
        for i in pending:
            if runs and i == runs[-1][-1] + 1:
                runs[-1].append(i)
            else:
                runs.append([i])
        ranges = ", ".join(
            str(a[0] + 1) if len(a) == 1 else f"{a[0] + 1}–{a[-1] + 1}" for a in runs
        )
        if not self.ask(
            "Sichtprüfung bestätigen",
            f"Du bestätigst die Seiten {ranges}.\n\nHast du diese Seiten vollständig gelesen und alle Schwärzungen kontrolliert? Übersprungene Seiten und Seiten mit offenen Entscheidungen bleiben offen.",
        ):
            return
        self.checked.update(pending)
        self.dirty = True
        for i in pending:
            self.style_page(i)
        self.update_status()
        n = self.next_open()
        if n is None:
            self.go(2)
        else:
            self.jump(n)

    def confirm(self):
        if self.busy or not self.items or self.sheet.page is None or self.stack.currentIndex() != 1:
            return
        self.sheet.cancel_drag()
        if self.pending_hits(self.page):
            return self.decide_next()
        if self.page not in self.checked:
            self.checked.add(self.page)
            self.dirty = True
        self.update_status()
        n = self.next_open()
        if n is None:
            self.go(2)
        else:
            self.jump(n)

    def save_pdf(self):
        if self.busy or not self.items or self.current_inputs() != self.config:
            return
        if self.stack.currentIndex() == 4:
            return self.choose_dest()
        # Auch per Tastenkürzel müssen offene Seiten und die Vorschau geprüft werden.
        self.go(2)
        if self.dest:
            self.choose_dest()
        elif len(self.checked) < len(self.items):
            self.resume.setFocus()

    def update_export(self):
        total = len(self.items)
        all_hits = [hit for hits, _ in self.items for hit in hits]
        count = sum(on for k, b, on in all_hits)
        for w, val in zip(
            self.stats, [f"{len(self.checked)} / {total}", str(count), str(len(all_hits) - count)]
        ):
            w.setText(val)
        ready = len(self.checked) == total
        self.out_path.setVisible(self.dest is not None)
        self.save_again.setVisible(self.dest is not None)
        self.export_button.setEnabled(ready)
        if self.dest:
            available = self.saved_pdf_available()
            self.export_button.setEnabled(available)
            self.out_title.setText("PDF gespeichert" if available else "PDF nicht mehr verfügbar")
            self.out_path.setObjectName("good" if available else "muted")
            self.out_path.style().polish(self.out_path)
            self.out_path.setText(str(self.dest))
            if not available:
                message = "Die Datei fehlt oder wurde verändert. Mit „Speichern unter …“ kannst du die geprüfte PDF erneut speichern."
            else:
                message = "Die gespeicherte PDF entspricht der Vorschau. Vergleiche sie vor der Weitergabe mit dem Original."
            self.out_text.setText(message)
            self.export_button.setText("PDF öffnen")
        else:
            remaining = total - len(self.checked)
            pending = (
                "Noch 1 Seite zu prüfen" if remaining == 1 else f"Noch {remaining} Seiten zu prüfen"
            )
            self.out_title.setText("Vorschau vorbereiten" if ready else pending)
            self.out_text.setText(
                (
                    ("Es ist keine Schwärzung aktiv. " if not count else "")
                    + "Nach der Vorschau wählst du Dateinamen und Speicherort für die geschwärzte PDF. Das Original bleibt erhalten. Die neue PDF verliert Textsuche, Formulare und digitale Signaturen."
                )
                if ready
                else "Bestätige jede Seite nach der Sichtprüfung. Danach öffnet sich die Exportvorschau."
            )
            self.export_button.setText("Vorschau erstellen")
        self.resume.setText("Zur Prüfung" if ready else "Prüfung fortsetzen")
        self.update_filename()
        QTimer.singleShot(0, self.update_filename)

    def resume_review(self):
        if self.page in self.checked:
            n = self.next_open()
            if n is not None:
                self.page = n
        self.go(1)

    def drop_proof(self):
        self.saved_version = None
        if self.preview.proof is not None or self.preview.document is not None:
            self.preview.clear()

    def proof_error(self, reason):
        self.drop_proof()
        self.go(2, build=False)
        self.error(f"Die Exportvorschau konnte nicht angezeigt werden. {reason}")

    def open_export(self):
        if self.dest:
            if not self.saved_pdf_available():
                self.update_export()
            elif not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.dest))):
                self.error(
                    "Die PDF konnte nicht geöffnet werden. Öffne sie über den angezeigten Speicherort."
                )
            return
        if (
            self.busy
            or not self.items
            or len(self.checked) != len(self.items)
            or self.current_inputs() != self.config
        ):
            return
        if self.preview.proof is not None:
            self.go(2)
            return
        self.start_job(
            preview_steps(self.doc, self.items, self.checked), "Exportvorschau erstellen", 2
        )

    def choose_dest(self):
        preview = self.stack.currentIndex() == 4 and self.preview.save.isEnabled()
        saved = self.stack.currentIndex() == 2 and self.dest is not None
        if (
            self.busy
            or not (preview or saved)
            or self.preview.proof is None
            or len(self.checked) != len(self.items)
            or self.current_inputs() != self.config
        ):
            return
        if preview:
            self.proof_index = self.preview.index
            self.page = self.preview.index
        suggested = self.dest or self.path.with_name(f"{self.path.stem}_geschwärzt.pdf")
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Geschwärzte PDF speichern unter",
            str(suggested),
            "PDF (*.pdf)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not filename:
            return
        dest = Path(filename)
        if dest.suffix.lower() != ".pdf":
            dest = dest.with_name(dest.name + ".pdf")
        try:
            previous = pdf_target(dest, self.path)
        except (OSError, ValueError) as exc:
            return self.error(exc)
        if previous is not None and not self.ask(
            "PDF ersetzen?",
            f"Die Datei „{dest.name}“ existiert bereits. Möchtest du sie durch die geschwärzte PDF ersetzen?",
            "Ersetzen",
        ):
            return
        self.pending_dest = dest
        self.start_job(
            save_preview_steps(
                self.preview.proof,
                self.doc,
                self.items,
                self.checked,
                dest,
                source=self.path,
                replace=previous,
            ),
            "PDF speichern",
            4,
        )
