"""Staged ingestion of verified KOSHA guides: search terms, candidates, PDF index."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .documents import download_pdf, search_guides, select_candidates
from .metadata import load_metadata, metadata_path
from .pdf_index import index_pdf
from .search_terms import generate_search_terms


def _load_search_cache(path: Path) -> dict:
    if not path.exists():
        return {"schema_version": 1, "terms": {}}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(value.get("terms"), dict):
        raise ValueError("Invalid ingest search cache")
    return value


def _save_search_cache(path: Path, cache: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _cache_key(term: str) -> str:
    return hashlib.sha256(" ".join(term.split()).casefold().encode("utf-8")).hexdigest()


def _search_cached(term: str, *, cache: dict, cache_path: Path | None) -> list[dict[str, str]]:
    key = _cache_key(term)
    stored = cache["terms"].get(key)
    if isinstance(stored, dict) and isinstance(stored.get("items"), list):
        return stored["items"]
    results = search_guides(term)
    if cache_path is not None:
        # Only normalized KOSHA records are retained.  API credentials, raw
        # responses and LLM prompts never enter this file.
        cache["terms"][key] = {"items": results}
        _save_search_cache(cache_path, cache)
    return results


def ingest_guide(
    guide_no: str,
    question: str,
    *,
    metadata_file: Path | None = None,
    pdf_dir: Path | None = None,
    chroma_dir: Path | None = None,
    search_cache_path: Path | None = Path("data/ingest_search_cache.json"),
    chunk_size: int = 1200,
    overlap: int = 200,
) -> list[dict[str, int | str]]:
    records, _, _ = load_metadata(metadata_file or metadata_path())
    selected = next((item for item in records if item["techGdlnNo"] == guide_no), None)
    if selected is None:
        raise ValueError("Selected guide number is not in local metadata")
    terms = generate_search_terms(selected["techGdlnNm"], question)
    cache = _load_search_cache(search_cache_path) if search_cache_path is not None else {"terms": {}}
    candidates = [selected]
    successful_searches = 0
    for term in terms:
        try:
            candidates.extend(_search_cached(term, cache=cache, cache_path=search_cache_path))
        except RuntimeError:
            # A failing title query must not discard valid results from other
            # terms. Keep the selected local record independently of the API.
            continue
        successful_searches += 1
    if successful_searches == 0:
        raise RuntimeError("KOSHA API title search failed for every term")
    selected_by_llm = select_candidates(question, candidates)
    # The user-selected local KOSHA record is not a suggestion: always retain
    # it even if an LLM candidate selector omits it.
    chosen = [selected] + [item for item in selected_by_llm if item["techGdlnNo"] != selected["techGdlnNo"]]
    results: list[dict[str, int | str]] = []
    for item in chosen:
        path = download_pdf(item, directory=pdf_dir)
        count = index_pdf(item, path, chroma_dir=chroma_dir, chunk_size=chunk_size, overlap=overlap)
        results.append({"guide_no": item["techGdlnNo"], "title": item["techGdlnNm"], "chunks_indexed": count, "source_url": item["fileDownloadUrl"]})
    return results
