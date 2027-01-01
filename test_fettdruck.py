"""Suchgrenzen und exportierte Bildpunkte in rein synthetischen PDF-Schriftläufen."""

import unittest

import numpy as np

from schwaerzen import analyse, compile_names, pdf, render


def write_line(page, y, parts):
    x = 25
    for text, font in parts:
        page.insert_text((x, y), text, fontname=font, fontsize=15)
        x += pdf.get_text_length(text, fontname=font, fontsize=15)


class FettdruckTest(unittest.TestCase):
    def check_target(self, parts, target, query, as_name):
        with pdf.open() as source, pdf.open() as output:
            page = source.new_page(width=340, height=115)
            write_line(page, 35, parts)
            write_line(page, 85, [("Anlage_Probemann_Brief.pdf", "hebo")])
            self.assertEqual(page.get_text().splitlines()[0], "".join(s for s, _ in parts))
            if as_name:
                pattern = compile_names([query])
            else:
                pattern = compile_names([], terms=[query])
            hits, _ = analyse(page, pattern)
            self.assertEqual([kind for kind, _ in hits], ["direkt" if as_name else "Suchbegriff"])
            self.assertFalse(pattern.unmatched)

            # Sollbereiche aus dem PDF-Text beziehen, unabhängig von den erkannten Masken.
            wanted = page.search_for(target)[0]
            untouched = page.search_for("Probemann")[0]
            self.assertLess(wanted.y1, untouched.y0)
            render(page, hits, output, dpi=144)
            original = page.get_pixmap(dpi=144)
            exported = pdf.Pixmap(output, output[0].get_images()[0][0])

            def pixels(pix, rect):
                image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
                area = (rect * pdf.Matrix(2, 2)).irect
                return image[area.y0 : area.y1, area.x0 : area.x1]

            self.assertLess(pixels(original, wanted).min(), 100)
            self.assertFalse(pixels(exported, wanted).any(), "Zieltext nicht vollständig schwarz")
            self.assertLess(pixels(original, untouched).min(), 100)
            np.testing.assert_array_equal(pixels(original, untouched), pixels(exported, untouched))

    def test_normal_und_fett_im_dateinamen(self):
        for font in ("helv", "hebo", "tiro", "tibo"):
            for query, target in (("Probe", "Probe"), ("Frau Probe", "Frau_Probe")):
                for as_name in (False, True):
                    with self.subTest(font=font, query=query, as_name=as_name):
                        parts = [(f"Anlage_{target}_Brief.pdf", font)]
                        self.check_target(parts, target, query, as_name)

    def test_schriftschnittwechsel_auch_im_nachnamen(self):
        for normal, bold in (("helv", "hebo"), ("tiro", "tibo")):
            for separator in (" ", "_"):
                for as_name in (False, True):
                    with self.subTest(normal=normal, separator=separator, as_name=as_name):
                        parts = [(f"Frau{separator}", normal), ("Pro", bold), ("be", normal)]
                        self.check_target(parts, f"Frau{separator}Probe", "Frau Probe", as_name)

    def test_laengere_woerter_und_kombinierte_nummern_bleiben_unberuehrt(self):
        with pdf.open() as doc:
            page = doc.new_page()
            write_line(page, 30, [("Probe", "hebo"), ("mann", "helv")])
            write_line(page, 65, [("Hauptweg 17", "tiro"), ("_2", "tibo")])
            write_line(page, 100, [("AZ-17_2", "hebo")])
            self.assertEqual(
                page.get_text().splitlines(), ["Probemann", "Hauptweg 17_2", "AZ-17_2"]
            )
            self.assertEqual(analyse(page, compile_names(["Probe"]))[0], [])
            queries = ["Probe", "Hauptweg 17", "AZ-17"]
            pattern = compile_names([], terms=queries)
            self.assertEqual(analyse(page, pattern)[0], [])
            self.assertEqual(list(pattern.unmatched), queries)
            # Einzelne Kennungen im Namensfeld dürfen ebenfalls nicht vor _2 enden.
            self.assertEqual(analyse(page, compile_names(["17", "AZ-17"]))[0], [])


if __name__ == "__main__":
    unittest.main()
