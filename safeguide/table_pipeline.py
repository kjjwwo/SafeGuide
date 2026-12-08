"""Preserve PDF table candidates for review without treating them as facts.

The JSON produced here is deliberately a review artifact.  It is not sent to the
answer index, because a visually plausible cell extraction is not enough to make
the value a reliable source.
"""

from __future__ import annotations

import json
import hashlib
from pathlib import Path
from typing import Any

import pymupdf


STATUS_NEEDS_REVIEW = "needs_review"
STATUS_AUTO_MATCHED = "auto_matched"
STATUS_VERIFIED = "verified"


def pdf_sha256(pdf_path: Path) -> str:
    """Bind review decisions to these exact PDF bytes."""
    return hashlib.sha256(pdf_path.read_bytes()).hexdigest()


def _value_and_unit(value: str) -> tuple[str, str]:
    match = __import__("re").match(r"^\s*(.+?)\s+([A-Za-z%µμ/]+)\s*$", value)
    return (match.group(1), match.group(2)) if match else (value.strip(), "")


def _cell_records(rows: list[list[str]], checks: list[list[dict]]) -> list[dict[str, Any]]:
    """Capture the row/column identity needed to safely compare a cell."""
    if len(rows) < 2 or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        return []
    if any(cell.get("bbox") is None for row in checks for cell in row):
        return []
    headers = rows[0]
    if any(not header.strip() for header in headers) or any(not row[0].strip() for row in rows[1:]):
        return []
    records = []
    for row_index, row in enumerate(rows[1:], start=1):
        for column_index, raw in enumerate(row[1:], start=1):
            value, unit = _value_and_unit(raw)
            cell = checks[row_index][column_index]
            records.append({
                "row_index": row_index, "column_index": column_index,
                "row_header": row[0], "column_header": headers[column_index],
                "value": value, "unit": unit, "bbox": cell["bbox"],
                "text_layer_check": cell["text_layer_check"],
                "comparison_status": STATUS_NEEDS_REVIEW,
                "verification_status": STATUS_NEEDS_REVIEW,
            })
    return records


def compare_cell_with_image(cell: dict[str, Any], visual: dict[str, str]) -> dict[str, Any]:
    """Record an automatic comparison, never a human verification.

    Identity includes headers as well as value and unit, preventing a correct
    number from a different material row or column being accepted.
    """
    fields = ("row_header", "column_header", "value", "unit")
    if any(not str(cell.get(field, "")).strip() for field in ("row_header", "column_header", "value")):
        cell["comparison_status"] = STATUS_NEEDS_REVIEW
        cell["comparison_reason"] = "missing_row_or_column_identity"
    elif all("".join(str(cell.get(field, "")).split()) == "".join(str(visual.get(field, "")).split()) for field in fields):
        cell["comparison_status"] = STATUS_AUTO_MATCHED
        cell["comparison_reason"] = "image_and_text_match"
    else:
        cell["comparison_status"] = STATUS_NEEDS_REVIEW
        cell["comparison_reason"] = "image_and_text_disagree"
    cell["verification_status"] = STATUS_NEEDS_REVIEW
    return cell


def approve_cell(candidate: dict[str, Any], cell: dict[str, Any], *, pdf_path: Path, reviewer: str) -> dict[str, Any]:
    """Apply an explicit human approval only to an auto-matched current PDF cell."""
    if not reviewer.strip():
        raise ValueError("A reviewer identifier is required")
    if candidate.get("pdf_sha256") != pdf_sha256(pdf_path):
        raise ValueError("PDF changed; prior approval cannot be reused")
    if cell.get("comparison_status") != STATUS_AUTO_MATCHED:
        raise ValueError("Only an image/text matched cell can be approved")
    cell["verification_status"] = STATUS_VERIFIED
    cell["reviewer"] = reviewer.strip()
    cell["reviewed_pdf_sha256"] = candidate["pdf_sha256"]
    return cell


def approve_review_cell(
    review_path: Path, *, guide_no: str, page: int, table_index: int, row_index: int, column_index: int,
    pdf_path: Path, reviewer: str,
) -> dict[str, Any]:
    """Persist a named human approval in the review artifact after PDF binding."""
    payload = json.loads(review_path.read_text(encoding="utf-8"))
    for table in payload.get("tables", []):
        if (table.get("guide_no"), table.get("page"), table.get("table_index")) != (guide_no, page, table_index):
            continue
        for cell in table.get("cells", []):
            if (cell.get("row_index"), cell.get("column_index")) == (row_index, column_index):
                approved = approve_cell(table, cell, pdf_path=pdf_path, reviewer=reviewer)
                save_table_review_json(review_path, payload["tables"])
                return approved
    raise ValueError("Table cell was not found in the review record")


def _cell_text(value: Any) -> str:
    """Keep extracted text visible while making empty cells JSON-friendly."""
    return "" if value is None else str(value).strip()


def extract_table_candidates(item: dict[str, str], pdf_path: Path) -> list[dict[str, Any]]:
    """Extract PyMuPDF-detected tables with page and geometry provenance.

    ``find_tables`` is only a candidate detector: every emitted record is marked
    ``needs_review`` and carries no verified values.
    """
    candidates: list[dict[str, Any]] = []
    with pymupdf.open(pdf_path) as pdf:
        for page_number, page in enumerate(pdf, start=1):
            finder = page.find_tables()
            for table_number, table in enumerate(finder.tables, start=1):
                rows = [[_cell_text(cell) for cell in row] for row in table.extract()]
                columns = max((len(row) for row in rows), default=0)
                cells = list(table.cells)
                cell_checks = []
                for row_index, row in enumerate(rows):
                    checked_row = []
                    for column_index, value in enumerate(row):
                        position = row_index * columns + column_index
                        bbox = cells[position] if position < len(cells) else None
                        if bbox is None:
                            checked_row.append({"raw_text": value, "bbox": None, "text_layer_check": "no_cell_bbox"})
                            continue
                        text_in_cell = _cell_text(page.get_text("text", clip=pymupdf.Rect(bbox)))
                        expected = "".join(value.split())
                        observed = "".join(text_in_cell.split())
                        checked_row.append({
                            "raw_text": value,
                            "bbox": [round(coordinate, 2) for coordinate in bbox],
                            "text_layer_check": "matched" if expected and expected in observed else "mismatch",
                        })
                    cell_checks.append(checked_row)
                candidates.append({
                    "guide_no": item["techGdlnNo"],
                    "title": item["techGdlnNm"],
                    "source_url": item["fileDownloadUrl"],
                    "pdf_sha256": pdf_sha256(pdf_path),
                    "page": page_number,
                    "table_index": table_number,
                    "table_bbox": [round(value, 2) for value in table.bbox],
                    "detector": "pymupdf.find_tables",
                    "raw_rows": rows,
                    "cell_checks": cell_checks,
                    "cells": _cell_records(rows, cell_checks),
                    "image_check": "not_run",
                    "verification_status": STATUS_NEEDS_REVIEW,
                })
    return candidates


def render_table_review_images(pdf_path: Path, candidates: list[dict[str, Any]], output_dir: Path) -> None:
    """Render exact table regions for side-by-side human comparison.

    Rendering and text-layer checks are evidence for a reviewer, not automatic
    verification.  The output image digest detects accidental asset replacement.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(pdf_path) as pdf:
        for candidate in candidates:
            page = pdf[candidate["page"] - 1]
            image = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=pymupdf.Rect(candidate["table_bbox"])).tobytes("png")
            name = f"{candidate['guide_no']}.p{candidate['page']}.t{candidate['table_index']}.png"
            target = output_dir / name
            target.write_bytes(image)
            candidate["image_path"] = name
            candidate["image_sha256"] = hashlib.sha256(image).hexdigest()
            candidate["image_check"] = "crop_rendered_not_compared"


def save_table_review_json(path: Path, candidates: list[dict[str, Any]]) -> None:
    """Atomically save candidates; this intentionally does not alter Chroma."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema_version": 2, "verification_status": STATUS_NEEDS_REVIEW, "tables": candidates}
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def review_markdown(candidates: list[dict[str, Any]]) -> str:
    """Render a readable, explicitly unverified companion view of JSON data."""
    blocks = ["# PDF 표 후보 검토", "", "> 모든 셀은 PDF 원본 이미지와 대조 전 `needs_review`입니다.", ""]
    for candidate in candidates:
        blocks.extend([
            f"## {candidate['guide_no']} — {candidate['title']}",
            f"- 원문: {candidate['source_url']}",
            f"- 페이지: {candidate['page']}, 표: {candidate['table_index']}, 영역: {candidate['table_bbox']}",
            f"- 탐지: {candidate['detector']}; 이미지 대조: {candidate['image_check']}; 상태: `{candidate['verification_status']}`",
            "",
        ])
        blocks.extend(_markdown_table(candidate["raw_rows"]))
        blocks.append("")
    return "\n".join(blocks)


def _markdown_table(rows: list[list[str]]) -> list[str]:
    """A GitHub-flavoured Markdown table; the first detected row is the header."""
    if not rows:
        return []
    width = max(len(row) for row in rows)

    def line(row: list[str]) -> str:
        cells = [" ".join(cell.split()).replace("|", "\\|") for cell in row] + [""] * (width - len(row))
        return "| " + " | ".join(cells) + " |"

    return [line(rows[0]), "|" + "---|" * width] + [line(row) for row in rows[1:]]


def save_review_markdown(path: Path, candidates: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(review_markdown(candidates), encoding="utf-8")
