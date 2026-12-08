"""Page-aware PDF chunks in the Chroma ``documents`` collection.

Three chunk kinds share one collection and one provenance scheme:

* ``text``  – page text with sub/superscripts rebuilt (``Cu₂O``, ``mg/m³``)
* ``table`` – verified ``find_tables`` grids, one header-labelled line per row
* ``card``  – substance-card fields that two independent readings agree on
"""

from __future__ import annotations

from pathlib import Path

import pymupdf

from .index import embedding, open_collections
from .pdf_text import TEXT_EXTRACTOR, page_text, read_substance_card, table_blocks, table_chunk_text

EXTRACTION_WARNING = "PDF text extraction is unverified for tables and formulas"


def _windows(text: str, chunk_size: int, overlap: int) -> list[str]:
    windows, start = [], 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        windows.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return windows


def pdf_records(path: Path, *, title: str = "", chunk_size: int = 1200, overlap: int = 200) -> list[tuple[str, int, int, str]]:
    """``(kind, page, index, text)`` for page text windows, verified tables and substance cards.

    Tables are detected once per page and shared: page text reads them cell by
    cell, and verified ones also become header-labelled table chunks.
    """
    if chunk_size < 50 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("chunk_size must be >= 50 and overlap must be in [0, chunk_size)")
    prefix = f"{title} · " if title else ""
    texts: list[tuple[str, int, int, str]] = []
    structured: list[tuple[str, int, int, str]] = []
    with pymupdf.open(path) as pdf:
        for page_number, page in enumerate(pdf, start=1):
            tables = page.find_tables().tables
            text = " ".join(page_text(page, tables=tables).split())
            texts += [("text", page_number, part, window) for part, window in enumerate(_windows(text, chunk_size, overlap), start=1)]
            for table in table_blocks(page, tables=tables):
                structured.append(("table", page_number, table["table_index"], f"{prefix}{table_chunk_text(page_number, table)}"))
            card = {label: field["value"] for label, field in read_substance_card(page).items() if field["verified"]}
            if {"분자식", "화학식"} <= card.keys():
                lines = [f"{prefix}[PDF {page_number}쪽 물질 정보]"] + [f"{label}: {value}" for label, value in card.items()]
                structured.append(("card", page_number, 1, "\n".join(lines)))
    return texts + structured


def chunk_pdf(path: Path, *, chunk_size: int = 1200, overlap: int = 200) -> list[tuple[int, int, str]]:
    return [(page, part, text) for kind, page, part, text in pdf_records(path, chunk_size=chunk_size, overlap=overlap) if kind == "text"]


def structured_chunks(path: Path, *, title: str = "") -> list[tuple[str, int, int, str]]:
    """``(kind, page, index, text)`` for verified tables and substance cards."""
    return [record for record in pdf_records(path, title=title) if record[0] != "text"]


def index_pdf(item: dict[str, str], path: Path, *, chroma_dir: Path | None = None, chunk_size: int = 1200, overlap: int = 200) -> int:
    records = pdf_records(path, title=item["techGdlnNm"], chunk_size=chunk_size, overlap=overlap)
    if not any(kind == "text" for kind, *_ in records):
        raise ValueError("PDF has no extractable text; OCR or manual review is required")
    _, collection = open_collections(chroma_dir)
    guide_no = item["techGdlnNo"]
    marks = {"text": "c", "table": "t", "card": "k"}
    ids = [f"{guide_no}:p{page}:{marks[kind]}{part}" for kind, page, part, _ in records]
    for offset in range(0, len(records), 100):
        batch = records[offset : offset + 100]
        batch_ids = ids[offset : offset + 100]
        texts = [text for _, _, _, text in batch]
        collection.upsert(
            ids=batch_ids,
            documents=texts,
            embeddings=[embedding(text) for text in texts],
            metadatas=[{
                "guide_no": guide_no,
                "title": item["techGdlnNm"],
                "published_at": item["techGdlnOfancYmd"],
                "source_url": item["fileDownloadUrl"],
                "source_type": "document",
                "page": page,
                "chunk_index": part,
                "content_type": kind,
                "text_extractor": TEXT_EXTRACTOR,
                "extraction_warning": EXTRACTION_WARNING,
            } for kind, page, part, _ in batch],
        )
    existing = collection.get(where={"guide_no": guide_no}, include=[])["ids"]
    stale = [identifier for identifier in existing if identifier not in set(ids)]
    if stale:
        collection.delete(ids=stale)
    return len(ids)
