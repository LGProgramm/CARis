"""Recreate the four-page local example using Windows fonts and PyMuPDF."""
from pathlib import Path
import os

import pymupdf as pdf

BASE = Path(__file__).parent
FONT_DIR = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
FONTS = {
    "body": "segoeui.ttf",
    "medium": "seguisb.ttf",
    "strong": "segoeuib.ttf",
    "serif": "georgia.ttf",
    "rule": "seguisym.ttf",
}
FACE = {k: pdf.Font(fontfile=str(FONT_DIR / filename)) for k, filename in FONTS.items()}
DARK = (0.09, 0.16, 0.20)
TEAL = (0.02, 0.38, 0.39)
MUTED = (0.31, 0.38, 0.42)
PALE = (0.71, 0.79, 0.80)
LEFT, RIGHT = 54, 541


class Sheet:
    def __init__(self, doc, n, section):
        self.p = doc.new_page(width=595, height=842)
        self.text(LEFT, 61, "KAIWERK", 22, "strong", TEAL)
        self.text(LEFT + 119, 60, "Architektur und Planung", 11.5, "medium", MUTED)
        self.text(RIGHT, 59, "M U S T E R A K T E", 10, "strong", TEAL, right=True)
        self.rule(80)
        self.rule(774)
        self.text(LEFT, 799, "Speicherhof   /   " + section, 10.2, "medium", MUTED)
        self.text(RIGHT, 799, f"Fiktiver Vorgang     •     {n} von 4", 10.2, "body", MUTED, right=True)

    def text(self, x, y, s, sz=12.7, font="body", color=DARK, right=False):
        width = FACE[font].text_length(s, fontsize=sz)
        if right:
            x -= width
        assert LEFT - 1 <= x and x + width <= RIGHT + 1, (x, y, s, width)
        self.p.insert_text(
            (x, y), s, fontsize=sz, fontname="KW" + font,
            fontfile=str(FONT_DIR / FONTS[font]), color=color,
        )

    def rule(self, y):
        # Box-drawing glyphs keep this a text-only training document.
        s = "─" * 70
        self.text(LEFT, y, s, (RIGHT - LEFT) / FACE["rule"].text_length(s, fontsize=1), "rule", PALE)

    def label(self, x, y, text):
        self.text(x, y, text.upper(), 9.6, "strong", TEAL)

    def para(self, y, text):
        line = ""
        for word in text.split():
            test = (line + " " + word).lstrip()
            if FACE["body"].text_length(test, fontsize=12.7) > RIGHT - LEFT - 1:
                self.text(LEFT, y, line)
                y += 21
                line = word
            else:
                line = test
        self.text(LEFT, y, line)
        return y + 36

    def title(self, line, subtitle):
        self.label(LEFT, 120, subtitle)
        self.text(LEFT, 164, line, 25.5, "serif")

    def block(self, y, name, text):
        self.text(LEFT, y, name, 13.2, "medium", TEAL)
        return self.para(y + 26, text) + 10


def make(target):
    a, b, c = ("Alpha Testfall", "Beta Muster", "Gamma Beispiel")
    with pdf.open() as doc:
        s = Sheet(doc, 1, "Anschreiben")
        s.label(LEFT, 118, "An die Bauleitung")
        s.text(LEFT, 143, a, 13.5, "medium")
        s.text(LEFT, 165, "Projektbüro · Testobjekt 17")
        s.label(355, 118, "Projektkoordination")
        s.text(355, 143, b, 13.5, "medium")
        s.text(355, 165, "Vorgang SH-26-018")
        s.text(LEFT, 216, "Übergabe der Projektunterlagen", 25, "serif")
        s.text(LEFT, 242, "Speicherhof, Haus B     /     18. November 2026", 11.3, "medium", MUTED)
        s.text(LEFT, 281, f"Sehr geehrter Herr {a.split()[-1]},")
        y = s.para(317, f"wie vereinbart, erhalten Sie heute die Unterlagen für den Ausbau des Erdgeschosses. {c} hat den Grundriss aktualisiert. Der neue Plan zeigt die Lage der Türen und Trennwände.")
        y = s.para(y, "Die Lage der neuen Trennwände ist vor Ort markiert. Für die Tür zum Innenhof fehlt noch das endgültige Aufmaß. Delta Testfall vom Montageteam wird die lichte Breite am Freitag prüfen.")
        y = s.para(y, "Bitte bestätigen Sie den Empfang bis zum 25. November und teilen Sie uns mit, ob die Unterlagen vollständig sind. Für Rückfragen erreichen Sie uns über das Projektbüro.")
        s.text(LEFT, y + 12, "Mit freundlichen Grüßen")
        s.text(LEFT, y + 46, b, 13.1, "medium")
        s.text(LEFT, y + 66, "Projektkoordination", 11.3, color=MUTED)
        assert y + 66 < 680
        s.label(LEFT, 712, "Anlagen")
        s.text(LEFT, 736, "Gesprächsnotiz, Übergabeliste und Empfangsbestätigung", 11.8)

        s = Sheet(doc, 2, "Gesprächsnotiz")
        s.title("Begehung im Erdgeschoss", "Anlage 01     /     Gesprächsnotiz")
        s.text(LEFT, 195, "Haus B     /     16. November 2026, 10.00 bis 10.45 Uhr", 11.3, "medium", MUTED)
        s.label(LEFT, 244, "Teilgenommen haben")
        for i, (name, role) in enumerate([(a, "Bauleitung"), (b, "Projektkoordination"), (c, "Planung")]):
            s.text(LEFT, 272 + i * 24, name)
            s.text(287, 272 + i * 24, role, color=MUTED)
        s.rule(350)
        y = s.block(392, "01    Trennwände", f"Die Markierungen für die Wände in Raum 04 stimmen mit dem Plan überein. {a} schlägt vor, die Lage der Steckdosen vor dem Einbau noch einmal mit der Elektroplanung abzugleichen.")
        y = s.block(y, "02    Zugang zum Innenhof", "Die Türöffnung ist auf der Hofseite schmaler als im Bestandsplan dargestellt. Das Montageteam prüft das Maß bis zum 20. November. Erst danach kann die Tür bestellt werden.")
        y = s.block(y, "03    Planstand", "G. Beispiel ergänzt die Raumnummern im Grundriss und übermittelt die neue Fassung am 17. November an das Projektbüro.")
        assert y < 753
        s.text(LEFT, 737, "Notiert von B. Muster", 11.3, "medium", MUTED)

        s = Sheet(doc, 3, "Übergabeliste")
        s.title("Unterlagen zur Übergabe", "Anlage 02     /     Übergabeliste")
        s.para(206, "Diese Liste dokumentiert den Stand der Unterlagen für Haus B am 18. November 2026. Die Pläne sind im Projektordner abgelegt.")
        for x, name in [(LEFT, "Dokument"), (306, "Bearbeitung"), (465, "Stand")]:
            s.label(x, 295, name)
        s.rule(312)
        for i, (title, who, version) in enumerate([
            ("Grundriss Erdgeschoss", c, "17.11.2026"),
            ("Raumverzeichnis Haus B", "Beispiel, Gamma", "17.11.2026"),
            ("Fotoprotokoll Begehung", "B. Muster", "16.11.2026"),
            ("Terminübersicht", a, "13.11.2026"),
        ]):
            y = 344 + i * 51
            s.text(LEFT, y, title, 12.2, "medium")
            s.text(306, y, who, 12.2)
            s.text(465, y, version, 11.7, color=MUTED)
            s.rule(y + 19)
        y = s.block(567, "Noch ausstehend", "Das Aufmaß der Tür zum Innenhof folgt separat. Die Angaben aus dem Bestandsplan dienen bis dahin nur zur Orientierung.")
        s.block(y, "Ablage", f"Die Projektkoordination archiviert die vorherigen Fassungen. {b} ergänzt die Liste, sobald das neue Aufmaß vorliegt.")

        s = Sheet(doc, 4, "Empfangsbestätigung")
        s.title("Empfangsbestätigung", "Anlage 03     /     Rückmeldung an das Projektbüro")
        s.text(LEFT, 195, "Vorgang SH-26-018     /     Speicherhof, Haus B", 11.3, "medium", MUTED)
        y = s.para(254, "Hiermit bestätige ich den Empfang der in Anlage 02 aufgeführten Unterlagen. Die Dateien für das Erdgeschoss lassen sich öffnen. Alle vier Dokumente liegen in der angegebenen Fassung vor.")
        y = s.block(y + 15, "Ergänzende Hinweise", "In der Terminübersicht fehlt noch der Einbautermin für die Hoftür. Bitte reichen Sie das Aufmaß zusammen mit dem aktualisierten Grundriss nach.")
        y = s.block(y, "Weiteres Vorgehen", f"Nach Eingang der Ergänzungen stimmt sich die Bauleitung mit {c} ab. Die endgültige Fassung geht anschließend an {b}.")
        assert y < 625
        s.rule(634)
        s.label(LEFT, 668, "Bestätigt durch")
        s.text(LEFT, 697, a, 13.4, "medium")
        s.text(LEFT, 720, "Bauleitung", 11.8, color=MUTED)
        s.label(355, 668, "Eingang am")
        s.text(355, 697, "19. November 2026")
        doc.set_metadata({"title": "Musterakte Speicherhof · Übergabe der Projektunterlagen"})
        doc.subset_fonts()
        doc.save(target, garbage=4, deflate=True)


if __name__ == "__main__":
    make(BASE / "Musterakte.pdf")
