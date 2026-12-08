"""Deterministic PDF text: sub/superscripts, verified table rows and substance cards.

KOSHA PDFs keep a text layer, but ``page.get_text()`` flattens script levels:
``Cu₂O`` becomes ``Cu2O`` and ``mg/m³`` becomes ``mg/m3``.  Each span still
carries its font size, baseline and superscript flag, so the script level can
be rebuilt without OCR or an LLM:

* subscript   – noticeably smaller than the line's main text and lower baseline
* superscript – noticeably smaller and a higher baseline, or the superscript flag

Many KOSHA PDFs store no space characters between Korean words; the gap
between glyphs is the only word boundary.  A gap clearly wider than the line's
usual letter gap is turned back into a space.

Tables found by ``find_tables`` are emitted only when every cell's text agrees
with an independent clip of the page's text layer, so a misaligned grid cannot
silently attach a value to the wrong row or column.  Merged cells are filled
from the cell that covers them, so every row keeps its row and column labels.
In page text, each detected table is read cell by cell, so side-by-side cells
are not interleaved line by line.
"""

from __future__ import annotations

import re
from collections import Counter

import pymupdf

TEXT_EXTRACTOR = "spans-script-v2"
SMALL_RATIO = 0.8
BASELINE_TOLERANCE = 0.5
# A word gap: wider than the line's median letter gap by this share of the font size.
WORD_GAP = 0.25
# A first-row cell longer than this is content, not a column header.
HEADER_LIMIT = 40

_SUB = dict(zip("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎"))
_SUP = dict(zip("0123456789+-=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ"))
_PLAIN = {value: key for table in (_SUB, _SUP) for key, value in table.items()}


def _script(text: str, table: dict[str, str], marker: str) -> str:
    stripped = text.strip()
    if stripped and all(char in table for char in stripped):
        return "".join(table[char] for char in stripped)
    # No Unicode form for letters: keep an explicit, reversible marker.
    return f"{marker}{{{stripped}}}" if stripped else text


def _spaced(spans: list[dict]) -> list[dict]:
    """``rawdict`` spans with a ``text`` key, restoring word spaces from glyph gaps."""
    chars = [(index, char) for index, span in enumerate(spans) for char in span["chars"]]
    gaps, previous = [], None
    for _, char in chars:
        if char["c"].isspace():
            previous = None
            continue
        if previous is not None:
            gaps.append(char["bbox"][0] - previous["bbox"][2])
        previous = char
    median = sorted(gaps)[len(gaps) // 2] if len(gaps) >= 2 else None
    texts: list[list[str]] = [[] for _ in spans]
    previous = None
    for index, char in chars:
        if char["c"].isspace():
            texts[index].append(char["c"])
            previous = None
            continue
        if median is not None and previous is not None and char["bbox"][0] - previous["bbox"][2] > median + WORD_GAP * spans[index]["size"]:
            texts[index].append(" ")
        texts[index].append(char["c"])
        previous = char
    return [{**span, "text": "".join(text)} for span, text in zip(spans, texts)]


def _line_text(spans: list[dict]) -> str:
    spans = [span for span in spans if span["text"]]
    if not spans:
        return ""
    # The line's main size is the size carrying the most characters.
    weights = Counter()
    for span in spans:
        weights[round(span["size"], 1)] += len(span["text"].strip()) or 0
    main_size = max(weights, key=lambda size: (weights[size], size))
    main_spans = [span for span in spans if round(span["size"], 1) == main_size]
    baseline = sorted(span["origin"][1] for span in main_spans)[len(main_spans) // 2]
    parts = []
    for span in spans:
        text = span["text"]
        small = span["size"] < main_size * SMALL_RATIO and text.strip()
        offset = span["origin"][1] - baseline
        lead = " " if text[:1].isspace() else ""
        if small and offset > BASELINE_TOLERANCE:
            parts.append(lead + _script(text, _SUB, "_"))
        elif small and (offset < -BASELINE_TOLERANCE or span["flags"] & pymupdf.TEXT_FONT_SUPERSCRIPT):
            parts.append(lead + _script(text, _SUP, "^"))
        else:
            parts.append(text)
    return "".join(parts)


def _lines(page: pymupdf.Page, clip: pymupdf.Rect | None = None) -> list[tuple[pymupdf.Rect, str]]:
    return [
        (pymupdf.Rect(line["bbox"]), _line_text(_spaced(line["spans"])))
        for block in page.get_text("rawdict", clip=clip)["blocks"] for line in block.get("lines", [])
    ]


def _reading_order(lines: list[tuple[pymupdf.Rect, str]]) -> list[tuple[pymupdf.Rect, str]]:
    """Top to bottom; lines whose vertical centres nearly coincide form one row, read left to right.

    Comparing centres rather than top edges keeps a bold label (taller glyph
    box) before the value printed beside it.
    """
    rows: list[list[tuple[pymupdf.Rect, str]]] = []
    for rect, text in sorted(lines, key=lambda line: (line[0].y0 + line[0].y1) / 2):
        centre = (rect.y0 + rect.y1) / 2
        if rows:
            anchor = rows[-1][0][0]
            if centre - (anchor.y0 + anchor.y1) / 2 <= max(2.0, 0.4 * min(rect.height, anchor.height)):
                rows[-1].append((rect, text))
                continue
        rows.append([(rect, text)])
    return [line for row in rows for line in sorted(row, key=lambda line: line[0].x0)]


def page_text(page: pymupdf.Page, *, clip: pymupdf.Rect | None = None, tables: list | None = None) -> str:
    """Page (or region) text in reading order with script levels rebuilt.

    With ``tables`` (``find_tables`` results), text inside each table is read
    cell by cell in row order instead of line by line across the page.
    """
    regions = [pymupdf.Rect(table.bbox) for table in tables or ()]
    lines = []
    for rect, text in _lines(page, clip):
        centre = pymupdf.Point((rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2)
        if text.strip() and not any(region.contains(centre) for region in regions):
            lines.append((rect, text))
    for table, region in zip(tables or (), regions):
        cells = [page_text(page, clip=pymupdf.Rect(bbox)) for row in table.rows for bbox in row.cells if bbox is not None]
        text = "\n".join(cell for cell in cells if cell.strip())
        if text:
            lines.append((pymupdf.Rect(region.x0, region.y0, region.x1, region.y0 + 1), text))
    return "\n".join(text for _, text in _reading_order(lines))


def plain(text: str) -> str:
    """Undo script rebuilding, giving the characters as they appear in the text layer."""
    text = re.sub(r"[_^]\{([^}]*)\}", r"\1", text)
    return "".join(_PLAIN.get(char, char) for char in text)


def _collapse(text: str) -> str:
    return " ".join(text.split())


def _letters(text: str) -> Counter:
    return Counter("".join(text.split()))


def _fills(page: pymupdf.Page) -> list[tuple[pymupdf.Rect, tuple]]:
    return [(drawing["rect"], tuple(round(v, 2) for v in drawing["fill"])) for drawing in page.get_drawings() if drawing.get("fill")]


def _fill(rect: pymupdf.Rect, fills: list[tuple[pymupdf.Rect, tuple]]) -> tuple | None:
    """Background colour covering most of ``rect`` (a shaded header cell)."""
    for area, colour in fills:
        if (area & rect).get_area() > 0.5 * rect.get_area() and colour != (1.0, 1.0, 1.0):
            return colour
    return None


def _table_block(page: pymupdf.Page, table, fills) -> dict | None:
    rows = table.rows
    width = len(rows[0].cells) if rows else 0
    if len(rows) < 2 or width < 2 or any(len(row.cells) != width for row in rows):
        return None
    cells: dict[tuple[int, int], tuple[pymupdf.Rect, str]] = {}
    for r, row in enumerate(rows):
        for c, bbox in enumerate(row.cells):
            if bbox is None:
                continue
            rect = pymupdf.Rect(bbox)
            rich = _collapse(page_text(page, clip=rect))
            # Independent check: the rebuilt cell, with scripts undone, must
            # hold exactly the characters of the raw text layer in the same
            # rectangle (order may differ where lines share a baseline).
            if _letters(plain(rich)) != _letters(page.get_text("text", clip=rect)):
                return None
            cells[(r, c)] = (rect, rich)
    starts = []
    for c in range(width):
        xs = [rows[r].cells[c][0] for r in range(len(rows)) if rows[r].cells[c] is not None]
        if not xs:
            return None
        starts.append(min(xs))
    starts.append(table.bbox[2])
    # Every slot points at the real cell that covers it (itself, or a merged cell).
    source: list[list[tuple[int, int]]] = []
    for r, row in enumerate(rows):
        middle = (row.bbox[1] + row.bbox[3]) / 2
        line = []
        for c in range(width):
            if (r, c) in cells:
                line.append((r, c))
                continue
            point = pymupdf.Point((starts[c] + starts[c + 1]) / 2, middle)
            cover = next((key for key, (rect, _) in cells.items() if key[0] <= r and key[1] <= c and rect.contains(point)), None)
            if cover is None:
                return None
            line.append(cover)
        source.append(line)
    text = lambda key: cells[key][1]  # noqa: E731
    # Header rows: row 0, the row under a header cell spanning several columns
    # (a grouped header: every other column continues row 0 downwards), and
    # the rows header cells reach down into.
    spanned = {c for c in range(width) if source[0].count(source[0][c]) > 1}
    grouped = spanned and len(rows) > 2 and all(source[1][c][0] == 0 for c in range(width) if c not in spanned)
    depth = 2 if grouped else 1
    while depth < len(rows) and any(key[0] < depth for key in source[depth]):
        depth += 1

    def labels(first: int, last: int) -> list[str]:
        out = []
        for c in range(width):
            seen = []
            for r in range(first, last):
                value = text(source[r][c])
                if value and value not in seen:
                    seen.append(value)
            out.append(" ".join(seen))
        return out

    header = labels(0, depth)
    if not any(header):
        return None
    if any(len(label) > HEADER_LIMIT for label in header):
        # Too long for a column header: a headerless list.  Two columns read
        # as "item: value"; wider rows keep their values unlabelled.
        depth, header = 0, [""] * width
        if width == 2:
            body = []
            for r in range(len(rows)):
                first, second = source[r]
                if text(first) and text(second) and first != second:
                    body.append([(text(first), text(second))])
                elif text(first):
                    body.append([("", text(first))])
            return {"bbox": tuple(round(value, 2) for value in table.bbox), "header": header, "rows": body} if body else None
    shaded = all(_fill(cells[key][0], fills) for key in set(source[0]))
    current, body = header, []
    for r in range(depth, len(rows)):
        keys = list(dict.fromkeys(source[r]))
        # In a table with a shaded header, a later row of short shaded cells
        # (any shade) starts a new section with its own column labels.
        if shaded and all(_fill(cells[key][0], fills) and len(text(key)) <= HEADER_LIMIT for key in keys):
            current = labels(r, r + 1)  # a new shaded header row starts a section
            continue
        pairs, used = [], set()
        for c in range(width):
            key = source[r][c]
            if key in used or not text(key):
                continue
            used.add(key)
            if pairs and pairs[-1][0] == current[c]:  # columns under one merged header
                pairs[-1] = (current[c], f"{pairs[-1][1]} {text(key)}")
            else:
                pairs.append((current[c], text(key)))
        if len(keys) == 1 and pairs:  # one cell across the whole row: a note
            pairs = [("", pairs[0][1])]
        if pairs:
            body.append(pairs)
    if not body:
        return None
    return {"bbox": tuple(round(value, 2) for value in table.bbox), "header": header, "rows": body}


def table_blocks(page: pymupdf.Page, *, tables: list | None = None) -> list[dict]:
    """Tables whose every cell agrees with the page text layer.

    Returns ``{"table_index", "bbox", "header", "rows"}``; each row is a list of
    ``(label, value)`` pairs.  A table failing any check is dropped, not
    partially emitted.
    """
    found = page.find_tables().tables if tables is None else tables
    fills = _fills(page) if found else []
    blocks = []
    for table_index, table in enumerate(found, start=1):
        block = _table_block(page, table, fills)
        if block:
            blocks.append({"table_index": table_index, **block})
    return blocks


def table_chunk_text(page_number: int, table: dict) -> str:
    """One line per row, every value labelled with its column header."""
    lines = [f"[PDF {page_number}쪽 표 {table['table_index']}]"]
    for pairs in table["rows"]:
        lines.append(" · ".join(f"{label}: {value}" if label else value for label, value in pairs))
    return "\n".join(lines)


# Labels of the substance information card at the start of each A-series
# measurement method.  Spaces may appear between label characters ("비 중").
CARD_LABELS = ("분자식", "화학식", "분자량", "CAS No.", "녹는점", "끓는점", "비중", "용해도")
# Labels that only end the previous value.  The exposure-limit block after
# them is a two-column layout whose reading order is not reliable.
CARD_STOP_LABELS = ("특징, 발생원및용도", "노출기준", "동의어", "분석원리및적용성")
_CARD_LABEL = re.compile("|".join(r"\s*".join(map(re.escape, label)) for label in CARD_LABELS + CARD_STOP_LABELS))


def parse_substance_card(text: str) -> dict[str, str]:
    """``label: value`` pairs of a substance card; the first occurrence of each label wins."""
    collapsed = _collapse(text)
    matches = [match for match in _CARD_LABEL.finditer(collapsed) if collapsed[match.end():match.end() + 2].lstrip().startswith(":") or "".join(match.group().split()) == "노출기준"]
    card: dict[str, str] = {}
    for current, following in zip(matches, matches[1:] + [None]):
        compact = "".join(current.group().split())
        label = next((name for name in CARD_LABELS if "".join(name.split()) == compact), None)
        if label is None or label in card:
            continue
        start = collapsed.index(":", current.end()) + 1
        value = collapsed[start:following.start() if following else len(collapsed)].strip()
        if following is None and len(value) > 40:  # an unbounded tail is not a field value
            continue
        if value:
            card[label] = value
    return card


def _page_lines(page: pymupdf.Page) -> list[tuple[pymupdf.Rect, str]]:
    return [(rect, text.strip()) for rect, text in _lines(page)]


def read_substance_card(page: pymupdf.Page) -> dict[str, dict]:
    """Read card fields two independent ways and mark agreement.

    * geometry   – the nearest text line right of the label on the same row
    * text order – ``parse_substance_card`` over the reading-order page text

    ``verified`` is True only when both give the same value.  No OCR or LLM.
    """
    lines = _page_lines(page)
    by_order = parse_substance_card(page_text(page))
    card: dict[str, dict] = {}
    for label in CARD_LABELS:
        compact = "".join(label.split())
        for anchor, text in lines:
            head, colon, tail = text.partition(":")
            if not colon or "".join(head.split()) != compact:
                continue
            value = _collapse(tail)
            if not value:  # value printed as the next line to the right
                height = anchor.y1 - anchor.y0
                right = [
                    (rect, other) for rect, other in lines
                    if other and rect.x0 >= anchor.x1 - 1 and min(rect.y1, anchor.y1) - max(rect.y0, anchor.y0) > height * 0.5
                ]
                if not right:
                    continue
                value = _collapse(min(right, key=lambda pair: pair[0].x0)[1])
                if value.endswith(":"):  # reached the next label: no value
                    continue
            card[label] = {"value": value, "verified": _collapse(by_order.get(label, "")) == value, "bbox": tuple(round(v, 1) for v in anchor)}
            break
    return card


def card_value_on_label_row(page: pymupdf.Page, label: str, value: str, *, tolerance: float = 16.0) -> bool:
    """Geometric cross-check: the value is printed right of its label on the same row."""
    labels = page.search_for(label)
    values = page.search_for(plain(value))
    return any(abs(found.y0 - anchor.y0) <= tolerance and found.x0 >= anchor.x0 for anchor in labels for found in values)
