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
        self.responses = [json.dumps(generated), *[json.dumps(value if isinstance(value, dict) else {"verdict": value, "answers_question": True}) for value in verdicts]]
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


NUMERIC_QUOTE = "안전대는 높이 2 m 이상의 장소에서 사용한다."
NUMERIC_SOURCE = {**SOURCE, "text": (NUMERIC_QUOTE + " 작업 전 상태를 확인한다. ") * 8}


def run_numeric(text, quote=NUMERIC_QUOTE, verdicts=("supported",)):
    model = Model({"answer": text, "claims": [claim(text, quote)]}, list(verdicts))
    return build_answer_graph(model=model, retriever=retriever([NUMERIC_SOURCE])).invoke({"question": "안전대 사용 장소?", "top_k": 3})


def test_number_copied_from_cited_quote_is_answered():
    result = run_numeric("안전대는 높이 2 m 이상의 장소에서 사용한다 [1].")
    assert result["status"] == "answered"


def test_number_absent_from_cited_quote_is_withheld():
    result = run_numeric("안전대는 높이 3 m 이상의 장소에서 사용한다 [1].")
    assert (result["status"], result["citations"]) == ("insufficient_evidence", [])


def test_converted_number_is_withheld_even_if_semantically_equivalent():
    result = run_numeric("안전대는 높이 200 cm 이상의 장소에서 사용한다 [1].")
    assert result["status"] == "insufficient_evidence"


def test_numeric_checklist_item_from_quote_is_allowed():
    text = "- [ ] 높이 2 m 이상의 장소에서 안전대를 사용한다 [1]."
    model = Model({"answer": text, "claims": [claim(text, NUMERIC_QUOTE)]}, ["supported"])
    result = build_answer_graph(model=model, retriever=retriever([NUMERIC_SOURCE])).invoke({"question": "점검 초안", "top_k": 3, "mode": "checklist"})
    assert result["status"] == "answered"


def test_words_containing_pyo_are_not_treated_as_table_requests():
    text = "보호장갑을 착용한다 [1]."
    for question in ("대표적인 보호구는?", "표시 사항과 표준 착용법은?"):
        model = Model({"answer": text, "claims": [claim(text)]}, ["supported"])
        result = build_answer_graph(model=model, retriever=retriever([SOURCE])).invoke({"question": question, "top_k": 3})
        assert result["status"] == "answered", question


def test_withhold_reason_names_the_failing_stage():
    text = "보호장갑을 착용한다 [1]."
    cases = [
        (Model({"answer": text, "claims": [claim(text, "원문에 없는 다른 문장입니다")]}, []), "quote_not_in_source"),
        (Model({"answer": text, "claims": [claim(text)]}, ["contradicted"]), "semantic_contradicted"),
        (Model({"answer": text, "claims": [claim(text)]}, ["uncertain"]), "semantic_uncertain"),
        (Model({"answer": text, "claims": [{"text": "보호장갑을 착용한다.", "evidence": []}]}, []), "no_cited_claim"),
    ]
    for model, reason in cases:
        assert run(model)["withhold_reason"] == reason
    assert run_numeric("안전대는 높이 3 m 이상의 장소에서 사용한다 [1].")["withhold_reason"] == "number_not_in_quote"


def test_invalid_json_and_provider_errors_have_safe_codes():
    class Broken:
        def invoke(self, messages):
            raise RuntimeError("secret-key-in-request")

    class NotJson:
        def invoke(self, messages):
            return type("Response", (), {"content": "not json"})()

    assert run(Broken())["withhold_reason"] == "model_error"
    assert run(NotJson())["withhold_reason"] == "model_output_invalid"


def test_semantic_checker_error_has_its_own_code():
    class BrokenChecker(Model):
        def invoke(self, messages):
            if self.calls == 1:
                raise RuntimeError("provider detail")
            return super().invoke(messages)

    text = "보호장갑을 착용한다 [1]."
    assert run(BrokenChecker({"answer": text, "claims": [claim(text)]}, []))["withhold_reason"] == "semantic_check_error"


def test_no_sources_and_exact_table_requests_have_codes():
    metadata_only = {**SOURCE, "metadata": {**SOURCE["metadata"], "source_type": "metadata", "page": None}}
    assert build_answer_graph(model=Model({}, []), retriever=retriever([metadata_only])).invoke({"question": "보호장갑?"})["withhold_reason"] == "no_usable_sources"
    assert build_answer_graph(model=Model({}, []), retriever=retriever([SOURCE])).invoke({"question": "표 2의 정확한 값은?"})["withhold_reason"] == "exact_table_request"


def test_answered_result_has_no_withhold_reason():
    text = "보호장갑을 착용한다 [1]."
    assert "withhold_reason" not in run(Model({"answer": text, "claims": [claim(text)]}, ["supported"]))


def test_empty_claims_mean_the_model_found_no_support():
    assert run(Model({"answer": "원문에 관련 내용이 없습니다.", "claims": []}, []))["withhold_reason"] == "model_found_no_support"


def test_uncited_framing_sentence_is_dropped_not_fatal():
    framing = {"text": "확인 사항은 다음과 같습니다.", "evidence": []}
    text = "보호장갑을 착용한다 [1]."
    result = run(Model({"answer": "x", "claims": [framing, claim(text)]}, ["supported"]))
    assert result["status"] == "answered"
    assert result["answer"] == text
    assert result["dropped_uncited_claims"] == 1


def test_cited_claim_with_bad_quote_still_withholds_everything():
    good = "보호장갑을 착용한다 [1]."
    bad = "작업장을 매일 청소한다 [1]."
    result = run(Model({"answer": "x", "claims": [claim(good), claim(bad, "원문에 없는 다른 문장입니다")]}, ["supported", "supported"]))
    assert (result["status"], result["withhold_reason"]) == ("insufficient_evidence", "quote_not_in_source")


def test_answer_with_only_uncited_sentences_is_withheld():
    result = run(Model({"answer": "x", "claims": [{"text": "일반적으로 주의합니다.", "evidence": []}]}, []))
    assert (result["status"], result["withhold_reason"]) == ("insufficient_evidence", "no_cited_claim")


def test_inline_citation_without_evidence_has_its_own_code():
    text = "보호장갑을 착용한다 [1]."
    result = run(Model({"answer": text, "claims": [{"text": text, "evidence": []}]}, []))
    assert result["withhold_reason"] == "citation_without_evidence"


def test_evidence_without_inline_mark_is_cited_and_still_verified():
    unmarked = {"text": "보호장갑을 착용한다.", "evidence": [{"number": 1, "quote": QUOTE}]}
    result = run(Model({"answer": "x", "claims": [unmarked]}, ["supported"]))
    assert result["status"] == "answered"
    assert result["answer"] == "보호장갑을 착용한다.[1]"
    assert run(Model({"answer": "x", "claims": [unmarked]}, ["uncertain"]))["withhold_reason"] == "semantic_uncertain"
    fabricated = {"text": "보호장갑을 착용한다.", "evidence": [{"number": 1, "quote": "원문에 없는 다른 문장입니다"}]}
    assert run(Model({"answer": "x", "claims": [fabricated]}, []))["withhold_reason"] == "quote_not_in_source"


def test_trailing_characters_after_the_json_object_are_ignored():
    text = "보호장갑을 착용한다 [1]."
    model = Model({"answer": text, "claims": [claim(text)]}, ["supported"])
    model.responses[0] += "]}"
    assert run(model)["status"] == "answered"


def test_quote_joining_a_heading_and_a_later_item_is_shown_as_fragments():
    from safeguide.answer import _quote_fragments

    page = "5.2.5. 근로자의 준수사항 (1) 국소배기장치를 정지시키지 않는다. (2) 흄이 비산되지 않게 한다. (4) 지급된 보호구는 반드시 착용한다."
    assert _quote_fragments("(2) 흄이 비산되지 않게 한다.", page) == ["(2) 흄이 비산되지 않게 한다."]
    assert _quote_fragments("5.2.5.근로자의준수사항 (4) 지급된보호구는 반드시 착용한다.", page) == ["5.2.5. 근로자의 준수사항", "(4) 지급된 보호구는 반드시 착용한다."]
    # Out of page order, too short a fragment, or text absent from the page.
    assert _quote_fragments("(4) 지급된 보호구는 반드시 착용한다. 5.2.5. 근로자의 준수사항", page) is None
    assert _quote_fragments("5.2.5. 근로자의 준수사항 반드시 착용", page) is None
    assert _quote_fragments("5.2.5. 근로자의 준수사항 (5) 마스크를 착용한다.", page) is None


def test_fragment_quote_reaches_the_semantic_check_with_an_ellipsis():
    page_text = "1. 보호구의 착용 기준 (1) 작업 전 상태를 확인한다. (2) 보호장갑을 착용한다. 끝." * 3
    source = {**SOURCE, "text": page_text}
    text = "보호장갑을 착용한다 [1]."
    model = Model({"answer": text, "claims": [claim(text, "1. 보호구의 착용 기준 (2) 보호장갑을 착용한다.")]}, ["supported"])
    result = build_answer_graph(model=model, retriever=retriever([source])).invoke({"question": "보호장갑?", "top_k": 3})
    assert result["status"] == "answered"
    assert result["claims"][0]["evidence"][0]["quote"] == "1. 보호구의 착용 기준 … (2) 보호장갑을 착용한다."


def test_question_echo_with_real_quotes_is_never_an_answer():
    # Seen in evaluation: an off-topic question repeated as the "claim", with
    # genuine quotes from the page and no inline mark.
    question = "보호장갑 사용 방법?"
    for text in (question, "보호장갑은 언제 착용하나요?", "보호장갑 사용 방법 [1]"):
        echoed = {"text": text, "evidence": [{"number": 1, "quote": QUOTE}]}
        result = run(Model({"answer": text, "claims": [echoed]}, ["supported"]))
        assert result["status"] == "insufficient_evidence", text
        assert result["withhold_reason"] == "no_cited_claim"


def test_supported_claim_that_does_not_answer_the_question_is_withheld():
    # Seen in held-out evaluation: an out-of-scope question answered with a
    # true but unrelated sentence from the selected guide.
    text = "보호장갑을 착용한다 [1]."
    off_topic = {"verdict": "supported", "answers_question": False}
    result = run(Model({"answer": text, "claims": [claim(text)]}, [off_topic]))
    assert result["status"] == "insufficient_evidence"
    assert result["withhold_reason"] == "claim_off_topic"
    missing_field = {"verdict": "supported"}
    assert run(Model({"answer": text, "claims": [claim(text)]}, [missing_field]))["withhold_reason"] == "claim_off_topic"


def test_only_claims_that_answer_the_question_are_shown():
    first, second = "보호장갑을 착용한다 [1].", "작업 전 상태를 확인한다 [2]."
    source2 = {**SOURCE, "id": "A-1-2018:p4:c1", "metadata": {**SOURCE["metadata"], "page": 4}}
    model = Model({"answer": "x", "claims": [claim(first), {"text": second, "evidence": [{"number": 2, "quote": "작업 전 상태를 확인한다."}]}]},
                  [{"verdict": "supported", "answers_question": True}, {"verdict": "supported", "answers_question": False}])
    result = build_answer_graph(model=model, retriever=retriever([SOURCE, source2])).invoke({"question": "보호장갑 사용 방법?", "top_k": 3})
    assert result["status"] == "answered"
    assert result["answer"] == first
    assert [citation["number"] for citation in result["citations"]] == [1]
    assert result["dropped_uncited_claims"] == 1


def test_checklist_mode_does_not_ask_for_relevance():
    text = "- [ ] 보호장갑을 착용한다 [1]."
    model = Model({"answer": text, "claims": [claim(text)]}, [{"verdict": "supported"}])
    assert run(model, mode="checklist")["status"] == "answered"


def test_source_label_citation_mark_is_read_as_a_citation():
    text = "보호장갑을 착용한다 [출처:1]."
    result = run(Model({"answer": text, "claims": [claim(text)]}, ["supported"]))
    assert result["status"] == "answered"
    assert result["answer"] == "보호장갑을 착용한다 [1]."


def test_checklist_leaves_out_an_item_that_fails_its_own_check():
    good = "- [ ] 보호장갑을 착용한다 [1]."
    wrong_number = "- [ ] 2종 보호장갑을 착용한다 [1]."
    wrong_quote = "- [ ] 작업장을 매일 청소한다 [1]."
    generated = {"answer": "x", "claims": [claim(good), claim(wrong_number), claim(wrong_quote, "원문에 없는 다른 문장입니다")]}
    result = run(Model(generated, ["supported"]), mode="checklist")
    assert result["status"] == "answered"
    assert result["answer"] == good
    assert result["dropped_uncited_claims"] == 2


def test_checklist_leaves_out_uncertain_items_but_withholds_on_contradiction():
    first, second = "- [ ] 보호장갑을 착용한다 [1].", "- [ ] 작업 전 상태를 확인한다 [1]."
    claims = [claim(first), claim(second, "작업 전 상태를 확인한다.")]
    kept = run(Model({"answer": "x", "claims": claims}, ["supported", "uncertain"]), mode="checklist")
    assert (kept["status"], kept["answer"], kept["dropped_uncited_claims"]) == ("answered", first, 1)
    contradicted = run(Model({"answer": "x", "claims": claims}, ["supported", "contradicted"]), mode="checklist")
    assert (contradicted["status"], contradicted["withhold_reason"]) == ("insufficient_evidence", "semantic_contradicted")
    none = run(Model({"answer": "x", "claims": claims}, ["uncertain", "uncertain"]), mode="checklist")
    assert (none["status"], none["withhold_reason"]) == ("insufficient_evidence", "semantic_uncertain")
