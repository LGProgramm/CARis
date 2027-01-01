"""Gemeinsamer Export für die lokalen Prüfoberflächen."""

import hashlib
import os
import stat
import tempfile
from contextlib import closing, suppress
from dataclasses import dataclass, field
from pathlib import Path

from schwaerzen import pdf, render, verify_steps


@dataclass(frozen=True, slots=True)
class Preview:
    """Geprüfte, unveränderliche Bytes für die Bildansicht und den späteren Export."""

    pdf_bytes: bytes = field(repr=False)
    _review: bytes = field(repr=False)
    _document: bytes
    _pages: tuple[bytes, ...] = field(repr=False)
    _checksum: bytes


def _require_checked(doc, items, checked):
    if doc is None or doc.is_closed:
        raise ValueError("Das Dokument ist nicht mehr geöffnet.")
    count = len(doc)
    if not count or checked != set(range(count)) or len(items) != count:
        raise ValueError("Offene Seiten")
    return count


def _document_hash(doc):
    # Auch Änderungen im geöffneten PDF erkennen. Eine neue zufällige PDF-ID
    # würde ansonsten selbst bei unverändertem Dokument andere Bytes erzeugen.
    return hashlib.sha256(doc.tobytes(no_new_id=True)).digest()


def _review_hash(items):
    """Die Vorschau an alle Entscheidungen und die genauen Koordinaten binden."""
    digest = hashlib.sha256()
    for hits, risks in items:
        rows = [(kind, [tuple(b) for b in boxes], on) for kind, boxes, on in hits]
        digest.update(repr((rows, risks)).encode("utf-8"))
    return digest.digest()


def _checksum(data, review, document, pages):
    h = hashlib.sha256(data)
    h.update(review)
    h.update(document)
    for digest in pages:
        h.update(digest)
    return h.digest()


def _validate(proof, doc, items, checked):
    count = _require_checked(doc, items, checked)
    if (
        not isinstance(proof, Preview)
        or type(proof.pdf_bytes) is not bytes
        or len(proof._pages) != count
        or proof._review != _review_hash(items)
        or proof._document != _document_hash(doc)
        or proof._checksum
        != _checksum(proof.pdf_bytes, proof._review, proof._document, proof._pages)
    ):
        raise ValueError("Die Vorschau ist nicht mehr gültig. Bitte neu erstellen.")
    return count


def _render_steps(doc, items, checked):
    count = _require_checked(doc, items, checked)
    document = _document_hash(doc)
    review = _review_hash(items)
    # Änderungen zwischen zwei Timer-Aufrufen dürfen nicht in einzelne Seiten
    # einfließen. Die Zahlen in den Rechtecken deshalb ebenfalls kopieren.
    masks = [
        [(kind, [pdf.Rect(b) for b in boxes]) for kind, boxes, on in hits if on]
        for hits, _ in items
    ]
    digests = []
    with pdf.open() as out:
        for i, selected in enumerate(masks):
            digests.append(render(doc[i], selected, out, 200))
            yield i + 1, 2 * count, "Schwärzen"
        data = out.tobytes(garbage=3, deflate=True)
    pages = tuple(digests)
    return Preview(data, review, document, pages, _checksum(data, review, document, pages))


def preview_steps(doc, items, checked):
    """Erstellt und prüft das vollständige PDF im Arbeitsspeicher.

    Der Rückgabewert des Generators (StopIteration.value) ist die Vorschau.
    """
    proof = yield from _render_steps(doc, items, checked)
    count = len(proof._pages)
    with closing(verify_steps(proof.pdf_bytes, proof._pages)) as checks:
        for done in checks:
            yield count + done, 2 * count, "Bildprüfung"
    _validate(proof, doc, items, checked)
    return proof


def _check_file(path, data):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").digest() != hashlib.sha256(data).digest():
            raise ValueError("Die Ausgabedatei stimmt nicht mit der Vorschau überein.")


def pdf_target(dest, source):
    """Gibt für eine vorhandene, ersetzbare PDF den Stand vor der Rückfrage zurück."""
    dest = Path(dest)
    if dest.suffix.lower() != ".pdf":
        raise ValueError("Bitte einen Dateinamen mit der Endung .pdf wählen.")
    if source and dest.resolve() == Path(source).resolve():
        raise ValueError("Die Originaldatei bleibt erhalten. Bitte einen anderen Namen wählen.")
    try:
        current = dest.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(current.st_mode):
        raise ValueError("Bitte eine PDF-Datei als Ziel auswählen.")
    if source and Path(source).exists() and dest.samefile(source):
        raise ValueError("Die Originaldatei bleibt erhalten. Bitte einen anderen Namen wählen.")
    return current


def same_file_version(current, previous):
    """Dateiidentität, Größe und Änderungszeit des geprüften Stands vergleichen."""
    return (
        current is not None
        and previous is not None
        and os.path.samestat(current, previous)
        and current.st_size == previous.st_size
        and current.st_mtime_ns == previous.st_mtime_ns
    )


def _check_target(dest, source, replace):
    current = pdf_target(dest, source)
    if current is None and replace is None:
        return
    if not same_file_version(current, replace):
        raise FileExistsError(
            "Die Zieldatei wurde geändert oder existiert bereits. Bitte erneut wählen."
        )


def save_preview_steps(proof, doc, items, checked, dest, *, source=None, replace=None):
    """Eine geprüfte PDF speichern. Nur ausdrücklich bestätigte Dateien ersetzen."""
    count = _validate(proof, doc, items, checked)
    dest = Path(dest).absolute()
    source = source or doc.name
    _check_target(dest, source, replace)
    # Dieselbe Partition erlaubt das Umbenennen der vollständigen, geprüften Datei.
    stream = tempfile.NamedTemporaryFile(dir=dest.parent, prefix=".caris-", delete=False)
    pending = Path(stream.name)
    owned = os.fstat(stream.fileno())
    try:
        with stream:
            if stream.write(proof.pdf_bytes) != len(proof.pdf_bytes):
                raise OSError("Unvollständige Ausgabedatei")
        with closing(verify_steps(pending, proof._pages)) as checks:
            for done in checks:
                if done < count:
                    yield done, count, "Speichern"
        _validate(proof, doc, items, checked)
        _check_file(pending, proof.pdf_bytes)
        verified = pending.lstat()
        if not os.path.samestat(verified, owned):
            raise RuntimeError("Die temporäre PDF wurde ausgetauscht.")
        _check_target(dest, source, replace)
        if replace is not None:
            pending.replace(dest)
        elif os.name == "nt":
            # Windows lehnt eine zwischenzeitlich entstandene Zieldatei ab.
            pending.rename(dest)
        else:
            # Unter POSIX würde rename eine inzwischen vorhandene Datei ersetzen.
            os.link(pending, dest)
    finally:
        with suppress(FileNotFoundError):
            if os.path.samestat(pending.lstat(), owned):
                pending.unlink()
    yield count, count, "Speichern"
    return verified
