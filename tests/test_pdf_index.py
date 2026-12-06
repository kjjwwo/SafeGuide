import pymupdf
import pytest

from safeguide.index import open_collections
from safeguide.pdf_index import chunk_pdf, index_pdf


GUIDE = {"techGdlnNm": "구리 지침", "techGdlnNo": "A-1-2018", "techGdlnOfancYmd": "2018-11-27", "fileDownloadUrl": "https://portal.kosha.or.kr/file/1"}


def make_pdf(path, texts):
    pdf = pymupdf.open()
    for text in texts:
        page = pdf.new_page()
        if text:
            page.insert_text((50, 50), text)
    pdf.save(path)
    pdf.close()


def test_pdf_chunks_preserve_pages_and_overlap(tmp_path):
    path = tmp_path / "guide.pdf"
    make_pdf(path, ["alpha beta gamma delta " * 8, "second page evidence " * 6])
    chunks = chunk_pdf(path, chunk_size=60, overlap=10)
    assert {page for page, _, _ in chunks} == {1, 2}
    first_page = [text for page, _, text in chunks if page == 1]
    assert first_page[0][-10:] == first_page[1][:10]


def test_pdf_index_is_separate_and_carries_source_page(tmp_path):
    path = tmp_path / "guide.pdf"
    make_pdf(path, ["measured copper exposure evidence", "second page controls"])
    db = tmp_path / "chroma"
    assert index_pdf(GUIDE, path, chroma_dir=db, chunk_size=100, overlap=10) == 2
    metadata, documents = open_collections(db)
    assert metadata.count() == 0
    assert documents.count() == 2
    record = documents.get(ids=["A-1-2018:p2:c1"], include=["metadatas"])
    assert record["metadatas"][0]["page"] == 2
    assert record["metadatas"][0]["source_url"] == GUIDE["fileDownloadUrl"]
    assert "tables and formulas" in record["metadatas"][0]["extraction_warning"]


def test_empty_pdf_is_not_indexed(tmp_path):
    path = tmp_path / "empty.pdf"
    make_pdf(path, [""])
    with pytest.raises(ValueError, match="no extractable text"):
        index_pdf(GUIDE, path, chroma_dir=tmp_path / "chroma")


def test_reindex_removes_old_chunks_for_same_guide(tmp_path):
    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"
    db = tmp_path / "chroma"
    make_pdf(first, ["first page", "second page"])
    make_pdf(second, ["replacement page"])
    assert index_pdf(GUIDE, first, chroma_dir=db) == 2
    assert index_pdf(GUIDE, second, chroma_dir=db) == 1
    _, documents = open_collections(db)
    assert documents.get(where={"guide_no": GUIDE["techGdlnNo"]})["ids"] == ["A-1-2018:p1:c1"]
