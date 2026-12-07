"""Selected-guide preparation, question routing and per-guide chat state."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, MutableMapping

from . import answer as answer_module
from . import table_qa
from .documents import download_pdf
from .index import open_collections
from .pdf_index import index_pdf
from .pdf_text import TEXT_EXTRACTOR


def answer_for_guide(item: dict[str, str], question: str, *, top_k: int = 5, on_progress: Callable[[str], None] | None = None) -> dict:
    """Route a selected-guide question; shared by the UI and the evaluation CLI.

    Formula questions read the PDF substance card twice (geometry and reading
    order) without any model call.  Table-value questions use
    the human-approved cell route only when this guide has a table review and the
    question names exactly one reviewed cell; otherwise the ordinary PDF-text
    route answers (and still withholds explicit table/exact-value requests).
    """
    if table_qa.is_formula_question(question):
        if on_progress:
            on_progress("PDF 물질 정보 표의 값을 위치와 읽기 순서로 각각 읽어 대조합니다.")
        return table_qa.answer_formula_question(question, item)
    if table_qa.is_table_question(question) and table_qa.has_table_review(item):
        result = table_qa.answer_table_question(question, item)
        if result.get("table_review_reason") != "no_matching_cell":
            if on_progress:
                on_progress("표의 수치는 사람 검토로 승인된 현재 PDF 셀만 사용합니다.")
            return result
    return answer_module.answer_question(question, guide_no=item["techGdlnNo"], top_k=top_k, retrieval_query=f"{item['techGdlnNm']} {question}")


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
    # Reuse only chunks of the same source URL built by the current extractor;
    # an extractor upgrade re-chunks from the cached PDF without re-downloading.
    if records["ids"] and all(meta["source_url"] == item["fileDownloadUrl"] and meta.get("text_extractor") == TEXT_EXTRACTOR for meta in records["metadatas"]):
        if on_progress:
            on_progress("기존 원문 색인을 사용합니다.")
        return len(records["ids"]), True
    if on_progress:
        on_progress(f"KOSHA 원문 PDF 파일을 찾고 다운로드합니다: {item['techGdlnNo']} · {item['techGdlnNm']}")
    path = download_pdf(item, directory=pdf_dir)
    if on_progress:
        on_progress("PDF 페이지 텍스트(첨자 복원), 검증된 표, 물질 정보를 추출해 문서 검색 색인에 넣습니다.")
    return index_pdf(item, path, chroma_dir=chroma_dir), False
