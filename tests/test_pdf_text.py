from pathlib import Path

import pymupdf
import pytest

from safeguide.pdf_index import index_pdf, structured_chunks
from safeguide.pdf_text import page_text, parse_substance_card, plain, read_substance_card, table_blocks, table_chunk_text

ROOT = Path(__file__).resolve().parents[1]


def _page():
    pdf = pymupdf.open()
    return pdf, pdf.new_page()


def _write(page, point, text, size=10):
    page.insert_text(point, text, fontsize=size, fontname="korea")


def test_subscript_and_superscript_are_rebuilt_from_span_geometry():
    pdf, page = _page()
    # KOSHA PDFs print scripts at about 62% of body size (6.2pt vs 10pt).
    page.insert_htmlbox(pymupdf.Rect(50, 80, 400, 140), "Cu<sub>2</sub>O and mg/m<sup>3</sup>", css="* {font-size: 10pt} sub, sup {font-size: 6pt}")
    text = page_text(page)
    assert text == "Cu₂O and mg/m³"
    assert plain(text) == "Cu2O and mg/m3"


def test_same_size_digits_are_not_scripted():
    pdf, page = _page()
    _write(page, (50, 100), "Cu2O 30cm")
    assert page_text(page) == "Cu2O 30cm"


def test_substance_card_needs_both_readings_to_agree():
    pdf, page = _page()
    for x, text in ((50, "분자식:"), (110, "Cu"), (180, "화학식:"), (240, "CuO"), (300, "분자량: 63.54")):
        _write(page, (x, 100), text)
    card = read_substance_card(page)
    assert {label: (field["value"], field["verified"]) for label, field in card.items()} == {
        "분자식": ("Cu", True), "화학식": ("CuO", True), "분자량": ("63.54", True),
    }


def test_text_order_parse_stops_at_the_next_label():
    card = parse_substance_card("분자식: Al 화학식: Al 분자량: 26.98 CAS No.: 7429-90-5 노출기준 10")
    assert card == {"분자식": "Al", "화학식": "Al", "분자량": "26.98", "CAS No.": "7429-90-5"}


def _grid_pdf(path):
    pdf, page = _page()
    rows = [("노출시간", "소음수준"), ("8", "85"), ("4", "90")]
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            rect = pymupdf.Rect(50 + c * 120, 100 + r * 24, 170 + c * 120, 124 + r * 24)
            page.draw_rect(rect)
            _write(page, (rect.x0 + 6, rect.y1 - 8), value)
    pdf.save(path)


def test_verified_grid_becomes_header_labelled_rows(tmp_path):
    path = tmp_path / "grid.pdf"
    _grid_pdf(path)
    with pymupdf.open(path) as pdf:
        tables = table_blocks(pdf[0])
    assert len(tables) == 1
    assert table_chunk_text(1, tables[0]).splitlines()[1:] == ["노출시간: 8 · 소음수준: 85", "노출시간: 4 · 소음수준: 90"]


def test_table_chunks_are_indexed_with_their_own_ids(tmp_path):
    path = tmp_path / "grid.pdf"
    _grid_pdf(path)
    guide = {"techGdlnNm": "소음 지침", "techGdlnNo": "H-1-2020", "techGdlnOfancYmd": "2020-01-01", "fileDownloadUrl": "https://portal.kosha.or.kr/f"}
    index_pdf(guide, path, chroma_dir=tmp_path / "db")
    from safeguide.index import open_collections

    _, documents = open_collections(tmp_path / "db")
    record = documents.get(ids=["H-1-2020:p1:t1"], include=["documents", "metadatas"])
    assert record["metadatas"][0]["content_type"] == "table"
    assert "노출시간: 8 · 소음수준: 85" in record["documents"][0]


def _cached(guide_no):
    found = list((ROOT / "data" / "pdfs").glob(f"{guide_no}-*.pdf"))
    if not found:
        pytest.skip(f"cached KOSHA PDF {guide_no} is not available")
    return found[0]


def test_real_copper_card_reads_subscripted_formula_without_llm():
    with pymupdf.open(_cached("A-1-2018")) as pdf:
        card = read_substance_card(pdf[8])
    assert (card["화학식"]["value"], card["화학식"]["verified"]) == ("Cu,CuO,Cu₂O", True)
    assert (card["분자량"]["value"], card["CAS No."]["value"]) == ("63.54", "7440-50-8")
    # The two-column reading order runs past 용해도: it must not be verified.
    assert card["용해도"]["verified"] is False


def test_real_noise_table_rows_keep_column_identity():
    chunks = [text for kind, page, _, text in structured_chunks(_cached("H-160-2014")) if kind == "table" and page == 4]
    assert chunks and "소음수준(dBA): 85" in chunks[0] and "8 · 소음수준(dBA): 85" in chunks[0]


def _glyphs(page, x, y, text, *, advance=10.0, word_gap=0.0, size=10):
    """Place glyphs one by one, like KOSHA PDFs that store no space characters."""
    for char in text:
        if char == " ":
            x += word_gap
            continue
        _write(page, (x, y), char, size=size)
        x += advance


def test_word_spaces_are_restored_from_glyph_gaps():
    pdf, page = _page()
    _glyphs(page, 50, 100, "신장손상이 있으나 정상", word_gap=6)
    assert page_text(page) == "신장손상이 있으나 정상"


def test_evenly_letter_spaced_heading_gets_no_spaces():
    pdf, page = _page()
    _glyphs(page, 50, 100, "평가기준", advance=16)
    assert page_text(page) == "평가기준"


def _merged_pdf(path):
    pdf, page = _page()
    # Row label "구분" spans two rows; every row must still carry it.
    page.draw_rect(pymupdf.Rect(50, 100, 170, 124))
    page.draw_rect(pymupdf.Rect(170, 100, 290, 124))
    page.draw_rect(pymupdf.Rect(50, 124, 170, 172))
    for top, value in ((124, "85"), (148, "90")):
        page.draw_rect(pymupdf.Rect(170, top, 290, top + 24))
        _write(page, (176, top + 16), value)
    _write(page, (56, 116), "구분")
    _write(page, (176, 116), "소음수준")
    _write(page, (56, 152), "작업장")
    pdf.save(path)


def test_merged_cells_label_every_row(tmp_path):
    path = tmp_path / "merged.pdf"
    _merged_pdf(path)
    with pymupdf.open(path) as pdf:
        tables = table_blocks(pdf[0])
    assert len(tables) == 1
    assert table_chunk_text(1, tables[0]).splitlines()[1:] == ["구분: 작업장 · 소음수준: 85", "구분: 작업장 · 소음수준: 90"]


def test_side_by_side_cells_are_read_one_cell_at_a_time(tmp_path):
    path = tmp_path / "columns.pdf"
    pdf, page = _page()
    for x, lines in ((50, ("왼쪽 첫째", "왼쪽 둘째")), (250, ("오른쪽 첫째", "오른쪽 둘째"))):
        page.draw_rect(pymupdf.Rect(x, 100, x + 200, 124))
        page.draw_rect(pymupdf.Rect(x, 124, x + 200, 180))
        _write(page, (x + 6, 116), "제목" + ("A" if x == 50 else "B"))
        for offset, line in enumerate(lines):
            _write(page, (x + 6, 144 + offset * 20), line)
    pdf.save(path)
    with pymupdf.open(path) as pdf:
        page = pdf[0]
        text = page_text(page, tables=page.find_tables().tables)
    assert text.index("왼쪽 둘째") < text.index("오른쪽 첫째")


def test_real_two_column_overview_keeps_sections_apart():
    chunks = [text for kind, page, _, text in structured_chunks(_cached("A-43-2018")) if kind == "table" and page == 9]
    assert chunks
    first, second = chunks[0].splitlines()[1:3]
    assert first.startswith("시료채취 개요: ") and " · 분석 개요: " in first
    assert second.startswith("방해작용 및 조치: ") and " · 정확도 및 정밀도: " in second


def test_real_risk_matrix_keeps_row_and_column_labels():
    chunks = [text for kind, page, index, text in structured_chunks(_cached("H-188-2021")) if kind == "table" and page == 7 and index == 2]
    assert chunks
    row = next(line for line in chunks[0].splitlines() if "45~59" in line)
    assert "45~59 경미한 저하" in row and "30~300 중등 증가: 고위험" in row
