import json

import pytest

from safeguide.evaluation import evaluate_cases, load_evaluation_cases


def test_evaluation_checks_natural_multi_guide_and_withhold_cases(tmp_path):
    source = tmp_path / "cases.json"
    source.write_text(json.dumps([
        {"id": "natural", "question": "작업 전 확인할 사항은?", "expectation": "answer", "expected_guide_nos": ["A-1"]},
        {"id": "multi", "question": "두 작업의 공통 예방책은?", "expectation": "answer", "expected_guide_nos": ["A-1", "B-2"]},
        {"id": "withhold", "question": "원문에 없는 수치는?", "expectation": "withhold", "expected_guide_nos": []},
        {"id": "review", "question": "여러 지침을 종합해?", "expectation": "review", "expected_guide_nos": []},
    ], ensure_ascii=False), encoding="utf-8")
    cases = load_evaluation_cases(source)

    def answerer(question):
        if "없는" in question:
            return {"status": "insufficient_evidence", "citations": []}
        numbers = ["A-1", "B-2"] if "공통" in question else ["A-1"]
        return {"status": "answered", "citations": [{"guide_no": number} for number in numbers]}

    report = evaluate_cases(cases, answerer)
    assert (report["total"], report["evaluated"], report["passed"]) == (4, 3, 3)


def test_evaluation_does_not_count_runtime_error_as_a_correct_withhold():
    cases = [{"id": "missing", "question": "unsupported", "expectation": "withhold", "expected_guide_nos": []}]
    report = evaluate_cases(cases, lambda question: {"status": "error", "citations": []})
    assert report["passed"] == 0


def test_answer_case_requires_expected_source(tmp_path):
    source = tmp_path / "cases.json"
    source.write_text(json.dumps([{"id": "empty", "question": "question", "expectation": "answer", "expected_guide_nos": []}]), encoding="utf-8")
    with pytest.raises(ValueError, match="expected_guide_nos"):
        load_evaluation_cases(source)


def test_review_case_does_not_call_answerer():
    cases = [{"id": "pending", "question": "unverified", "expectation": "review", "expected_guide_nos": []}]

    def should_not_run(question):
        raise AssertionError("review cases must not make model calls")

    report = evaluate_cases(cases, should_not_run)
    assert report["evaluated"] == 0
