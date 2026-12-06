import json
import hashlib

import pymupdf

from safeguide import table_qa


ITEM = {
    "techGdlnNo": "A-1-2018",
    "techGdlnNm": "구리에 대한 작업환경측정,분석 기술지침",
    "fileDownloadUrl": "https://portal.kosha.or.kr/openapi/v1/file/down/example/3",
}


def test_formula_answer_requires_pdf_text_and_visual_agreement(monkeypatch):
    monkeypatch.setattr(table_qa, "_extract_formula_evidence", lambda item: (9, "Cu", "Cu,CuO,Cu2O", b"image"))

    class Model:
        def __init__(self, chemical):
            self.chemical = chemical

        def invoke(self, messages):
            assert messages[1][1][1]["image_url"]["url"].startswith("data:image/png;base64,")
            return type("Response", (), {"content": json.dumps({"molecular_formula": "Cu", "chemical_formula": self.chemical})})()

    question = "구리의 분자식과 화학식은?"
    valid = table_qa.answer_formula_question(question, ITEM, model=Model("Cu,CuO,Cu2O"))
    assert valid["status"] == "answered"
    assert "CuO" in valid["answer"]
    assert valid["citations"][0]["page"] == 9
    assert valid["citations"][0]["url"] == ITEM["fileDownloadUrl"]

    mismatch = table_qa.answer_formula_question(question, ITEM, model=Model("CuO"))
    assert mismatch["status"] == "needs_manual_review"
    assert mismatch["citations"] == []


def test_formula_line_parses_the_local_pdf_text_shape():
    line = "분자식:  Cu       화학식:  Cu,CuO,Cu2O  분자량:  63.54"
    match = table_qa.FORMULA_LINE.search(line)
    assert match is not None
    assert (match.group("molecular"), match.group("chemical")) == ("Cu", "Cu,CuO,Cu2O")


def test_table_answer_requires_exact_approved_material_row_and_column(tmp_path):
    pdf = tmp_path / "source.pdf"
    document = pymupdf.open()
    document.new_page()
    document.save(pdf)
    document.close()
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    cell = {"row_index": 1, "column_index": 1, "row_header": "copper", "column_header": "limit", "value": "1", "unit": "mg/m3", "comparison_status": "auto_matched", "verification_status": "verified", "reviewed_pdf_sha256": digest}
    review = {"tables": [{"guide_no": ITEM["techGdlnNo"], "source_url": ITEM["fileDownloadUrl"], "pdf_sha256": digest, "page": 4, "table_index": 2, "cells": [cell]}]}
    review_dir = tmp_path / "reviews"
    review_dir.mkdir()
    (review_dir / f"{ITEM['techGdlnNo']}.tables.json").write_text(json.dumps(review), encoding="utf-8")
    answer = table_qa.answer_verified_table_cell(ITEM, row_header="copper", column_header="limit", review_dir=review_dir, pdf_path=pdf)
    assert answer["status"] == "answered"
    assert answer["table_location"]["page"] == 4
    wrong = table_qa.answer_verified_table_cell(ITEM, row_header="zinc", column_header="limit", review_dir=review_dir, pdf_path=pdf)
    assert wrong["status"] == "needs_manual_review"
    pdf.write_bytes(pdf.read_bytes() + b"changed")
    changed = table_qa.answer_verified_table_cell(ITEM, row_header="copper", column_header="limit", review_dir=review_dir, pdf_path=pdf)
    assert changed["status"] == "needs_manual_review"
