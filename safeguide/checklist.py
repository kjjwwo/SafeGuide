"""Source-checked safety inspection draft for a selected guide."""

from __future__ import annotations

from pathlib import Path

from .answer import answer_question


# Retrieval focus by guide series (the letter before the first hyphen).  The
# A series covers work-environment measurement, so sampling and analysis steps
# are its checkable actions; other series use general inspection wording.
SERIES_FOCUS = {"A": "시료 채취 분석 점검"}
DEFAULT_FOCUS = "점검 확인 준수사항 안전조치"


def checklist_query(item: dict[str, str]) -> str:
    subject = item["techGdlnNm"].split("에 대한", 1)[0].strip()
    series = item["techGdlnNo"].split("-", 1)[0]
    return f"{subject} {SERIES_FOCUS.get(series, DEFAULT_FOCUS)}"


def draft_checklist(item: dict[str, str], *, top_k: int = 8, chroma_dir: Path | None = None, model=None) -> dict:
    title = item["techGdlnNm"]
    retrieval_query = checklist_query(item)
    question = f"'{title}' 원문에서 직접 확인되는 구체적 점검 행동을 체크리스트 초안으로 작성해 주세요. 각 항목에 점검 대상과 확인할 행동을 적고 출처를 표시하세요. '원문 확인'이나 '지침 참고'만을 내용으로 하는 항목은 만들지 마세요."
    return answer_question(question, guide_no=item["techGdlnNo"], top_k=top_k, chroma_dir=chroma_dir, model=model, retrieval_query=retrieval_query, mode="checklist")
