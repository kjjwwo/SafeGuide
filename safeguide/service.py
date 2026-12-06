"""F2009: selected-guide preparation and isolated chat state."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, MutableMapping

from .documents import download_pdf
from .index import open_collections
from .pdf_index import index_pdf


def switch_guide(state: MutableMapping, guide_no: str) -> None:
    histories = state.setdefault("messages_by_guide", {})
    previous = state.get("selected_guide_no")
    if previous != guide_no:
        if previous is not None and "messages" in state:
            histories[previous] = state["messages"]
        state["selected_guide_no"] = guide_no
        state["messages"] = histories.setdefault(guide_no, [])
        state["checklist"] = None
        state["selected_pdf_guide_no"] = None
        state["selected_pdf_page"] = 1
    else:
        state.setdefault("messages", histories.setdefault(guide_no, []))
        state.setdefault("checklist", None)


def prepare_guide(item: dict[str, str], *, chroma_dir: Path | None = None, pdf_dir: Path | None = None, on_progress: Callable[[str], None] | None = None) -> tuple[int, bool]:
    """Reuse the selected guide's indexed PDF or index its real metadata URL."""
    _, documents = open_collections(chroma_dir)
    records = documents.get(where={"guide_no": item["techGdlnNo"]}, include=["metadatas"])
    if records["ids"] and all(meta["source_url"] == item["fileDownloadUrl"] for meta in records["metadatas"]):
        if on_progress:
            on_progress("기존 원문 색인을 사용합니다.")
        return len(records["ids"]), True
    if on_progress:
        on_progress(f"KOSHA 원문 PDF 파일을 찾고 다운로드합니다: {item['techGdlnNo']} · {item['techGdlnNm']}")
    path = download_pdf(item, directory=pdf_dir)
    if on_progress:
        on_progress("PDF 페이지 텍스트를 추출해 문서 검색 색인에 넣습니다. 표·수식은 정확한 근거로 사용하지 않습니다.")
    return index_pdf(item, path, chroma_dir=chroma_dir), False
