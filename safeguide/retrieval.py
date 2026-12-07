"""Evidence retrieval: character-hash search, semantic search and their rank fusion."""

from __future__ import annotations

import hashlib
from pathlib import Path

from .index import embedding, open_collections
from .semantic_index import embed_texts, normalized_sha256, open_semantic_collection


def _query_collection(collection, vector: list[float], *, limit: int, guide_no: str | None) -> list[dict]:
    if collection.count() == 0:
        return []
    options = {"where": {"guide_no": guide_no}} if guide_no else {}
    result = collection.query(
        query_embeddings=[vector],
        n_results=min(limit, collection.count()),
        include=["documents", "metadatas", "distances"],
        **options,
    )
    return [
        {"id": identifier, "text": document, "metadata": metadata, "distance": float(distance)}
        for identifier, document, metadata, distance in zip(
            result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0]
        )
    ]


def _unique(hits: list[dict]) -> list[dict]:
    seen_ids: set[str] = set()
    seen_text: set[str] = set()
    unique: list[dict] = []
    for hit in sorted(hits, key=lambda value: value["distance"]):
        digest = hashlib.sha256(" ".join(hit["text"].split()).encode("utf-8")).hexdigest()
        if hit["id"] in seen_ids or digest in seen_text:
            continue
        seen_ids.add(hit["id"])
        seen_text.add(digest)
        unique.append(hit)
    return unique


def retrieve_evidence(
    query: str,
    *,
    top_k: int = 5,
    guide_no: str | None = None,
    chroma_dir: Path | None = None,
    semantic_embedder=None,
) -> list[dict]:
    """Search one guide (or all metadata) with the character-hash index.

    For a selected guide whose chunks are also in the semantic index, the two
    rank lists are fused (RRF) as in the all-guide path.  Without an embedding
    key, or when the embedding call fails, the character search is used alone,
    so the selected-guide flow never depends on an external embedding API.
    """
    if not query.strip():
        raise ValueError("A nonempty question is required")
    if not 1 <= top_k <= 20:
        raise ValueError("top_k must be between 1 and 20")
    metadata_collection, document_collection = open_collections(chroma_dir)
    vector = embedding(query)
    fetch_size = top_k * 3
    document_hits = _unique(_query_collection(document_collection, vector, limit=fetch_size, guide_no=guide_no))
    metadata_hits = _unique(_query_collection(metadata_collection, vector, limit=fetch_size, guide_no=guide_no))
    if guide_no and document_hits:
        try:
            semantic_hits = _semantic_hits(query, documents=document_collection, limit=fetch_size, guide_no=guide_no, chroma_dir=chroma_dir, embedder=semantic_embedder)
        except Exception:
            semantic_hits = []  # missing key or provider error: character search alone
        if semantic_hits:
            for hit in document_hits:
                hit["search_source"] = "character"
            document_hits = _fuse([(document_hits, 1.0), (semantic_hits, 1.5)])

    # ``top_k`` is the PDF-evidence budget.  Preserve one independently
    # retrieved metadata record as discovery provenance even when top_k=1;
    # answer.py still excludes metadata from factual answer sources.
    chosen = document_hits[:top_k]
    if metadata_hits:
        chosen.append(metadata_hits[0])
    return chosen if document_hits and document_hits[0].get("retrieval_mode") == "rank_fusion" else _unique(chosen)


def _ranked_semantic(collection, vector: list[float], *, limit: int, guide_no: str | None = None) -> list[dict]:
    if collection.count() == 0:
        return []
    options = {"where": {"guide_no": guide_no}} if guide_no else {}
    result = collection.query(
        query_embeddings=[vector],
        n_results=min(limit, collection.count()),
        include=["documents", "metadatas", "distances"],
        **options,
    )
    return [{
        "id": identifier,
        "text": text,
        "metadata": metadata,
        "distance": float(distance),
        "search_source": "semantic",
    } for identifier, text, metadata, distance in zip(
        result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0]
    )]


def _current_semantic_hits(hits: list[dict], documents) -> list[dict]:
    """Exclude vectors whose source chunk or provenance changed after indexing."""
    if not hits:
        return []
    source_ids = list({hit["metadata"].get("source_chunk_id") for hit in hits if hit["metadata"].get("source_chunk_id")})
    if not source_ids:
        return []
    rows = documents.get(ids=source_ids, include=["documents", "metadatas"])
    sources = {identifier: (text, metadata) for identifier, text, metadata in zip(rows["ids"], rows["documents"], rows["metadatas"])}
    current: list[dict] = []
    for hit in hits:
        source = sources.get(hit["metadata"].get("source_chunk_id"))
        if source is None:
            continue
        text, metadata = source
        if not text or normalized_sha256(text) != normalized_sha256(hit["text"]):
            continue
        if any(metadata.get(key) != hit["metadata"].get(key) for key in ("guide_no", "title", "source_url", "page", "source_type", "table_candidate")):
            continue
        current.append(hit)
    return current


def _semantic_hits(query: str, *, documents, limit: int, guide_no: str | None, chroma_dir: Path | None, embedder=None, require_index: bool = False) -> list[dict]:
    """Semantic hits that still match their source chunk; [] if none are indexed."""
    semantic = open_semantic_collection(chroma_dir)
    if semantic.count() == 0:
        if require_index:
            raise RuntimeError("semantic index is not ready")
        return []
    if guide_no and not semantic.get(where={"guide_no": guide_no}, limit=1)["ids"]:
        return []  # this guide was never embedded: no API call
    vectors = (embedder or embed_texts)([query])
    if len(vectors) != 1:
        raise ValueError("query embedding response is invalid")
    expected_dimension = (semantic.metadata or {}).get("dimension")
    if expected_dimension is not None and len(vectors[0]) != expected_dimension:
        raise ValueError("query embedding dimension does not match semantic index")
    return _current_semantic_hits(_ranked_semantic(semantic, vectors[0], limit=limit, guide_no=guide_no), documents)


def _fuse(ranked_lists: list[tuple[list[dict], float]]) -> list[dict]:
    """Reciprocal-rank fusion: uses rank only, never the incompatible distances.

    The character hash is kept as recall support, while trained semantic
    retrieval gets a modest rank-only priority through its weight.
    """
    fused: dict[str, dict] = {}
    for hits, weight in ranked_lists:
        for rank, hit in enumerate(hits, start=1):
            source_id = hit["metadata"].get("source_chunk_id", hit["id"])
            candidate = fused.setdefault(source_id, {**hit, "id": source_id, "rrf_score": 0.0, "retrieval_mode": "rank_fusion", "search_sources": []})
            candidate["rrf_score"] += weight / (60 + rank)
            candidate["search_sources"].append(hit["search_source"])
    return sorted(fused.values(), key=lambda value: value["rrf_score"], reverse=True)


def retrieve_all_guides_evidence(
    query: str,
    *,
    top_k: int = 8,
    chroma_dir: Path | None = None,
    semantic_embedder=None,
) -> list[dict]:
    """Fuse independent rank lists; never compare hash and semantic distances.

    Per-guide limits make a long guide's adjacent chunks unable to exhaust the
    answer context.  Returned records retain the original PDF provenance.
    """
    if not query.strip():
        raise ValueError("A nonempty question is required")
    if not 2 <= top_k <= 20:
        raise ValueError("top_k must be between 2 and 20 for all-guide search")
    _, documents = open_collections(chroma_dir)
    character = _query_collection(documents, embedding(query), limit=top_k * 5, guide_no=None)
    for hit in character:
        hit["search_source"] = "character"
    semantic_hits = _semantic_hits(query, documents=documents, limit=top_k * 5, guide_no=None, chroma_dir=chroma_dir, embedder=semantic_embedder, require_index=True)
    by_guide: dict[str, int] = {}
    selected: list[dict] = []
    for hit in _fuse([(character, 1.0), (semantic_hits, 1.5)]):
        metadata = hit["metadata"]
        if metadata.get("source_type") != "document" or metadata.get("table_candidate"):
            continue
        guide_no = str(metadata.get("guide_no", ""))
        if by_guide.get(guide_no, 0) >= 2:
            continue
        # Remove exact duplicate text while retaining two genuinely different
        # pages from one guide when they are the only relevant evidence.
        if any(normalized == " ".join(hit["text"].split()) for normalized in (" ".join(value["text"].split()) for value in selected)):
            continue
        by_guide[guide_no] = by_guide.get(guide_no, 0) + 1
        selected.append(hit)
        if len(selected) == top_k:
            break
    return selected
