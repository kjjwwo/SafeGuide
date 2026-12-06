"""Answer a narrow class of PDF table questions after image/text agreement."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf

from .documents import download_pdf
from .metadata import ROOT
from .pdf_text import read_substance_card
from .table_pipeline import STATUS_VERIFIED, pdf_sha256

MANUAL_REVIEW = "표의 값을 PDF 텍스트와 화면에서 함께 확인하지 못했습니다. 원문 페이지를 직접 확인해 주세요."
FORMULA_LINE = re.compile(
    r"분자식\s*:\s*(?P<molecular>[A-Z][A-Za-z0-9]*)\s+"
    r"화학식\s*:\s*(?P<chemical>[A-Z][A-Za-z0-9]*(?:\s*,\s*[A-Z][A-Za-z0-9]*)*)\s+"
    r"(?:분자량|CAS\s*No\.?|$)"
)


def is_formula_question(question: str) -> bool:
    return "분자식" in question or "화학식" in question


# "표" must start a word: 대표·발표·표시·표준 are not table references.
TABLE_HINT = re.compile(r"(?<![가-힣])표(?:\s*\d|의|에|에서)?(?![가-힣])|한도|기준|단위|농도|수치|값")


def is_table_question(question: str) -> bool:
    """Questions that may name a cell of a human-reviewed table."""
    return is_formula_question(question) or bool(TABLE_HINT.search(question))


def _review_path(item: dict[str, str], review_dir: Path | None) -> Path:
    return (review_dir or ROOT / "data" / "table_reviews") / f"{item['techGdlnNo']}.tables.json"


def has_table_review(item: dict[str, str], *, review_dir: Path | None = None) -> bool:
    return _review_path(item, review_dir).exists()


def _withhold(reason: str, *, page: int | None = None, table_index: int | None = None) -> dict:
    result = {"answer": MANUAL_REVIEW, "citations": [], "status": "needs_manual_review", "retrieved_count": 0, "usable_pdf_count": 0, "table_review_reason": reason, "withhold_reason": f"table_{reason}"}
    if page is not None:
        result["preview_page"] = page
    if table_index is not None:
        result["table_index"] = table_index
    return result


def answer_verified_table_cell(
    item: dict[str, str], *, row_header: str, column_header: str, review_dir: Path | None = None, pdf_path: Path | None = None,
) -> dict:
    """Answer only an explicitly human-approved current-PDF table cell."""
    path = _review_path(item, review_dir)
    if not path.exists():
        return _withhold("no_table_review")
    try:
        review = json.loads(path.read_text(encoding="utf-8"))
        current_pdf = pdf_path or download_pdf(item)
        digest = pdf_sha256(current_pdf)
    except Exception:
        return _withhold("review_or_pdf_unavailable")
    matches = []
    for table in review.get("tables", []):
        if table.get("guide_no") != item["techGdlnNo"] or table.get("source_url") != item["fileDownloadUrl"]:
            continue
        if table.get("pdf_sha256") != digest:
            continue
        for cell in table.get("cells", []):
            if cell.get("row_header") == row_header and cell.get("column_header") == column_header:
                matches.append((table, cell))
    if len(matches) != 1:
        page = matches[0][0].get("page") if matches else None
        return _withhold("ambiguous_or_missing_row_column", page=page)
    table, cell = matches[0]
    if cell.get("verification_status") != STATUS_VERIFIED or cell.get("reviewed_pdf_sha256") != digest:
        return _withhold("cell_not_human_approved", page=table.get("page"), table_index=table.get("table_index"))
    value = cell.get("value", "")
    unit = cell.get("unit", "")
    if not value or not cell.get("row_header") or not cell.get("column_header"):
        return _withhold("incomplete_cell_identity", page=table.get("page"), table_index=table.get("table_index"))
    rendered = f"{row_header} · {column_header}: {value}{(' ' + unit) if unit else ''} [1]."
    return {
        "answer": rendered,
        "citations": [{"number": 1, "guide_no": item["techGdlnNo"], "title": item["techGdlnNm"], "url": item["fileDownloadUrl"], "page": table["page"]}],
        "status": "answered", "retrieved_count": 1, "usable_pdf_count": 1,
        "table_location": {"page": table["page"], "table_index": table["table_index"], "table_bbox": table.get("table_bbox"), "cell_bbox": cell.get("bbox"), "row_index": cell["row_index"], "column_index": cell["column_index"], "row_header": row_header, "column_header": column_header, "value": value, "unit": unit, "verification_status": STATUS_VERIFIED},
        "preview_page": table["page"],
    }


def answer_table_question(question: str, item: dict[str, str], *, review_dir: Path | None = None, pdf_path: Path | None = None) -> dict:
    """Select exactly one approved row/column named in the user's question."""
    path = _review_path(item, review_dir)
    if not path.exists():
        return _withhold("no_table_review")
    try:
        review = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return _withhold("review_unreadable")
    candidates = []
    for table in review.get("tables", []):
        for cell in table.get("cells", []):
            if cell.get("row_header") and cell.get("column_header") and cell["row_header"] in question and cell["column_header"] in question:
                candidates.append((cell["row_header"], cell["column_header"]))
    candidates = list(dict.fromkeys(candidates))
    if not candidates:
        return _withhold("no_matching_cell")
    if len(candidates) > 1:
        return _withhold("ambiguous_row_or_column")
    return answer_verified_table_cell(item, row_header=candidates[0][0], column_header=candidates[0][1], review_dir=review_dir, pdf_path=pdf_path)


def _extract_formula_evidence(item: dict[str, str]) -> tuple[int, str, str] | None:
    """First substance card whose 분자식 and 화학식 both pass the two-reading check."""
    path = download_pdf(item)
    with pymupdf.open(path) as pdf:
        for page_number, page in enumerate(pdf, start=1):
            card = read_substance_card(page)
            molecular, chemical = card.get("분자식"), card.get("화학식")
            if molecular and chemical and molecular["verified"] and chemical["verified"]:
                return page_number, molecular["value"], chemical["value"]
    return None


def answer_formula_question(question: str, item: dict[str, str]) -> dict:
    """Answer 분자식/화학식 from the PDF text layer only; no OCR or LLM call.

    Values are read twice, by label geometry and by reading order, and used only
    when both agree.  Sub/superscripts come from span size and baseline.
    """
    if not is_formula_question(question):
        raise ValueError("Not a formula question")
    try:
        evidence = _extract_formula_evidence(item)
    except Exception:
        evidence = None
    if evidence is None:
        return {"answer": MANUAL_REVIEW, "citations": [], "status": "needs_manual_review", "withhold_reason": "formula_card_unverified", "retrieved_count": 0, "usable_pdf_count": 0}
    page, molecular, chemical = evidence
    facts = []
    if "분자식" in question:
        facts.append(f"분자식은 {molecular}입니다")
    if "화학식" in question:
        facts.append(f"화학식 항목에는 {', '.join(part.strip() for part in chemical.split(','))}가 표시되어 있습니다")
    return {
        "answer": ". ".join(facts) + " [1]. PDF 물질 정보 표의 값을 위치 기준과 읽기 순서 기준으로 각각 읽어 일치를 확인했습니다.",
        "citations": [{"number": 1, "guide_no": item["techGdlnNo"], "title": item["techGdlnNm"], "url": item["fileDownloadUrl"], "page": page}],
        "status": "answered",
        "retrieved_count": 1,
        "usable_pdf_count": 1,
        "preview_page": page,
    }
