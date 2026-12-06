import json

from safeguide.answer import INSUFFICIENT, build_answer_graph


QUOTE = "보호장갑을 착용한다."
SOURCE = {
    "id": "A-1-2018:p3:c1",
    "text": (QUOTE + " 작업 전 상태를 확인한다. ") * 8,
    "distance": 0.3,
    "metadata": {
        "source_type": "document",
        "guide_no": "A-1-2018",
        "title": "보호구 사용 기술지침",
        "source_url": "https://portal.kosha.or.kr/file/1",
        "page": 3,
    },
}


def retriever(hits):
    def search(question, *, top_k, guide_no, chroma_dir):
        return hits
    return search


def claim(text, quote=QUOTE):
    return {"text": text, "evidence": [{"number": 1, "quote": quote}]}


class Model:
    def __init__(self, generated, verdicts):
        self.responses = [json.dumps(generated), *[json.dumps({"verdict": value}) for value in verdicts]]
        self.calls = 0

    def invoke(self, messages):
        value = self.responses[self.calls]
        self.calls += 1
        return type("Response", (), {"content": value})()


def run(model, *, mode="answer"):
    return build_answer_graph(model=model, retriever=retriever([SOURCE])).invoke(
        {"question": "보호장갑 사용 방법?", "top_k": 3, "mode": mode}
    )


def test_graph_has_retrieve_and_generate_nodes():
    graph = build_answer_graph(retriever=retriever([]))
    assert {"retrieve", "generate"}.issubset(graph.get_graph().nodes)


def test_supported_claim_keeps_structured_local_pdf_provenance():
    text = "보호장갑을 착용한다 [1]."
    result = run(Model({"answer": text, "claims": [claim(text)]}, ["supported"]))
    assert result["status"] == "answered"
    assert result["citations"] == [{"number": 1, "guide_no": "A-1-2018", "title": SOURCE["metadata"]["title"], "url": SOURCE["metadata"]["source_url"], "page": 3}]
    evidence = result["claims"][0]["evidence"][0]
    assert (evidence["quote"], evidence["guide_no"], evidence["page"]) == (QUOTE, "A-1-2018", 3)


def test_only_verified_claim_text_is_rendered_when_model_answer_differs():
    text = "보호장갑을 착용한다 [1]."
    result = run(Model({"answer": "검증하지 않은 다른 문장", "claims": [claim(text)]}, ["supported"]))
    assert result["status"] == "answered"
    assert result["answer"] == text
    assert [citation["number"] for citation in result["citations"]] == [1]


def test_opposite_claim_with_existing_quote_is_withheld():
    """Regression: quote existence alone must not accept a reversed claim."""
    text = "보호장갑을 착용하면 안 된다 [1]."
    result = run(Model({"answer": text, "claims": [claim(text)]}, ["contradicted"]))
    assert (result["status"], result["answer"], result["citations"], result["claims"]) == ("insufficient_evidence", INSUFFICIENT, [], [])


def test_unrelated_citation_is_withheld_even_when_quote_exists():
    text = "작업장을 매일 청소한다 [1]."
    result = run(Model({"answer": text, "claims": [claim(text)]}, ["uncertain"]))
    assert result["status"] == "insufficient_evidence"
    assert result["citations"] == []


def test_any_unsupported_claim_withholds_the_entire_answer():
    first = "보호장갑을 착용한다 [1]."
    second = "보호장갑을 폐기한다 [1]."
    result = run(Model({"answer": first + "\n" + second, "claims": [claim(first), claim(second)]}, ["supported", "uncertain"]))
    assert result["status"] == "insufficient_evidence"
    assert result["answer"] == INSUFFICIENT
    assert result["claims"] == []


def test_checklist_claim_is_verified_like_a_normal_claim():
    text = "- [ ] 보호장갑을 착용한다 [1]."
    result = run(Model({"answer": text, "claims": [claim(text)]}, ["supported"]), mode="checklist")
    assert result["status"] == "answered"
    assert result["claims"][0]["evidence"][0]["page"] == 3


def test_semantic_checker_error_withholds_answer():
    class BrokenChecker(Model):
        def invoke(self, messages):
            if self.calls == 1:
                raise RuntimeError("provider request detail")
            return super().invoke(messages)

    text = "보호장갑을 착용한다 [1]."
    result = run(BrokenChecker({"answer": text, "claims": [claim(text)]}, ["supported"]))
    assert (result["status"], result["answer"], result["citations"]) == ("insufficient_evidence", INSUFFICIENT, [])


def test_no_pdf_evidence_withholds_without_calling_model():
    model = Model({}, [])
    metadata_only = {**SOURCE, "metadata": {**SOURCE["metadata"], "source_type": "metadata", "page": None}}
    result = build_answer_graph(model=model, retriever=retriever([metadata_only])).invoke({"question": "보호장갑?"})
    assert (result["status"], result["answer"], result["citations"]) == ("insufficient_evidence", INSUFFICIENT, [])
    assert model.calls == 0


def test_exact_table_value_needs_manual_review():
    model = Model({}, [])
    result = build_answer_graph(model=model, retriever=retriever([SOURCE])).invoke({"question": "표 2의 정확한 값은?"})
    assert result["status"] == "needs_manual_review"
    assert model.calls == 0


def test_unapproved_numeric_table_claim_cannot_use_general_answer_path():
    text = "보호장갑의 한도는 10 mg/m3이다 [1]."
    result = run(Model({"answer": text, "claims": [claim(text)]}, ["supported"]))
    assert (result["status"], result["answer"], result["citations"]) == ("insufficient_evidence", INSUFFICIENT, [])
