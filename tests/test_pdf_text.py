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
