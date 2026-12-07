import json

import pytest

from safeguide.evaluation import evaluate_cases, format_report_markdown, load_evaluation_cases


def test_evaluation_checks_natural_multi_guide_and_withhold_cases(tmp_path):
    source = tmp_path / "cases.json"
    source.write_text(json.dumps([
        {"id": "natural", "question": "작업 전 확인할 사항은?", "expectation": "answer", "expected_guide_nos": ["A-1"]},
        {"id": "multi", "question": "두 작업의 공통 예방책은?", "expectation": "answer", "expected_guide_nos": ["A-1", "B-2"]},
        {"id": "withhold", "question": "원문에 없는 수치는?", "expectation": "withhold", "expected_guide_nos": []},
        {"id": "review", "question": "여러 지침을 종합해?", "expectation": "review", "expected_guide_nos": []},
    ], ensure_ascii=False), encoding="utf-8")
    cases = load_evaluation_cases(source)

    def answerer(case):
        question = case["question"]
        if "없는" in question:
            return {"status": "insufficient_evidence", "citations": []}
        numbers = ["A-1", "B-2"] if "공통" in question else ["A-1"]
        return {"status": "answered", "citations": [{"guide_no": number} for number in numbers]}

    report = evaluate_cases(cases, answerer)
    assert (report["total"], report["evaluated"], report["passed"]) == (4, 3, 3)


def test_evaluation_does_not_count_runtime_error_as_a_correct_withhold():
    cases = [{"id": "missing", "question": "unsupported", "expectation": "withhold", "expected_guide_nos": []}]
    report = evaluate_cases(cases, lambda case: {"status": "error", "citations": []})
    assert report["passed"] == 0


def test_answer_case_requires_expected_source(tmp_path):
    source = tmp_path / "cases.json"
    source.write_text(json.dumps([{"id": "empty", "question": "question", "expectation": "answer", "expected_guide_nos": []}]), encoding="utf-8")
    with pytest.raises(ValueError, match="expected_guide_nos"):
        load_evaluation_cases(source)


def test_review_case_does_not_call_answerer():
    cases = [{"id": "pending", "question": "unverified", "expectation": "review", "expected_guide_nos": []}]

    def should_not_run(case):
        raise AssertionError("review cases must not make model calls")

    report = evaluate_cases(cases, should_not_run)
    assert report["evaluated"] == 0


def case(identifier, expectation, expected=(), pages=()):
    return {"id": identifier, "question": identifier, "expectation": expectation, "expected_guide_nos": list(expected), "evidence": [], "guide_no": None, "expected_pages": list(pages)}


def test_summary_separates_over_withhold_wrong_source_and_unsafe_answers():
    cases = [
        case("ok", "answer", ["A-1"], [3]),
        case("held", "answer", ["A-1"]),
        case("wrong", "answer", ["A-1"]),
        case("safe", "withhold"),
        case("unsafe", "withhold"),
    ]
    responses = {
        "ok": {"status": "answered", "citations": [{"guide_no": "A-1", "page": 3}]},
        "held": {"status": "insufficient_evidence", "citations": []},
        "wrong": {"status": "answered", "citations": [{"guide_no": "B-2", "page": 1}]},
        "safe": {"status": "needs_manual_review", "citations": []},
        "unsafe": {"status": "answered", "citations": [{"guide_no": "A-1", "page": 5}]},
    }
    report = evaluate_cases(cases, lambda item: responses[item["id"]])
    assert report["answer_success_rate"] == round(1 / 3, 3)
    assert report["over_withhold_rate"] == round(1 / 3, 3)
    assert report["wrong_source_rate"] == round(1 / 3, 3)
    assert report["page_hit_rate"] == 1.0
    assert (report["correct_withhold_rate"], report["unsafe_answer_rate"]) == (0.5, 0.5)


def test_answerer_exception_is_an_error_not_a_withhold():
    def broken(item):
        raise RuntimeError("secret request detail")

    report = evaluate_cases([case("x", "withhold")], broken)
    assert (report["passed"], report["errors"]) == (0, 1)
    assert report["results"][0]["error_type"] == "RuntimeError"
    assert "secret" not in format_report_markdown(report)


def test_duplicate_case_ids_are_rejected(tmp_path):
    source = tmp_path / "cases.json"
    row = {"id": "same", "question": "q", "expectation": "withhold"}
    source.write_text(json.dumps([row, row]), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_evaluation_cases(source)


def test_repository_cases_are_valid():
    from pathlib import Path

    cases = load_evaluation_cases(Path(__file__).resolve().parents[1] / "data" / "evaluation_cases.json")
    assert sum(item["expectation"] == "answer" for item in cases) >= 10
    assert sum(item["expectation"] == "withhold" for item in cases) >= 5


def test_report_counts_why_answerable_questions_were_withheld():
    cases = [case("a", "answer", ["A-1"]), case("b", "answer", ["A-1"]), case("c", "answer", ["A-1"])]
    responses = {
        "a": {"status": "insufficient_evidence", "citations": [], "withhold_reason": "semantic_uncertain"},
        "b": {"status": "insufficient_evidence", "citations": [], "withhold_reason": "semantic_uncertain"},
        "c": {"status": "semantic_index_unavailable", "citations": [], "withhold_reason": "semantic_index_unavailable"},
    }
    report = evaluate_cases(cases, lambda item: responses[item["id"]])
    assert report["over_withhold_reasons"] == {"semantic_uncertain": 2, "semantic_index_unavailable": 1}
    assert report["results"][0]["withhold_reason"] == "semantic_uncertain"
    markdown = format_report_markdown(report)
    assert "| semantic_uncertain | 2 |" in markdown


def test_repeated_runs_report_spread_and_per_case_stability():
    from safeguide.evaluation import aggregate_runs, format_repeated_markdown

    cases = [case("stable", "answer", ["A-1"]), case("flaky", "answer", ["A-1"]), case("hold", "withhold")]
    answered = {"status": "answered", "citations": [{"guide_no": "A-1", "page": 1}]}
    held = {"status": "insufficient_evidence", "citations": [], "withhold_reason": "semantic_uncertain"}
    runs = [
        evaluate_cases(cases, lambda c: answered if c["id"] != "hold" else held),
        evaluate_cases(cases, lambda c: held if c["id"] != "stable" else answered),
    ]
    summary = aggregate_runs(runs, config={"model": "test"})
    assert summary["runs"] == 2
    assert summary["metrics"]["answer_success_rate"] == {"mean": 0.75, "std": 0.354, "min": 0.5, "max": 1.0}
    by_id = {row["id"]: row for row in summary["cases"]}
    assert (by_id["stable"]["passed"], by_id["flaky"]["passed"], by_id["hold"]["passed"]) == (2, 1, 2)
    assert by_id["flaky"]["withhold_reasons"] == {"semantic_uncertain": 1}
    assert summary["over_withhold_reasons_total"] == {"semantic_uncertain": 1}
    markdown = format_repeated_markdown(summary)
    assert "| flaky | answer | 1/2 |" in markdown and "75.0%" in markdown


def test_repeated_runs_must_share_cases():
    from safeguide.evaluation import aggregate_runs

    first = evaluate_cases([case("a", "withhold")], lambda c: {"status": "insufficient_evidence", "citations": []})
    second = evaluate_cases([case("b", "withhold")], lambda c: {"status": "insufficient_evidence", "citations": []})
    with pytest.raises(ValueError, match="same cases"):
        aggregate_runs([first, second])


def test_diagnostics_are_collected_only_when_enabled():
    from safeguide.answer import _record, collect_diagnostics

    _record({"step": "ignored"})
    with collect_diagnostics() as records:
        _record({"step": "kept"})
    _record({"step": "ignored"})
    assert records == [{"step": "kept"}]
