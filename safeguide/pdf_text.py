"""Deterministic PDF text: sub/superscripts, verified table rows and substance cards.

KOSHA PDFs keep a text layer, but ``page.get_text()`` flattens script levels:
``Cu₂O`` becomes ``Cu2O`` and ``mg/m³`` becomes ``mg/m3``.  Each span still
carries its font size, baseline and superscript flag, so the script level can
be rebuilt without OCR or an LLM:

* subscript   – noticeably smaller than the line's main text and lower baseline
* superscript – noticeably smaller and a higher baseline, or the superscript flag

Tables found by ``find_tables`` are emitted only when every cell's text agrees
with an independent clip of the page's text layer, so a misaligned grid cannot
silently attach a value to the wrong row or column.
"""

from __future__ import annotations

import re
from collections import Counter

import pymupdf

TEXT_EXTRACTOR = "spans-script-v1"
SMALL_RATIO = 0.8
BASELINE_TOLERANCE = 0.5

_SUB = dict(zip("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎"))
_SUP = dict(zip("0123456789+-=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ"))
_PLAIN = {value: key for table in (_SUB, _SUP) for key, value in table.items()}


def _script(text: str, table: dict[str, str], marker: str) -> str:
    stripped = text.strip()
    if stripped and all(char in table for char in stripped):
        return "".join(table[char] for char in stripped)
    # No Unicode form for letters: keep an explicit, reversible marker.
    return f"{marker}{{{stripped}}}" if stripped else text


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
        if small and offset > BASELINE_TOLERANCE:
            parts.append(_script(text, _SUB, "_"))
        elif small and (offset < -BASELINE_TOLERANCE or span["flags"] & pymupdf.TEXT_FONT_SUPERSCRIPT):
            parts.append(_script(text, _SUP, "^"))
        else:
            parts.append(text)
    return "".join(parts)


def page_text(page: pymupdf.Page, *, clip: pymupdf.Rect | None = None) -> str:
    """Page (or region) text in reading order with script levels rebuilt."""
    lines = []
    for block in page.get_text("dict", clip=clip)["blocks"]:
        for line in block.get("lines", []):
            text = _line_text(line["spans"])
            if text.strip():
                x0, y0 = line["bbox"][0], line["bbox"][1]
                lines.append((round(y0), x0, text))
    lines.sort(key=lambda value: (value[0], value[1]))
    return "\n".join(text for _, _, text in lines)


def plain(text: str) -> str:
    """Undo script rebuilding, giving the characters as they appear in the text layer."""
    text = re.sub(r"[_^]\{([^}]*)\}", r"\1", text)
    return "".join(_PLAIN.get(char, char) for char in text)


def _collapse(text: str) -> str:
    return " ".join(text.split())


def table_blocks(page: pymupdf.Page) -> list[dict]:
    """Rectangular tables whose every cell agrees with the page text layer.

    Returns ``{"table_index", "bbox", "header", "rows"}`` with script-aware cell
    text.  A table failing any check is dropped, not partially emitted.
    """
    tables = []
    for table_index, table in enumerate(page.find_tables().tables, start=1):
        grid = []
        valid = True
        for row in table.rows:
            cells = []
            for bbox in row.cells:
                if bbox is None:
                    valid = False
                    break
                rect = pymupdf.Rect(bbox)
                rich = _collapse(page_text(page, clip=rect))
                layer = "".join(page.get_text("text", clip=rect).split())
                # Independent check: the rebuilt cell, with scripts undone,
                # must equal the raw text layer inside the same rectangle.
                if "".join(plain(rich).split()) != layer:
                    valid = False
                    break
                cells.append(rich)
            if not valid:
                break
            grid.append(cells)
        if not valid or len(grid) < 2 or len({len(row) for row in grid}) != 1 or len(grid[0]) < 2:
            continue
        if any(not cell for cell in grid[0]) or all(not any(row) for row in grid[1:]):
            continue
        tables.append({"table_index": table_index, "bbox": tuple(round(value, 2) for value in table.bbox), "header": grid[0], "rows": grid[1:]})
    return tables


def table_chunk_text(page_number: int, table: dict) -> str:
    """One line per row, every value labelled with its column header."""
    lines = [f"[PDF {page_number}쪽 표 {table['table_index']}]"]
    for row in table["rows"]:
        pairs = [f"{header}: {value}" for header, value in zip(table["header"], row) if value]
        if pairs:
            lines.append(" · ".join(pairs))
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
    return [
        (pymupdf.Rect(line["bbox"]), _line_text(line["spans"]).strip())
        for block in page.get_text("dict")["blocks"] for line in block.get("lines", [])
    ]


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
