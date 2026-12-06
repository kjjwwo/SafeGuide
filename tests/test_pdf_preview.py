import pymupdf
import pytest

from safeguide import pdf_preview


def test_local_pdf_preview_and_download_have_matching_pages(tmp_path, monkeypatch):
    path = tmp_path / "guide.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((50, 50), "first page")
        pdf.new_page().insert_text((50, 50), "second page")
        pdf.save(path)
    monkeypatch.setattr(pdf_preview, "download_pdf", lambda item: path)

    image, pdf_bytes, total = pdf_preview.load_pdf_preview({}, page_number=2)
    assert image.startswith(b"\x89PNG")
    assert pdf_bytes.startswith(b"%PDF")
    assert total == 2
    with pytest.raises(ValueError):
        pdf_preview.load_pdf_preview({}, page_number=3)
