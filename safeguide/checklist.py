"""F2010: source-checked safety inspection draft for a selected guide."""

from __future__ import annotations

from pathlib import Path

from .answer import answer_question


def draft_checklist(item: dict[str, str], *, top_k: int = 8, chroma_dir: Path | None = None, model=None) -> dict:
    title = item["techGdlnNm"]
    subject = title.split("에 대한", 1)[0].strip()
    retrieval_query = f"{subject} 시료 채취 분석 점검"
    question = f"'{title}' 원문에서 직접 확인되는 구체적 점검 행동을 체크리스트 초안으로 작성해 주세요. 각 항목에 점검 대상과 확인할 행동을 적고 출처를 표시하세요. '원문 확인'이나 '지침 참고'만을 내용으로 하는 항목은 만들지 마세요."
    return answer_question(question, guide_no=item["techGdlnNo"], top_k=top_k, chroma_dir=chroma_dir, model=model, retrieval_query=retrieval_query, mode="checklist")
