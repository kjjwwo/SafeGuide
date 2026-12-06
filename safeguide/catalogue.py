"""Resumable full-catalogue PDF indexing and unverified table review export."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .documents import download_pdf
from .pdf_index import index_pdf
from .table_pipeline import extract_table_candidates, render_table_review_images, save_review_markdown, save_table_review_json


def _load_progress(path: Path) -> dict:
    if not path.exists():
        return {"schema_version": 1, "guides": {}}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("guides"), dict):
        raise ValueError("Invalid catalogue progress file")
    return payload


def _save_progress(path: Path, progress: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def index_catalogue(
    records: list[dict[str, str]],
    *,
    progress_path: Path,
    table_review_dir: Path,
    limit: int | None = None,
    on_progress: Callable[[str], None] | None = None,
) -> dict[str, int]:
    """Process each actual local metadata record once, retaining failures to resume.

    PDF text is indexed with its existing extraction warning.  Tables become only
    ``needs_review`` JSON/Markdown artifacts and never enter the answer index.
    """
    if limit is not None and limit < 1:
        raise ValueError("limit must be positive")
    progress = _load_progress(progress_path)
    guides: dict = progress["guides"]
    processed = failed = skipped = 0
    for item in records:
        guide_no = item["techGdlnNo"]
        old = guides.get(guide_no, {})
        if old.get("status") == "completed":
            skipped += 1
            continue
        if limit is not None and processed + failed >= limit:
            break
        if on_progress:
            on_progress(f"{guide_no}: PDF 처리 중")
        try:
            pdf_path = download_pdf(item)
            chunks = index_pdf(item, pdf_path)
            tables = extract_table_candidates(item, pdf_path)
            render_table_review_images(pdf_path, tables, table_review_dir / "images")
            save_table_review_json(table_review_dir / f"{guide_no}.tables.json", tables)
            save_review_markdown(table_review_dir / f"{guide_no}.tables.md", tables)
            guides[guide_no] = {
                "status": "completed",
                "chunks_indexed": chunks,
                "table_candidates": len(tables),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            processed += 1
        except Exception:
            # Network/provider details can expose URLs or credentials; keep only a
            # resumable failure marker for the local operator.
            guides[guide_no] = {"status": "failed", "updated_at": datetime.now(timezone.utc).isoformat()}
            failed += 1
            if on_progress:
                on_progress(f"{guide_no}: 처리 실패, 다음 실행에서 재시도")
        finally:
            _save_progress(progress_path, progress)
    return {"completed_now": processed, "failed_now": failed, "already_completed": skipped, "total": len(records)}
