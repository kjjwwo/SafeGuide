import json
from pathlib import Path

import pymupdf

from safeguide.table_pipeline import (
    STATUS_AUTO_MATCHED,
    STATUS_NEEDS_REVIEW,
    STATUS_VERIFIED,
    _cell_records,
    approve_cell,
    approve_review_cell,
    compare_cell_with_image,
    extract_table_candidates,
    render_table_review_images,
    review_markdown,
    save_table_review_json,
)


ITEM = {
    "techGdlnNo": "A-1-2018",
    "techGdlnNm": "구리 작업환경측정 기술지침",
    "techGdlnOfancYmd": "2018-11-27",
    "fileDownloadUrl": "https://kosha.or.kr/guide.pdf",
}


def _table_pdf(path):
    document = pymupdf.open()
    page = document.new_page()
    shape = page.new_shape()
    for x in (50, 150, 250):
        shape.draw_line((x, 50), (x, 110))
    for y in (50, 80, 110):
        shape.draw_line((50, y), (250, y))
    shape.finish(color=(0, 0, 0))
    shape.commit()
    page.insert_text((60, 70), "name")
    page.insert_text((160, 70), "value")
    page.insert_text((60, 100), "copper")
    page.insert_text((160, 100), "Cu")
    document.save(path)
    document.close()


def test_table_candidates_keep_provenance_and_remain_unverified(tmp_path):
    pdf = tmp_path / "table.pdf"
    _table_pdf(pdf)
    candidates = extract_table_candidates(ITEM, pdf)
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate["page"] == 1
    assert candidate["source_url"] == ITEM["fileDownloadUrl"]
    assert candidate["raw_rows"] == [["name", "value"], ["copper", "Cu"]]
    assert candidate["verification_status"] == STATUS_NEEDS_REVIEW
    assert candidate["image_check"] == "not_run"
    assert candidate["cell_checks"][0][0]["text_layer_check"] == "matched"
    render_table_review_images(pdf, candidates, tmp_path / "images")
    assert (tmp_path / "images" / "A-1-2018.p1.t1.png").exists()
    assert candidate["image_check"] == "crop_rendered_not_compared"
    assert "needs_review" in review_markdown(candidates)


def test_table_review_json_is_not_a_verified_answer_source(tmp_path):
    output = tmp_path / "review.json"
    candidates = [{"guide_no": "A-1", "verification_status": STATUS_NEEDS_REVIEW}]
    save_table_review_json(output, candidates)
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved["verification_status"] == STATUS_NEEDS_REVIEW
    assert saved["tables"] == candidates


def test_cell_comparison_requires_matching_row_column_value_and_unit(tmp_path):
    pdf = tmp_path / "table.pdf"
    _table_pdf(pdf)
    candidate = extract_table_candidates(ITEM, pdf)[0]
    cell = candidate["cells"][0]
    assert (cell["row_header"], cell["column_header"], cell["value"], cell["unit"]) == ("copper", "value", "Cu", "")
    compare_cell_with_image(cell, {"row_header": "copper", "column_header": "value", "value": "Cu", "unit": ""})
    assert (cell["comparison_status"], cell["verification_status"]) == (STATUS_AUTO_MATCHED, STATUS_NEEDS_REVIEW)
    compare_cell_with_image(cell, {"row_header": "zinc", "column_header": "value", "value": "Cu", "unit": ""})
    assert cell["comparison_status"] == STATUS_NEEDS_REVIEW
    compare_cell_with_image(cell, {"row_header": "copper", "column_header": "value", "value": "CuO", "unit": "mg/m3"})
    assert cell["comparison_status"] == STATUS_NEEDS_REVIEW


def test_merged_or_missing_header_cells_cannot_be_auto_compared():
    assert _cell_records([["material", "limit"], ["copper"]], []) == []


def test_human_approval_is_pdf_hash_bound(tmp_path):
    pdf = tmp_path / "table.pdf"
    _table_pdf(pdf)
    candidate = extract_table_candidates(ITEM, pdf)[0]
    cell = candidate["cells"][0]
    compare_cell_with_image(cell, {"row_header": "copper", "column_header": "value", "value": "Cu", "unit": ""})
    approve_cell(candidate, cell, pdf_path=pdf, reviewer="reviewer-1")
    assert cell["verification_status"] == STATUS_VERIFIED
    pdf.write_bytes(pdf.read_bytes() + b"changed")
    import pytest
    with pytest.raises(ValueError, match="PDF changed"):
        approve_cell(candidate, cell, pdf_path=pdf, reviewer="reviewer-1")


def test_approval_is_persisted_to_review_record(tmp_path):
    pdf = tmp_path / "table.pdf"
    _table_pdf(pdf)
    candidate = extract_table_candidates(ITEM, pdf)[0]
    cell = candidate["cells"][0]
    compare_cell_with_image(cell, {"row_header": "copper", "column_header": "value", "value": "Cu", "unit": ""})
    review = tmp_path / "review.json"
    save_table_review_json(review, [candidate])
    approved = approve_review_cell(review, guide_no=ITEM["techGdlnNo"], page=1, table_index=1, row_index=1, column_index=1, pdf_path=pdf, reviewer="reviewer-1")
    assert approved["verification_status"] == STATUS_VERIFIED
    stored = json.loads(review.read_text(encoding="utf-8"))["tables"][0]["cells"][0]
    assert (stored["verification_status"], stored["reviewer"]) == (STATUS_VERIFIED, "reviewer-1")


def test_cached_kosha_pdf_page_can_be_rendered_with_existing_review_record():
    import pytest

    root = Path(__file__).resolve().parents[1]
    review_path = root / "data" / "table_reviews" / "A-1-2018.tables.json"
    pdfs = list((root / "data" / "pdfs").glob("A-1-2018-*.pdf"))
    if not review_path.exists() or not pdfs:
        pytest.skip("No cached local KOSHA PDF/review artifact is available")
    table = json.loads(review_path.read_text(encoding="utf-8"))["tables"][0]
    with pymupdf.open(pdfs[0]) as document:
        page = document[table["page"] - 1]
        assert page.get_text("text").strip()
        assert page.get_pixmap(matrix=pymupdf.Matrix(1, 1)).tobytes("png").startswith(b"\x89PNG")


def test_review_markdown_is_a_valid_markdown_table():
    from safeguide.table_pipeline import _markdown_table

    assert _markdown_table([["name", "value"], ["a|b", "1\n2"]]) == ["| name | value |", "|---|---|", "| a\|b | 1 2 |"]
