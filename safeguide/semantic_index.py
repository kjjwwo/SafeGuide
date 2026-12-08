"""Versioned OpenAI-compatible (OpenAI or GMS) embeddings for existing, page-aware PDF chunks.

This module deliberately never downloads PDFs or calls the KOSHA API.  It reads
the already indexed ``documents`` chunks, so provenance stays identical to the
character-hash index used by the selected-guide flow.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import chromadb
import requests

from .index import HNSW_BATCHING, _ensure_hnsw_batching, chroma_path, open_collections
from .llm import embedding_endpoint

EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_VERSION = "text-embedding-3-small-v2"
SCHEMA_VERSION = 1
COLLECTION_NAME = "semantic_documents_text_embedding_3_small_v2"


def normalized_sha256(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()


def _collection_metadata() -> dict[str, str | int]:
    return {
        "schema_version": SCHEMA_VERSION,
        # Stored label of existing indexes; OpenAI direct serves identical vectors.
        "embedding_provider": "gms-openai-compatible",
        "embedding_model": EMBEDDING_MODEL,
        "embedding_version": EMBEDDING_VERSION,
        "source_collection": "documents",
    }


def open_semantic_collection(path: Path | None = None):
    client = chromadb.PersistentClient(path=str(path or chroma_path()))
    configuration = {"hnsw": {"space": "cosine", **HNSW_BATCHING}}
    collection = client.get_or_create_collection(COLLECTION_NAME, configuration=configuration, metadata=_collection_metadata())
    _ensure_hnsw_batching(collection)
    metadata = collection.metadata or {}
    for key, expected in _collection_metadata().items():
        if metadata.get(key) != expected:
            raise ValueError("semantic collection schema or model does not match the active index")
    return collection


def semantic_index_coverage(chroma_dir: Path | None = None) -> tuple[int, int]:
    """Return indexed semantic chunks and available source PDF chunks."""
    _, documents = open_collections(chroma_dir)
    semantic = open_semantic_collection(chroma_dir)
    return semantic.count(), documents.count()


MAX_EMBEDDING_TOKENS = 8_000  # text-embedding-3-small accepts 8,191 tokens


def embedding_input(text: str) -> str:
    """Cut a chunk to the model's token limit; the stored document stays whole.

    Only one table chunk (M-1-2013 p.12, 11,806 tokens) exceeded the limit, so
    its vector covers the first 8,000 tokens and its full text is still quoted.
    """
    import tiktoken  # installed with langchain-openai

    encoding = tiktoken.get_encoding("cl100k_base")
    tokens = encoding.encode(text)
    return text if len(tokens) <= MAX_EMBEDDING_TOKENS else encoding.decode(tokens[:MAX_EMBEDDING_TOKENS])


def embed_texts(texts: list[str], *, session: requests.Session | None = None, timeout: int = 60) -> list[list[float]]:
    """Call OpenAI or GMS without logging a key, source text, or response body.

    Both serve the same ``text-embedding-3-small`` model, so vectors stay
    compatible with an index built through either endpoint.
    """
    if not texts or any(not text.strip() for text in texts):
        raise ValueError("at least one nonempty text is required")
    url, key = embedding_endpoint()
    try:
        for attempt in range(3):
            try:
                response = (session or requests).post(
                    url,
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    json={"model": EMBEDDING_MODEL, "input": texts},
                    timeout=timeout,
                )
            except (requests.Timeout, requests.ConnectionError):
                if attempt == 2:
                    raise
            else:
                if response.status_code not in {429, 500, 502, 503, 504} or attempt == 2:
                    break
            time.sleep(2 ** attempt)
        response.raise_for_status()
        payload = response.json()
        rows = payload.get("data")
        if not isinstance(rows, list) or len(rows) != len(texts):
            raise ValueError("embedding response count does not match input")
        ordered = sorted(rows, key=lambda row: row.get("index", -1) if isinstance(row, dict) else -1)
        vectors = [row.get("embedding") if isinstance(row, dict) else None for row in ordered]
        if any(not isinstance(vector, list) or not vector or any(not isinstance(value, (int, float)) for value in vector) for vector in vectors):
            raise ValueError("embedding response contains an invalid vector")
        dimensions = {len(vector) for vector in vectors}
        if len(dimensions) != 1:
            raise ValueError("embedding response has inconsistent dimensions")
        return [[float(value) for value in vector] for vector in vectors]
    except (requests.RequestException, ValueError, TypeError, KeyError):
        raise RuntimeError("embedding request failed") from None


def _load_progress(path: Path) -> dict:
    if not path.exists():
        return {
            "schema_version": SCHEMA_VERSION,
            "embedding_version": EMBEDDING_VERSION,
            "chunks": {},
            # Aggregate observability only: no key, input text, response body,
            # or embedding vector is retained in the progress artifact.
            "metrics": {"embedding_requests": 0, "embedding_chunks": 0, "failed_requests": 0, "total_response_ms": 0},
        }
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("embedding_version") != EMBEDDING_VERSION or not isinstance(value.get("chunks"), dict):
        raise ValueError("semantic index progress file is incompatible")
    return value


def _save_progress(path: Path, progress: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _source_chunks(chroma_dir: Path | None) -> list[dict]:
    _, documents = open_collections(chroma_dir)
    values = documents.get(include=["documents", "metadatas"])
    result = []
    for identifier, text, metadata in zip(values["ids"], values["documents"], values["metadatas"]):
        if metadata.get("source_type") == "document" and not metadata.get("table_candidate") and text and text.strip():
            result.append({"id": identifier, "text": text, "metadata": metadata})
    return result


def cleanup_deleted_source_vectors(*, chroma_dir: Path | None = None) -> int:
    """Delete only vectors whose recorded source chunk no longer exists.

    Operators must run this deliberately after a source-catalogue change; the
    normal index pass never removes data merely because a provider call failed.
    """
    _, documents = open_collections(chroma_dir)
    semantic = open_semantic_collection(chroma_dir)
    live_ids = set(documents.get(include=[])["ids"])
    stored = semantic.get(include=["metadatas"])
    stale = [identifier for identifier, metadata in zip(stored["ids"], stored["metadatas"]) if metadata.get("source_chunk_id") not in live_ids]
    if stale:
        semantic.delete(ids=stale)
    return len(stale)


def _failure_type(error: Exception) -> str:
    """Persist a bounded category, never provider text or a credential."""
    if isinstance(error, ValueError):
        return "validation"
    if isinstance(error, RuntimeError):
        return "provider_or_network"
    return "unexpected"


def index_semantic_chunks(
    *,
    chroma_dir: Path | None = None,
    progress_path: Path = Path("data/semantic_index_v2_progress.json"),
    batch_size: int = 1,
    limit: int | None = None,
    failed_only: bool = False,
    embedder: Callable[[list[str]], list[list[float]]] | None = None,
    on_progress: Callable[[str], None] | None = None,
) -> dict[str, int]:
    """Resume safely.  ``batch_size`` is intentionally operator-controlled.

    GMS limits have not been assumed; production batch size is chosen after a
    separate, authorized pilot.
    """
    if batch_size < 1 or (limit is not None and limit < 1):
        raise ValueError("batch_size must be positive")
    collection = open_semantic_collection(chroma_dir)
    progress = _load_progress(progress_path)
    metrics = progress.setdefault("metrics", {"embedding_requests": 0, "embedding_chunks": 0, "failed_requests": 0, "total_response_ms": 0})
    chunks = _source_chunks(chroma_dir)
    done = failed = reused = 0
    make_embeddings = embedder or embed_texts
    pending_chunks = []
    for source in chunks:
        fingerprint = normalized_sha256(source["text"])
        semantic_id = f"sem:{EMBEDDING_VERSION}:{source['id']}"
        existing = progress["chunks"].get(source["id"], {})
        exists = collection.get(ids=[semantic_id], include=[])["ids"]
        if existing.get("status") == "completed" and existing.get("fingerprint") == fingerprint and exists:
            reused += 1
        else:
            pending_chunks.append((source, fingerprint, semantic_id))
    # Determine pending work before batching: completed chunks must never turn a
    # requested batch of N new chunks into N single-item provider requests.
    if failed_only:
        pending_chunks = [entry for entry in pending_chunks if progress["chunks"].get(entry[0]["id"], {}).get("status") == "failed"]
    if limit is not None:
        pending_chunks = pending_chunks[:limit]
    for offset in range(0, len(pending_chunks), batch_size):
        pending = pending_chunks[offset : offset + batch_size]
        started = time.monotonic()
        try:
            vectors = make_embeddings([embedding_input(source["text"]) for source, _, _ in pending])
            elapsed_ms = round((time.monotonic() - started) * 1000)
            metrics["embedding_requests"] = int(metrics.get("embedding_requests", 0)) + 1
            metrics["embedding_chunks"] = int(metrics.get("embedding_chunks", 0)) + len(pending)
            metrics["total_response_ms"] = int(metrics.get("total_response_ms", 0)) + elapsed_ms
            if len(vectors) != len(pending) or not vectors or len({len(vector) for vector in vectors}) != 1:
                raise ValueError("embedding vector count or dimension is invalid")
            dimension = len(vectors[0])
            stored_dimension = (collection.metadata or {}).get("dimension")
            if stored_dimension is not None and stored_dimension != dimension:
                raise ValueError("semantic collection vector dimension does not match response")
            if stored_dimension is None:
                collection.modify(metadata={**_collection_metadata(), "dimension": dimension})
            collection.upsert(
                ids=[semantic_id for _, _, semantic_id in pending],
                documents=[source["text"] for source, _, _ in pending],
                embeddings=vectors,
                metadatas=[{
                    **source["metadata"],
                    "source_chunk_id": source["id"],
                    "text_sha256": fingerprint,
                    "embedding_model": EMBEDDING_MODEL,
                    "embedding_version": EMBEDDING_VERSION,
                } for source, fingerprint, _ in pending],
            )
            now = datetime.now(timezone.utc).isoformat()
            for source, fingerprint, _ in pending:
                progress["chunks"][source["id"]] = {"status": "completed", "fingerprint": fingerprint, "updated_at": now}
            done += len(pending)
            if on_progress:
                on_progress(f"semantic batch completed: {len(pending)} chunks in {time.monotonic() - started:.2f}s")
        except Exception as error:
            metrics["embedding_requests"] = int(metrics.get("embedding_requests", 0)) + 1
            metrics["failed_requests"] = int(metrics.get("failed_requests", 0)) + 1
            now = datetime.now(timezone.utc).isoformat()
            for source, fingerprint, _ in pending:
                old = progress["chunks"].get(source["id"], {})
                progress["chunks"][source["id"]] = {"status": "failed", "fingerprint": fingerprint, "failure_type": _failure_type(error), "attempts": int(old.get("attempts", 0)) + 1, "updated_at": now}
            failed += len(pending)
            if on_progress:
                on_progress(f"semantic batch failed: {len(pending)} chunks")
        finally:
            _save_progress(progress_path, progress)
    return {"indexed_now": done, "reused": reused, "failed": failed, "source_chunks": len(chunks), "semantic_chunks": collection.count()}


def recover_semantic_index(*, chroma_dir: Path | None = None, progress_path: Path = Path("data/semantic_index_v2_progress.json"), batch_size: int = 1, embedder: Callable[[list[str]], list[list[float]]] | None = None) -> dict[str, int]:
    """Prune deleted-source vectors and retry only failed source chunks."""
    removed = cleanup_deleted_source_vectors(chroma_dir=chroma_dir)
    result = index_semantic_chunks(
        chroma_dir=chroma_dir,
        progress_path=progress_path,
        batch_size=batch_size,
        failed_only=True,
        embedder=embedder,
    )
    return {**result, "deleted_source_vectors_removed": removed}
