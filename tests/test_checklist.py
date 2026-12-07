import json

from safeguide import checklist
from safeguide.answer import INSUFFICIENT, build_answer_graph


GUIDE = {"techGdlnNm": "보호구 사용 기술지침", "techGdlnNo": "A-1-2018"}
QUOTE = "시료 채취 매체는 막여과지를 사용한다."
EVIDENCE = {
    "id": "A-1-2018:p9:c1", "text": (QUOTE + " 채취 전 상태를 확인한다. ") * 6,
    "distance": 0.2,
    "metadata": {"guide_no": "A-1-2018", "source_type": "document", "title": GUIDE["techGdlnNm"], "source_url": "https://portal.kosha.or.kr/file/1", "page": 9},
}


def test_checklist_uses_selected_guide_and_source_search(monkeypatch):
    captured = {}

    def fake_answer(question, **kwargs):
        captured.update(kwargs)
        return {"status": "insufficient_evidence", "answer": "보류", "citations": []}

    monkeypatch.setattr(checklist, "answer_question", fake_answer)
    checklist.draft_checklist(GUIDE)
    assert captured["guide_no"] == "A-1-2018"
    assert captured["mode"] == "checklist"


def test_checklist_requires_structured_semantically_supported_action():
    class Model:
        def __init__(self, verdict):
            text = "- [ ] 시료 채취 매체를 확인한다 [1]."
            self.contents = [
                {"answer": text, "claims": [{"text": text, "evidence": [{"number": 1, "quote": QUOTE}]}]},
                {"verdict": verdict},
            ]

        def invoke(self, messages):
            return type("Response", (), {"content": json.dumps(self.contents.pop(0))})()

    def search(question, *, top_k, guide_no, chroma_dir):
        return [EVIDENCE]

    state = {"question": "점검 초안", "mode": "checklist"}
    assert build_answer_graph(model=Model("supported"), retriever=search).invoke(state)["status"] == "answered"
    rejected = build_answer_graph(model=Model("uncertain"), retriever=search).invoke(state)
    assert (rejected["status"], rejected["answer"], rejected["citations"]) == ("insufficient_evidence", INSUFFICIENT, [])


def test_checklist_query_follows_the_guide_series():
    from safeguide.checklist import checklist_query

    assert checklist_query({"techGdlnNo": "A-1-2018", "techGdlnNm": "구리에 대한 작업환경측정,분석 기술지침"}) == "구리 시료 채취 분석 점검"
    query = checklist_query({"techGdlnNo": "C-49-2012", "techGdlnNm": "안전대 사용지침"})
    assert query.startswith("안전대 사용지침") and "시료" not in query
