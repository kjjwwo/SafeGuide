"""Deterministic Korean-friendly local vectors in separate Chroma collections."""

from __future__ import annotations

import hashlib
import math
import os
import re
from pathlib import Path

import chromadb

from .metadata import ROOT, load_metadata, metadata_path

DIMENSIONS = 384
EMBEDDING_VERSION = "char-ngrams-blake2b-384-v1"


def chroma_path() -> Path:
    return ROOT / os.getenv("SAFEGUIDE_CHROMA_DIR", "data/chroma")


def embedding(text: str) -> list[float]:
    """Signed feature hashing of character bi/trigrams; same function for documents and queries."""
    clean = re.sub(r"\s+", " ", text.casefold()).strip()
    vector = [0.0] * DIMENSIONS
    for token in re.findall(r"[가-힣a-z0-9]+", clean):
        grams = [token] if len(token) == 1 else [token[i : i + width] for width in (2, 3) for i in range(len(token) - width + 1)]
        for gram in grams:
            digest = hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest()
            value = int.from_bytes(digest)
            vector[value % DIMENSIONS] += 1.0 if value & (1 << 63) else -1.0
    length = math.sqrt(sum(value * value for value in vector))
    return [value / length for value in vector] if length else vector


def index_text(item: dict[str, str]) -> str:
    return "\n".join((f"KOSHA GUIDE 제목: {item['techGdlnNm']}", f"규정번호: {item['techGdlnNo']}", f"고시일: {item['techGdlnOfancYmd']}", f"원문 URL: {item['fileDownloadUrl']}"))


# Vectors are buffered and the HNSW index is written to disk every 1,000 adds.
# A threshold above the collection size (the earlier 100,000) never persists the
# index, so every process rebuilt it from the SQLite log on its first search
# (about 16 s per collection at 26,000 chunks).  With 1,000 the full catalogue
# (1,039 guides, 26,349 chunks) was rebuilt on Windows with Chroma 1.5.9 without
# a compaction error, and the first search takes under a second.
HNSW_BATCHING = {"batch_size": 1_000, "sync_threshold": 1_000}


def _ensure_hnsw_batching(collection) -> None:
    """Write the HNSW batching settings only when they differ.

    open_collections() runs on every search, so an unconditional modify() made
    each read a SQLite write and could fail with "database is locked" while
    another client on the same path was still writing.
    """
    if any(_stored_hnsw(collection).get(key) != value for key, value in HNSW_BATCHING.items()):
        collection.modify(configuration={"hnsw": dict(HNSW_BATCHING)})


def _stored_hnsw(collection) -> dict:
    # Chroma 1.x keeps batch_size in the collection schema; collection.configuration
    # omits it.  Any shape we cannot read counts as "differs", which only costs a write.
    try:
        schema = collection.schema.serialize_to_json()
        return schema["keys"]["#embedding"]["float_list"]["vector_index"]["config"]["hnsw"] or {}
    except (AttributeError, KeyError, TypeError):
        return {}


def open_collections(path: Path | None = None):
    client = chromadb.PersistentClient(path=str(path or chroma_path()))
    configuration = {"hnsw": {"space": "cosine", **HNSW_BATCHING}}
    metadata = client.get_or_create_collection("metadata", configuration=configuration, metadata={"hnsw:space": "cosine", "embedding_version": EMBEDDING_VERSION})
    documents = client.get_or_create_collection("documents", configuration=configuration, metadata={"hnsw:space": "cosine", "embedding_version": EMBEDDING_VERSION})
    for collection in (metadata, documents):
        _ensure_hnsw_batching(collection)
    if metadata.metadata.get("embedding_version") != EMBEDDING_VERSION:
        raise ValueError("metadata collection uses another embedding version")
    return metadata, documents


def index_metadata(metadata_file: Path | None = None, chroma_dir: Path | None = None) -> int:
    records, _, _ = load_metadata(metadata_file or metadata_path())
    collection, _ = open_collections(chroma_dir)
    expected_ids = {item["techGdlnNo"] for item in records}
    for offset in range(0, len(records), 100):
        batch = records[offset : offset + 100]
        texts = [index_text(item) for item in batch]
        collection.upsert(
            ids=[item["techGdlnNo"] for item in batch],
            documents=texts,
            embeddings=[embedding(text) for text in texts],
            metadatas=[{
                "title": item["techGdlnNm"],
                "guide_no": item["techGdlnNo"],
                "published_at": item["techGdlnOfancYmd"],
                "source_url": item["fileDownloadUrl"],
                "source_type": "metadata",
            } for item in batch],
        )
    existing = collection.get(include=[])["ids"]
    stale = [identifier for identifier in existing if identifier not in expected_ids]
    if stale:
        collection.delete(ids=stale)
    return collection.count()


def search_metadata(query: str, *, chroma_dir: Path | None = None, limit: int = 5) -> list[dict]:
    collection, _ = open_collections(chroma_dir)
    if not query.strip() or collection.count() == 0:
        return []
    results = collection.query(query_embeddings=[embedding(query)], n_results=min(limit, collection.count()), include=["documents", "metadatas", "distances"])
    return [
        {"id": identifier, "text": document, "metadata": metadata, "distance": distance}
        for identifier, document, metadata, distance in zip(results["ids"][0], results["documents"][0], results["metadatas"][0], results["distances"][0])
    ]
