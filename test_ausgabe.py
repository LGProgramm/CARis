"""Prüfung der speicherinternen Vorschau und ihrer unveränderten Veröffentlichung."""

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pymupdf as pdf

import ausgabe


def run_steps(generator):
    events = []
    while True:
        try:
            events.append(next(generator))
        except StopIteration as finished:
            return events, finished.value


class VorschauTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.dest = self.root / "Übergabe für die Prüfung.pdf"
        with pdf.open() as source:
            for i, angle in enumerate((0, 90, 180)):
                page = source.new_page(width=180, height=126)
                page.insert_text((20, 35), "Testname")
                page.insert_text((20, 80), f"Kontrolltext {i}")
                page.set_rotation(angle)
            raw = source.tobytes()
        self.doc = pdf.open(stream=raw, filetype="pdf")
        self.addCleanup(self.doc.close)
        self.checked = {0, 1, 2}
        self.items = [
            (
                [
                    ["Manuell", [pdf.Rect(15, 20, 90, 40)], True],
                    ["Konflikt", [pdf.Rect(15, 65, 110, 85)], False],
                ],
                ["Beispiel"],
            )
            for _ in self.doc
        ]
        self.args = self.doc, self.items, self.checked

    def preview(self):
        events, proof = run_steps(ausgabe.preview_steps(*self.args))
        self.assertEqual(
            events,
            [(i, 6, "Schwärzen" if i <= 3 else "Bildprüfung") for i in range(1, 7)],
        )
        self.assertIsInstance(proof.pdf_bytes, bytes)
        return proof

    def save(self, proof, **kwargs):
        return ausgabe.save_preview_steps(proof, *self.args, self.dest, **kwargs)

    def test_vorschau_ohne_datei_export_bytegleich(self):
        with (
            patch("ausgabe.tempfile.mkdtemp", side_effect=AssertionError),
            patch.object(Path, "open", side_effect=AssertionError),
        ):
            proof = self.preview()
        with pdf.open(stream=proof.pdf_bytes, filetype="pdf") as out:
            self.assertEqual(len(out), 3)
            self.assertFalse(any(page.get_text() for page in out))
            for i, page in enumerate(out):
                self.assertEqual(page.rect, self.doc[i].rect)
                point = pdf.Point(22, 30) * self.doc[i].rotation_matrix
                self.assertEqual(page.get_pixmap().pixel(int(point.x), int(point.y)), (0, 0, 0))
        self.assertFalse(list(self.root.iterdir()))
        with patch("ausgabe.render", side_effect=AssertionError):
            steps = self.save(proof)
            self.assertEqual(next(steps), (1, 3, "Speichern"))
            self.assertFalse(self.dest.exists())
            self.assertFalse(any(f.is_dir() or f.suffix == ".csv" for f in self.root.iterdir()))
            self.assertEqual(list(steps), [(2, 3, "Speichern"), (3, 3, "Speichern")])
        self.assertEqual(self.dest.read_bytes(), proof.pdf_bytes)
        self.assertEqual(set(self.root.iterdir()), {self.dest})

    def test_abbruch(self):
        for stop in range(1, 7):
            preview = ausgabe.preview_steps(*self.args)
            for _ in range(stop):
                next(preview)
            preview.close()
            self.assertFalse(list(self.root.iterdir()))
        proof = self.preview()
        for stop in (1, 2):
            save = self.save(proof)
            for _ in range(stop):
                next(save)
            save.close()
            self.assertFalse(list(self.root.iterdir()))

    def test_keine_ueberschreibung_auch_bei_spaeter_kollision(self):
        proof = self.preview()
        steps = self.save(proof)
        next(steps)
        self.dest.write_bytes(b"Vorhanden")
        with self.assertRaises(FileExistsError):
            list(steps)
        with self.assertRaises(FileExistsError):
            list(self.save(proof))
        self.assertEqual(self.dest.read_bytes(), b"Vorhanden")
        self.assertEqual(list(self.root.iterdir()), [self.dest])

    def test_original_bleibt_auch_bei_anderem_dateinamen_erhalten(self):
        source = self.root / "Original.pdf"
        raw = self.doc.tobytes(no_new_id=True)
        source.write_bytes(raw)
        proof = self.preview()
        try:
            self.dest.hardlink_to(source)
        except PermissionError:
            # Manche Testumgebungen sperren Hardlinks. Nur die Identitätsabfrage simulieren.
            self.dest.write_bytes(raw)
            self.enterContext(patch.object(Path, "samefile", return_value=True))
        for path in (source, self.dest):
            with self.assertRaisesRegex(ValueError, "Originaldatei"):
                list(
                    ausgabe.save_preview_steps(
                        proof, *self.args, path, source=source, replace=path.stat()
                    )
                )
        self.assertEqual(source.read_bytes(), raw)
        self.assertEqual(self.dest.read_bytes(), raw)

    def test_ersetzen_nur_mit_bestaetigung_und_nach_erfolgreicher_pruefung(self):
        proof = self.preview()
        self.dest.write_bytes(b"Vorhanden")
        previous = ausgabe.pdf_target(self.dest, None)
        steps = self.save(proof, replace=previous)
        next(steps)
        steps.close()
        self.assertEqual(self.dest.read_bytes(), b"Vorhanden")
        steps = self.save(proof, replace=previous)
        next(steps)
        self.dest.write_bytes(b"Andere Fassung")
        with self.assertRaises(FileExistsError):
            list(steps)
        self.assertEqual(self.dest.read_bytes(), b"Andere Fassung")
        list(self.save(proof, replace=ausgabe.pdf_target(self.dest, None)))
        self.assertEqual(self.dest.read_bytes(), proof.pdf_bytes)
        self.assertEqual(list(self.root.iterdir()), [self.dest])

    def test_ungueltige_vorschau(self):
        proof = self.preview()
        for invalid in (
            None,
            replace(proof, pdf_bytes=proof.pdf_bytes + b"fremd"),
            replace(proof, _review=b"fremd"),
        ):
            with self.assertRaises(ValueError):
                list(self.save(invalid))
            self.assertFalse(list(self.root.iterdir()))

    def test_offene_seite_und_geaenderte_markierung(self):
        proof = self.preview()
        self.checked.remove(0)
        with self.assertRaises(ValueError):
            list(ausgabe.preview_steps(*self.args))
        with self.assertRaises(ValueError):
            list(self.save(proof))
        self.checked.add(0)
        hit = self.items[1][0][0]
        hit[2] = False
        with self.assertRaises(ValueError):
            list(self.save(proof))
        hit[2] = True
        hit[1][0].x0 += 1
        with self.assertRaises(ValueError):
            list(self.save(proof))
        self.assertFalse(list(self.root.iterdir()))

    def test_geaendertes_original(self):
        proof = self.preview()
        self.doc[2].insert_text((20, 100), "Neue Daten")
        with self.assertRaises(ValueError):
            list(self.save(proof))
        self.assertFalse(list(self.root.iterdir()))

    def test_aenderung_waehrend_vorschau_oder_speichern(self):
        steps = ausgabe.preview_steps(*self.args)
        next(steps)
        self.items[0][0][1][2] = True
        with self.assertRaises(ValueError):
            list(steps)
        proof = self.preview()
        steps = self.save(proof)
        next(steps)
        self.checked.remove(1)
        with self.assertRaises(ValueError):
            list(steps)
        self.assertFalse(list(self.root.iterdir()))

    def test_abgebrochene_schreiboperation(self):
        proof = self.preview()
        with patch.object(ausgabe, "verify_steps", side_effect=OSError("Lesefehler")):
            with self.assertRaises(OSError):
                list(self.save(proof))
        self.assertFalse(list(self.root.iterdir()))

    def test_manipulation_der_pdf_vor_veroeffentlichung(self):
        steps = self.save(self.preview())
        next(steps)
        pending = next(self.root.glob(".caris-*"))
        with pending.open("ab") as fh:
            fh.write(b"veraendert")
        with self.assertRaises(ValueError):
            list(steps)
        self.assertFalse(list(self.root.iterdir()))
