"""Render and serve locally cached KOSHA PDF pages for the Streamlit UI."""

from __future__ import annotations

import pymupdf

from .documents import download_pdf


def load_pdf_preview(item: dict[str, str], page_number: int = 1) -> tuple[bytes, bytes, int]:
    path = download_pdf(item)
    with pymupdf.open(path) as pdf:
        if not 1 <= page_number <= pdf.page_count:
            raise ValueError("PDF page is outside the document")
        image = pdf[page_number - 1].get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5)).tobytes("png")
        total_pages = pdf.page_count
    return image, path.read_bytes(), total_pages
