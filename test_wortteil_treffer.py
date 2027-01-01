"""Reine Testdokumente im Speicher, mit simulierter OCR-Ausgabe."""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from schwaerzen import analyse, compile_names, pdf


class WortteilTest(unittest.TestCase):
    def setUp(self):
        self.doc = pdf.open()
        self.addCleanup(self.doc.close)
        self.page = self.doc.new_page()

    def test_wortanfang_mitte_ende_und_exakte_treffer(self):
        self.page.insert_text((32, 45), "Wohn Wohngeld Wohnung Bewohner BeWohn WOhnWohn Wohn.")
        self.page.insert_text((32, 80), "Delta Testfall")
        args = dict(names=["Alpha Testfall"], terms=["WohN", "Fehlt", "Bewohn"])
        baseline = compile_names(**args)
        before = {}
        expected = analyse(self.page, baseline, before)
        pattern = compile_names(**args)
        parts, after = {"Alt": []}, {}
        self.assertEqual(analyse(self.page, pattern, after, parts), expected)
        self.assertEqual(after, before)
        self.assertEqual(pattern.unmatched, baseline.unmatched)
        self.assertEqual(set(parts), {"WohN", "Bewohn"})
        self.assertEqual(
            [name for name, _, _ in parts["WohN"]],
            ["Wohngeld", "Wohnung", "Bewohner", "BeWohn", "WOhnWohn"],
        )
        self.assertEqual([name for name, _, _ in parts["Bewohn"]], ["Bewohner"])
        positions = {word[4]: pdf.Rect(word[:4]) for word in self.page.get_text("words")}
        for name, kind, areas in parts["WohN"]:
            self.assertEqual(kind, "Suchbegriff")
            self.assertEqual(areas, [positions[name]])

    def test_dateinamen_und_mailadressen(self):
        self.page.insert_text((32, 45), "Anlage_Wohngeld_Datei.pdf, (wohnberatung@example.invalid).")
        self.page.insert_text((32, 80), "Wohngeldstelle,Ort; service.wohnen+info@amt.example.invalid!")
        self.page.insert_text((32, 115), "Woh_nung Woh.nung Woh,nung: Wohn_Stadt.")
        self.page.set_rotation(90)
        parts = {}
        hits, _ = analyse(self.page, compile_names([], terms=["Wohn"]), word_parts=parts)
        self.assertEqual(len(hits), 1)
        expected = [
            "Wohngeld",
            "wohnberatung@example.invalid",
            "Wohngeldstelle",
            "service.wohnen+info@amt.example.invalid",
        ]
        self.assertEqual([name for name, _, _ in parts["Wohn"]], expected)
        for name, _, areas in parts["Wohn"]:
            self.assertEqual(areas, [self.page.search_for(name)[0]])

    def test_umlaute_und_scharfes_s_im_original(self):
        self.page.insert_text((32, 45), "KÜHLRAUM Mühlstraße", fontname="hebo")
        pattern = compile_names([], terms=["Kuehl", "Kühl", "strasse"])
        parts = {}
        self.assertFalse(analyse(self.page, pattern, word_parts=parts)[0])
        self.assertEqual(set(pattern.unmatched), {"Kuehl", "strasse"})
        self.assertEqual(
            parts,
            {
                "Kuehl": [("KÜHLRAUM", "Suchbegriff", self.page.search_for("KÜHLRAUM"))],
                "strasse": [("Mühlstraße", "Suchbegriff", self.page.search_for("Mühlstraße"))],
            },
        )

    def test_zeilenumbruch_mit_trennstrich(self):
        self.page.insert_text((32, 45), "Antrag auf Wohn-")
        self.page.insert_text((32, 80), "geld und Beratung")
        parts = {}
        pattern = compile_names([], terms=["Wohn"])
        self.assertFalse(analyse(self.page, pattern, word_parts=parts)[0])
        boxes = self.page.search_for("Wohn-") + self.page.search_for("geld")
        self.assertEqual(len(boxes), 2)
        self.assertEqual(parts, {"Wohn": [("Wohngeld", "Suchbegriff", boxes)]})
        # Dasselbe Dict auf der nächsten Seite wiederverwenden.
        analyse(self.doc.new_page(), pattern, word_parts=parts)
        self.assertEqual(parts, {})

    def test_nummern_und_mehrteilige_begriffe_bleiben_exakt(self):
        self.page.insert_text((32, 45), "Hauptweg 17_2 AZ-17_2   170 117   Frau Probemann")
        pattern = compile_names([], terms=["17", "Hauptweg 17", "AZ-17", "Frau Probe"])
        parts = {}
        self.assertFalse(analyse(self.page, pattern, word_parts=parts)[0])
        self.assertEqual(parts, {})

    def test_bindestriche_sind_vorschlaege_keine_exakttreffer(self):
        self.page.insert_text(
            (32, 45), "Wohn- und Bauamt. Wohn-Geld. Bau-Wohn. Anlage_Wohn-Geld_Brief.pdf"
        )
        self.page.insert_text((32, 80), "Wohn")
        pattern = compile_names([], terms=["Wohn"])
        parts = {}
        hits, _ = analyse(self.page, pattern, word_parts=parts)
        self.assertEqual(hits, [("Suchbegriff", [self.page.search_for("Wohn")[-1]])])
        self.assertEqual(
            [name for name, _, _ in parts["Wohn"]], ["Wohn-", "Wohn-Geld", "Bau-Wohn", "Wohn-Geld"]
        )
        self.assertEqual(
            [areas[0] for _, _, areas in parts["Wohn"]][1::2], self.page.search_for("Wohn-Geld")
        )

    def ocr_parts(self, rows):
        parts = {}
        ocr = SimpleNamespace(scan=lambda *_: rows)
        with patch.dict(sys.modules, {"bildtext": ocr}):
            expected = analyse(self.page, compile_names([], True, ["Wohn"]))
            actual = analyse(self.page, compile_names([], True, ["Wohn"]), word_parts=parts)
        self.assertEqual(actual, expected)
        return parts

    def test_ocr_ganze_box_mit_passender_beschriftung(self):
        rows = [
            [("Anlage_Wohngeld_Datei.pdf", (30, 30, 190, 45))],
            [("wohnberatung@example.invalid.", (32, 56, 186, 73))],
            [("Wohnen_Wohnung", (32, 85, 186, 103))],
            [("Wohn.", (32, 115, 96, 130))],
        ]
        self.assertEqual(
            self.ocr_parts(rows)["Wohn"],
            [(word, "OCR Suchbegriff", [pdf.Rect(box)]) for [(word, box)] in rows[:3]],
        )

    def test_ocr_erweitert_keine_native_maske(self):
        self.page.insert_text((32, 45), "Anlage_Wohngeld_Datei.pdf")
        self.page.insert_text((32, 85), "Wohn")
        self.page.draw_line((25, 55), (210, 55))
        large = self.page.search_for("Anlage_Wohngeld_Datei.pdf")[0]
        small = self.page.search_for("Wohngeld")[0]
        rows = [
            [("Anlage_Wohngeld_Datei.pdf", tuple(large))],
            [("Wohngeld", tuple(small + (-1, -1, 1, 1)))],
            [("Wohn-", tuple(self.page.search_for("Wohn")[-1] + (-1, -1, 6, 1)))],
        ]
        self.assertEqual(self.ocr_parts(rows), {"Wohn": [("Wohngeld", "Suchbegriff", [small])]})

    def test_ocr_andere_worttrennung_entspricht_der_gewaehlten_box(self):
        rows = [
            [("Anlage_Wohngeld_Datei.pdf", (30, 32, 180, 52))],
            [("Wohngeld", (80, 31, 120, 53))],
        ]
        for passes in (rows, rows[::-1]):
            self.assertEqual(
                self.ocr_parts(passes)["Wohn"],
                [("Wohngeld", "OCR Suchbegriff", [pdf.Rect(80, 31, 120, 53)])],
            )

    def test_ocr_zeilentrennung_nur_bei_benachbarten_zeilen(self):
        rows = [
            [("Antrag", (20, 32, 80, 50)), ("Wohn-", (85, 32, 148, 50))],
            [("geld", (20, 55, 59, 73))],
            [("Wohn-", (20, 85, 83, 103))],
            [("und", (20, 110, 63, 128))],
            [("Wohn-", (20, 155, 83, 173))],
            [("anderer", (20, 10, 78, 28))],
        ]
        self.assertEqual(
            self.ocr_parts(rows)["Wohn"],
            [
                (
                    "Wohngeld",
                    "OCR Suchbegriff",
                    [pdf.Rect(85, 32, 148, 50), pdf.Rect(20, 55, 59, 73)],
                ),
                ("Wohn-", "OCR Suchbegriff", [pdf.Rect(20, 85, 83, 103)]),
                ("Wohn-", "OCR Suchbegriff", [pdf.Rect(20, 155, 83, 173)]),
            ],
        )

    def test_ocr_mehrere_durchlaeufe(self):
        rows = [
            [("Wohngeld", (20, 32, 95, 55)), ("Wohn", (116, 32, 165, 55))],
            [("WOHNGELD", (21, 31, 96, 54)), ("Wohn", (115, 33, 164, 55))],
            [("Wohngeld", (20, 72, 95, 95))],
        ]
        ocr = SimpleNamespace(scan=lambda *_: rows)
        parts = {}
        with patch.dict(sys.modules, {"bildtext": ocr}):
            pattern = compile_names([], True, ["Wohn"])
            hits, _ = analyse(self.page, pattern, word_parts=parts)
        self.assertEqual(hits, [("OCR Suchbegriff", [pdf.Rect(115, 32, 165, 55)])])
        self.assertEqual(
            parts["Wohn"],
            [
                ("Wohngeld", "OCR Suchbegriff", [pdf.Rect(20, 31, 96, 55)]),
                ("Wohngeld", "OCR Suchbegriff", [pdf.Rect(20, 72, 95, 95)]),
            ],
        )


if __name__ == "__main__":
    unittest.main()
