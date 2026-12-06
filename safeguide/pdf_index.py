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


def chunk_pdf(path: Path, *, chunk_size: int = 1200, overlap: int = 200) -> list[tuple[int, int, str]]:
    if chunk_size < 50 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("chunk_size must be >= 50 and overlap must be in [0, chunk_size)")
    chunks: list[tuple[int, int, str]] = []
    with pymupdf.open(path) as pdf:
        for page_number, page in enumerate(pdf, start=1):
            text = " ".join(page_text(page).split())
            if not text:
                continue
            start = 0
            chunk_number = 1
            while start < len(text):
                end = min(start + chunk_size, len(text))
                chunks.append((page_number, chunk_number, text[start:end]))
                if end == len(text):
                    break
                start = end - overlap
                chunk_number += 1
    return chunks


def structured_chunks(path: Path, *, title: str = "") -> list[tuple[str, int, int, str]]:
    """``(kind, page, index, text)`` for verified tables and substance cards."""
    prefix = f"{title} · " if title else ""
    chunks: list[tuple[str, int, int, str]] = []
    with pymupdf.open(path) as pdf:
        for page_number, page in enumerate(pdf, start=1):
            for table in table_blocks(page):
                chunks.append(("table", page_number, table["table_index"], f"{prefix}{table_chunk_text(page_number, table)}"))
            card = {label: field["value"] for label, field in read_substance_card(page).items() if field["verified"]}
            if {"분자식", "화학식"} <= card.keys():
                lines = [f"{prefix}[PDF {page_number}쪽 물질 정보]"] + [f"{label}: {value}" for label, value in card.items()]
                chunks.append(("card", page_number, 1, "\n".join(lines)))
    return chunks


def index_pdf(item: dict[str, str], path: Path, *, chroma_dir: Path | None = None, chunk_size: int = 1200, overlap: int = 200) -> int:
    chunks = chunk_pdf(path, chunk_size=chunk_size, overlap=overlap)
    if not chunks:
        raise ValueError("PDF has no extractable text; OCR or manual review is required")
    _, collection = open_collections(chroma_dir)
    guide_no = item["techGdlnNo"]
    marks = {"text": "c", "table": "t", "card": "k"}
    records = [("text", page, part, text) for page, part, text in chunks] + structured_chunks(path, title=item["techGdlnNm"])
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
