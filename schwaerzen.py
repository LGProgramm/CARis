"""Local PDF name search. All exports are review copies."""

import math
import re
import unicodedata

import pymupdf as pdf


def fold(s):
    return (
        unicodedata.normalize("NFKC", s)
        .casefold()
        .translate(str.maketrans({"‐": "-", "‑": "-", "ä": "ae", "ö": "oe", "ü": "ue", "\xad": ""}))
    )


class Search:
    def __init__(self, regex, pairs, ocr, terms):
        self.terms = terms
        self.unmatched = dict.fromkeys(terms)
        self.regex, self.pairs, self.ocr = regex, pairs, ocr
        self.cache = {}


def skeleton(word):
    return word.translate(str.maketrans("i10", "llo"))


def close(a, b):
    if a == b:
        return True
    if len(b) < 4:
        return False
    a, b = skeleton(a), skeleton(b)
    if a == b:
        return True
    if max(len(a), len(b)) < 5 or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) == 1 or (
            len(diff) == 2
            and diff[1] == diff[0] + 1
            and a[diff[0] : diff[1] + 1] == b[diff[0] : diff[1] + 1][::-1]
        )
    if len(a) > len(b):
        a, b = b, a
    return any(a == b[:i] + b[i + 1 :] for i in range(len(b)))


# In Dateinamen trennt ein Unterstrich häufig einzelne Wörter. Zum Beispiel
# soll „Probe“ auch in „Anlage_Probe_Brief.pdf“ gefunden werden. Bindestriche
# bleiben Bestandteil von Doppelnamen und die Grenzen von Nummern bleiben streng.
LETTER_START = r"(?<![^\W_])(?<!-)"
LETTER_END = r"(?![^\W_]|-)"


def literal_regex(value):
    """Match complete entries. A line break can replace a space in an address."""
    words = value.split()
    expression = re.escape(words[0])
    for prev, word in zip(words, words[1:]):
        if re.fullmatch(r"\d{5}", word) and re.search(r"\d[a-z]?,?$", prev):
            if prev.endswith(","):
                expression = expression[:-1]
            expression += r"(?:,\s*|\s+)"
        elif prev[-1].isalpha() and word[0].isalpha():
            expression += r"[\s_]+"
        else:
            expression += r"\s+"
        expression += re.escape(word)
    left = LETTER_START if value[0].isalpha() else ""
    right = LETTER_END if value[-1].isalpha() else ""
    if value[0].isdigit():
        left = r"(?<![\w-])(?<!\d[./])"
    if value[-1].isdigit():
        right = r"(?![\w-])(?![./]\d)"
    # Positive lookahead also finds overlapping occurrences.
    return re.compile(left + r"(?=(" + expression + r")" + right + r")")


def add_terms(spans, pattern, text, native):
    ranges = []
    for label, rule in pattern.terms.items():
        for lo, hi in ((0, native), (native, len(text))):
            if lo == hi:
                continue
            for match in rule.finditer(text, lo, hi):
                pattern.unmatched.pop(label, None)
                start, end = match.span(1)
                ranges.append((start, end))
    if not ranges:
        return spans
    # Merge overlapping explicit entries, never splitting a house number into
    # independent search words. Leave partially overlapping name rules intact.
    merged = []
    for a, b in sorted(set(ranges)):
        if merged and a < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    # A complete literal overrides a contained name variant or conflict.
    kept = []
    j = 0
    for start, end, kind in sorted(spans):
        while j < len(merged) and merged[j][1] <= start:
            j += 1
        if j == len(merged) or not (merged[j][0] <= start and end <= merged[j][1]):
            kept.append((start, end, kind))
    return kept + [(a, b, "Suchbegriff") for a, b in merged]


def compile_names(names, ocr=False, terms=()):
    unique = {}
    for entry in terms:
        normalized = " ".join(fold(entry).split())
        if normalized:
            unique.setdefault(normalized, entry.strip())
    literals = {label: literal_regex(value) for value, label in unique.items()}
    pairs = []
    full, partial = set(), set()
    for name in names:
        words = fold(name).split()
        if not words:
            continue
        if len(words) > 1:
            pairs.append((words[0], words[-1]))

        def term(word):
            left = r"(?<!_)" if word[0].isdigit() else ""
            right = r"(?!_)" if word[-1].isdigit() else ""
            return left + r"[ \t]*".join(map(re.escape, word)) + right

        last = term(words[-1])
        full.add(r"[\s_]+".join(map(term, words)))
        if len(words) > 1:
            full.add(last + r"\s*,\s*" + r"[\s_]+".join(map(term, words[:-1])))
            partial.update([last, term(words[0][0]) + r"\.\s*(?:[^\W\d_]\.\s*){0,2}" + last])
    if not full and not literals:
        raise ValueError("Keine Namen oder Suchbegriffe angegeben")

    def group(parts):
        return "|".join(sorted(parts, key=len, reverse=True)) or "(?!)"

    return Search(
        re.compile(
            LETTER_START
            + r"(?:(?P<direkt>"
            + group(full)
            + r")|"
            + group(partial)
            + r")s?"
            + LETTER_END
        ),
        pairs,
        ocr,
        literals,
    )


def _areas(coords):
    boxes = {}
    for item in coords:
        if item:
            key, b = item
            boxes[key] = boxes.get(key, pdf.Rect(b)) | pdf.Rect(b)
    return list(boxes.values())


def _same_area(a, b):
    return (a & b).get_area() >= 0.72 * min(a.get_area(), b.get_area()) > 0


# Eine Adresse bleibt ein Vorschlag. Außerhalb davon trennen auch Unterstriche
# und Satzzeichen die Wörter, etwa in „Anlage_Wohngeld_Datei.pdf“.
_WORD_OR_MAIL = re.compile(
    r"(?<![\w.%+-])[\w%+-]+(?:\.[\w%+-]+)*@(?:[\w-]+\.)+[^\W\d_]{2,}"
    r"|-?[^\W_]+(?:-[^\W_]+)*-?"
)


def _ocr_continuation(row, following):
    """Ein Trennstrich allein reicht über verschiedene OCR-Lesedurchläufe hinweg nicht."""
    first, a = row[-1]
    second, b = following[0]
    if not first.endswith(("-", "‐", "‑")) or not second:
        return False
    if not (second[0].islower() or (first.isupper() and second.isupper())):
        return False
    if fold(second) in {"und", "oder", "bzw", "sowie"}:
        return False
    height = max(a[3] - a[1], b[3] - b[1])
    return 0.6 * height <= b[1] - a[1] <= 2.2 * height and abs(b[0] - row[0][1][0]) <= 3 * height


def _ocr_words(rows):
    # OCR liefert nur eine Box je Token. Der Dialog muss den gesamten Text
    # der Box ausweisen, auch bei Dateinamen und angehängten Satzzeichen.
    skip_first = False
    for n, row in enumerate(rows):
        start = int(skip_first)
        skip_first = False
        for i in range(start, len(row)):
            name, bbox = row[i]
            areas = [pdf.Rect(bbox)]
            raw = fold(name)
            if (
                i == len(row) - 1
                and n + 1 < len(rows)
                and rows[n + 1]
                and _ocr_continuation(row, rows[n + 1])
            ):
                tail, box = rows[n + 1][0]
                name = name[:-1] + tail
                raw += "\n" + fold(tail)
                areas.append(pdf.Rect(box))
                skip_first = True
            yield name, raw, areas


def _add_ocr_part(matches, name, areas):
    for i, (other_name, kind, other) in enumerate(matches):
        if kind == "Suchbegriff":
            # Bei einer vorhandenen Textebene die präzisen Glyphengrenzen behalten.
            if any(_same_area(a, b) for a in areas for b in other):
                return
        elif len(other) == len(areas) and all(_same_area(a, b) for a, b in zip(areas, other)):
            if fold(other_name) == fold(name):
                matches[i] = (other_name, kind, [a | b for a, b in zip(areas, other)])
            elif sum(b.get_area() for b in areas) < sum(b.get_area() for b in other):
                # Bei unterschiedlicher Worttrennung keine fremden Wörter mit überdecken.
                matches[i] = (name, kind, areas)
            return
    matches.append((name, "OCR Suchbegriff", areas))


def _collect_word_parts(result, needles, text, native, original, coords, ocr_rows):
    exact_terms = {term for _, term, _ in needles} if ocr_rows else set()
    exact_areas = {}
    for token in _WORD_OR_MAIL.finditer(text, 0, native):
        word = token[0]
        if word in exact_terms:
            exact_areas.setdefault(word, []).extend(_areas(coords[token.start() : token.end()]))
        labels = [label for label, term, _ in needles if term != word and term in word]
        if not labels:
            continue
        start, end = token.span()
        name = "".join(original[start:end])
        areas = _areas(coords[start:end])
        for label in labels:
            result.setdefault(label, []).append((name, "Suchbegriff", areas))
    for name, raw, areas in _ocr_words(ocr_rows):
        word = fold(name)
        for label, term, rule in needles:
            if term not in word or rule.search(raw):
                continue
            if any(_same_area(a, b) for a in areas for b in exact_areas.get(term, ())):
                continue
            _add_ocr_part(result.setdefault(label, []), name, areas)


def _name_context(original, coords, first, start, end):
    """Offer the actual two words, never a guess at the person's identity."""
    last = start
    while last > first and original[last - 1].isspace():
        last -= 1
    prior = "".join(original[first:last])
    surname = "".join(original[start:end])
    # Avoid initials already included in the partial hit, sentence breaks,
    # headings and common connectors. The user can still decide on the hit.
    word = r"[^\W\d_]+(?:[-‐‑][^\W\d_]+)*"
    if not re.fullmatch(word + r"|[^\W\d_]\.", prior) or not re.fullmatch(word, surname):
        return None
    if fold(prior) in {"an", "bei", "das", "der", "die", "fa", "firma", "fuer", "und", "von"}:
        return None
    if first and re.match(r"[\w'’‐‑-]", original[first - 1]):
        return None
    # Only join adjacent words on the same line. A PDF text run or OCR line
    # may also contain separate table cells.
    left = _areas(coords[first:last])
    right = _areas(coords[start:end])
    if len(left) != 1 or len(right) != 1 or coords[first][0] != coords[start][0]:
        return None
    a, b = left[0], right[0]
    if not a.x0 < b.x0 or b.x0 - a.x1 > max(a.height, b.height) or a.y1 <= b.y0 or b.y1 <= a.y0:
        return None
    return f"{prior} {surname}", surname, [a | b]


def analyse(page, pattern, conflicts=None, word_parts=None):
    """Optionally return name context and separate whole-word suggestions per term."""
    chars = []
    coords = []
    risks = set()
    upper = set()
    original = []
    if conflicts is not None:
        conflicts.clear()
    needles = []
    if word_parts is not None:
        word_parts.clear()
        needles = [
            (label, fold(label), rule) for label, rule in pattern.terms.items() if label.isalpha()
        ]
    keep_original = conflicts is not None or bool(needles)

    def append_char(c, position):
        if c.isupper():
            upper.add(len(chars))
        for i, ch in enumerate(fold(c)):
            chars.append(ch)
            coords.append(position)
            if keep_original:
                # Preserve offsets even where one glyph expands, e.g. ü -> ue.
                original.append(c if i == 0 else "")

    if page.get_image_info():
        risks.add("Bild")
    if page.get_drawings():
        risks.add("Vektorgrafik")
    if page.first_annot or page.first_widget:
        risks.add("Annotation/Formular")
    for block in page.get_text("rawdict", flags=pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES)[
        "blocks"
    ]:
        for line in block.get("lines", []):
            if chars and chars[-1] in ("-", "‐"):
                chars.pop()
                if keep_original:
                    original.pop()
                key, hyphen = coords.pop()
                if coords and coords[-1] and coords[-1][0] == key:
                    coords[-1] = (key, tuple(pdf.Rect(coords[-1][1]) | pdf.Rect(hyphen)))
            elif chars:
                append_char("\n", None)
            for span in line["spans"]:
                for c in span["chars"]:
                    if c["c"] == "\ufffd":
                        risks.add("Zeichencodierung")
                    append_char(c["c"], (id(line), c["bbox"]))
    native = len(chars)
    ocr_rows = []
    if pattern.ocr and ("Bild" in risks or not chars or "Vektorgrafik" in risks):
        from bildtext import scan

        for num, row in enumerate(scan(page, pattern.cache, not chars or "Vektorgrafik" in risks)):
            if needles:
                ocr_rows.append(row)
            for j, (word, bbox) in enumerate(row):
                append_char(" " if j else "\n", None)
                for c in word:
                    append_char(c, (-1 - num, bbox))
        risks.add("OCR prüfen" if len(chars) > native else "OCR ohne Text")
    s = "".join(chars)
    if needles:
        _collect_word_parts(word_parts, needles, s, native, original, coords, ocr_rows)
    if not s.strip():
        risks.add("Kein Text")
    hits = []
    spans = []
    prefixes = {}
    for match in pattern.regex.finditer(s):
        start, end = match.span()
        kind = "direkt" if match["direkt"] else "Variante"
        if kind == "Variante":
            prior = re.search(r"([\w-]+)\.?[ \t]+$", s[max(0, start - 60) : start])
            if (
                prior
                and start - len(prior[0]) in upper
                and prior[1] not in {"herr", "herrn", "frau", "dr", "prof"}
            ):
                kind = "Konflikt"
                if conflicts is not None:
                    prefixes[start] = start - len(prior[0])
            if re.match(r"[ \t]+(?:gmbh|ag|kg|ohg|e\.v\.|ug)\b", s[end:]):
                kind = "Firma / Konflikt"
        spans.append((start, end, kind))
    # Restrict fuzzy matching to a first name and nearby surname on the same line.
    for line in re.finditer(r"[^\n]+", s):
        words = list(re.finditer(r"[\w-]+", line[0]))
        for i, first in enumerate(words):
            for given, last in pattern.pairs:
                if not close(first[0], given):
                    continue
                for offset, other in enumerate(words[i + 1 : i + 4], 1):
                    compound = other[0].startswith(last + "-") or other[0].endswith("-" + last)
                    if not compound and not close(other[0], last):
                        continue
                    a, b = line.start() + first.start(), line.start() + other.end()
                    if not re.fullmatch(r"[\w. \t-]+", s[a:b]):
                        continue
                    if any(
                        x < b and y > a and (k == "direkt" or x < a or y > b) for x, y, k in spans
                    ):
                        continue
                    spans = [entry for entry in spans if not (a <= entry[0] and entry[1] <= b)]
                    kind = "Doppelname" if compound else "Zusatzname" if offset > 1 else "Ähnlich"
                    if any(
                        line.start() + m.start() not in upper for m in words[i + 1 : i + offset]
                    ):
                        kind = "Kontext / Konflikt"
                    spans.append((a, b, kind))
                    break
    given_names = {g for g, _ in pattern.pairs if len(g) >= 3}
    for token in re.finditer(r"[\w-]+", s):
        if token[0] in given_names and not any(
            x < token.end() and y > token.start() for x, y, _ in spans
        ):
            spans.append((*token.span(), "Vorname / Konflikt"))
    if pattern.terms:
        spans = add_terms(spans, pattern, s, native)
    for start, end, kind in sorted(spans):
        context = None
        if kind == "Konflikt" and start in prefixes:
            first = prefixes[start]
            if not any(a < start and b > first for a, b, _ in spans):
                context = _name_context(original, coords, first, start, end)
        if start >= native:
            kind = "OCR " + kind
        areas = _areas(coords[start:end])
        if start < native or not areas:
            if context:
                conflicts[len(hits)] = context
            hits.append((kind, areas))
            continue
        # The OCR reader can return the same address at several resolutions.
        # Combine corresponding lines only, never the gap between two lines.
        for idx, (previous, other) in enumerate(hits):
            if (
                not previous.startswith("OCR")
                or len(other) != len(areas)
                or previous.endswith("Konflikt") != kind.endswith("Konflikt")
            ):
                continue
            if all(_same_area(a, b) for a, b in zip(areas, other)):
                label = "OCR Konflikt" if kind.endswith("Konflikt") else "OCR kombiniert"
                if previous == kind == "OCR Suchbegriff":
                    label = kind
                if conflicts is not None and idx in conflicts:
                    old = conflicts.pop(idx)
                    if context and old[:2] == context[:2]:
                        conflicts[idx] = (old[0], old[1], [old[2][0] | context[2][0]])
                hits[idx] = (label, [a | b for a, b in zip(areas, other)])
                break
        else:
            if context:
                conflicts[len(hits)] = context
            hits.append((kind, areas))
    # OCR may also have found a separate, automatically selected hit over
    # the same words. In that case the two-word choice would be misleading.
    if conflicts and len(chars) > native:
        for idx, (_, _, full) in list(conflicts.items()):
            if any(
                j != idx and _same_area(full[0], b)
                for j, (_, boxes) in enumerate(hits)
                for b in boxes
            ):
                del conflicts[idx]
    return hits, sorted(risks)


def render(page, hits, out, dpi):
    scale = pdf.Matrix(dpi / 72, dpi / 72)
    pix = page.get_pixmap(matrix=scale, alpha=False)
    for _, boxes in hits:
        for box in boxes:
            b = (box + (-2, -2, 2, 2)) * page.rotation_matrix * scale
            rect = (
                pdf.IRect(math.floor(b.x0), math.floor(b.y0), math.ceil(b.x1), math.ceil(b.y1))
                & pix.irect
            )
            if rect.is_empty or not pix.set_rect(rect, (0, 0, 0)):
                raise RuntimeError("Schwärzung außerhalb der Seite")
    digest = pix.digest
    target = out.new_page(width=page.rect.width, height=page.rect.height)
    xref = target.insert_image(target.rect, pixmap=pix)
    out.update_stream(xref, pix.samples, compress=True)
    return digest


def verify_steps(pending, digests):
    """Check a PDF file or an in-memory preview, yielding verified page counts."""
    source = {"stream": pending} if isinstance(pending, bytes) else {"filename": pending}
    with pdf.open(filetype="pdf", **source) as check:
        if len(check) != len(digests) or check.embfile_count() or check.get_xml_metadata():
            raise ValueError("Strukturprüfung fehlgeschlagen")
        for page, digest in zip(check, digests):
            images = page.get_images()
            if (
                len(images) != 1
                or page.get_text()
                or page.first_annot
                or page.first_widget
                or pdf.Pixmap(check, images[0][0]).digest != digest
            ):
                raise ValueError(f"Bildprüfung fehlgeschlagen auf Seite {page.number + 1}")
            yield page.number + 1
