"""F2005: page-aware PDF text chunks in the Chroma documents collection."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from .index import embedding, open_collections

EXTRACTION_WARNING = "PDF text extraction is unverified for tables and formulas"


def chunk_pdf(path: Path, *, chunk_size: int = 1200, overlap: int = 200) -> list[tuple[int, int, str]]:
    if chunk_size < 50 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("chunk_size must be >= 50 and overlap must be in [0, chunk_size)")
    chunks: list[tuple[int, int, str]] = []
    with pymupdf.open(path) as pdf:
        for page_number, page in enumerate(pdf, start=1):
            text = " ".join(page.get_text(sort=True).split())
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


def index_pdf(item: dict[str, str], path: Path, *, chroma_dir: Path | None = None, chunk_size: int = 1200, overlap: int = 200) -> int:
    chunks = chunk_pdf(path, chunk_size=chunk_size, overlap=overlap)
    if not chunks:
        raise ValueError("PDF has no extractable text; OCR or manual review is required")
    _, collection = open_collections(chroma_dir)
    guide_no = item["techGdlnNo"]
    ids = [f"{guide_no}:p{page}:c{part}" for page, part, _ in chunks]
    for offset in range(0, len(chunks), 100):
        batch = chunks[offset : offset + 100]
        batch_ids = ids[offset : offset + 100]
        texts = [text for _, _, text in batch]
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
                "extraction_warning": EXTRACTION_WARNING,
            } for page, part, _ in batch],
        )
    existing = collection.get(where={"guide_no": guide_no}, include=[])["ids"]
    stale = [identifier for identifier in existing if identifier not in set(ids)]
    if stale:
        collection.delete(ids=stale)
    return len(ids)
