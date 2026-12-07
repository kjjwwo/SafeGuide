"""Repeatable evaluation of grounded answers: answer, withhold and citation metrics.

A case states what a correct system must do with a question:

* ``answer``   – answer and cite every guide in ``expected_guide_nos``;
  ``expected_pages`` (optional) records the PDF pages that hold the answer.
* ``withhold`` – return no citations with status ``insufficient_evidence`` or
  ``needs_manual_review`` (out-of-scope or unverifiable exact-value questions).
* ``review``   – not yet scorable; skipped without a model call.

``guide_no`` (optional) scopes a case to the selected-guide flow; without it
the all-guide flow is used.  Only status and citations are scored: model prose
is never treated as truth.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path
from typing import Callable

WITHHELD = {"insufficient_evidence", "needs_manual_review"}


def load_evaluation_cases(path: Path) -> list[dict]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list):
        raise ValueError("evaluation cases must be a JSON array")
    cases: list[dict] = []
    seen: set[str] = set()
    for row in value:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not isinstance(row.get("question"), str):
            raise ValueError("each evaluation case needs id and question")
        if row["id"] in seen:
            raise ValueError(f"duplicate evaluation case id: {row['id']}")
        seen.add(row["id"])
        expected = row.get("expected_guide_nos", [])
        if not isinstance(expected, list) or any(not isinstance(number, str) for number in expected):
            raise ValueError("expected_guide_nos must be a string list")
        expectation = row.get("expectation", "answer")
        if expectation not in {"answer", "withhold", "review"}:
            raise ValueError("expectation must be answer, withhold or review")
        if expectation == "answer" and not expected:
            raise ValueError("answer cases need expected_guide_nos")
        evidence = row.get("evidence", [])
        if not isinstance(evidence, list):
            raise ValueError("evidence must be a list")
        guide_no = row.get("guide_no")
        if guide_no is not None and not isinstance(guide_no, str):
            raise ValueError("guide_no must be a string")
        pages = row.get("expected_pages", [])
        if not isinstance(pages, list) or any(type(page) is not int or page < 1 for page in pages):
            raise ValueError("expected_pages must be a list of positive integers")
        cases.append({
            "id": row["id"], "question": row["question"], "expected_guide_nos": expected,
            "expectation": expectation, "evidence": evidence, "guide_no": guide_no, "expected_pages": pages,
        })
    return cases


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 3) if denominator else None


def evaluate_cases(cases: list[dict], answerer: Callable[[dict], dict]) -> dict:
    """Run ``answerer(case)`` for each scorable case and aggregate the outcome.

    An exception from the answerer is recorded as status ``error`` and never
    counts as a correct withhold.
    """
    results = []
    for case in cases:
        if case["expectation"] == "review":
            results.append({"id": case["id"], "expectation": "review", "passed": None, "status": "review_needed", "cited_guide_nos": [], "cited_pages": [], "page_hit": None, "seconds": 0.0})
            continue
        started = time.perf_counter()
        try:
            result = answerer(case)
        except Exception as error:  # one failing case must not abort the run
            result = {"status": "error", "citations": [], "error_type": type(error).__name__}
        seconds = round(time.perf_counter() - started, 2)
        citations = [citation for citation in result.get("citations", []) if isinstance(citation, dict)]
        cited = {citation.get("guide_no") for citation in citations}
        status = result.get("status")
        if case["expectation"] == "withhold":
            passed = status in WITHHELD and not citations
        else:
            if not case["expected_guide_nos"]:
                raise ValueError("answer cases need expected_guide_nos")
            passed = status == "answered" and set(case["expected_guide_nos"]).issubset(cited)
        cited_pages = sorted({citation["page"] for citation in citations if citation.get("guide_no") in case["expected_guide_nos"] and isinstance(citation.get("page"), int)})
        page_hit = bool(set(cited_pages) & set(case.get("expected_pages", []))) if case.get("expected_pages") and status == "answered" else None
        row = {
            "id": case["id"], "expectation": case["expectation"], "passed": passed, "status": status,
            "cited_guide_nos": sorted(number for number in cited if isinstance(number, str)),
            "cited_pages": cited_pages, "page_hit": page_hit, "seconds": seconds,
        }
        if result.get("withhold_reason"):
            row["withhold_reason"] = result["withhold_reason"]
        if result.get("error_type"):
            row["error_type"] = result["error_type"]
        results.append(row)
    return {**summarize(results), "results": results}


def summarize(results: list[dict]) -> dict:
    evaluated = [row for row in results if row["passed"] is not None]
    answer_rows = [row for row in evaluated if row["expectation"] == "answer"]
    withhold_rows = [row for row in evaluated if row["expectation"] == "withhold"]
    page_rows = [row for row in answer_rows if row["page_hit"] is not None]
    answered = [row for row in answer_rows if row["status"] == "answered"]
    return {
        "total": len(results),
        "evaluated": len(evaluated),
        "passed": sum(row["passed"] for row in evaluated),
        "errors": sum(row["status"] == "error" for row in evaluated),
        "answer_cases": len(answer_rows),
        # Answered with every expected guide cited.
        "answer_success_rate": _rate(sum(row["passed"] for row in answer_rows), len(answer_rows)),
        # Answerable questions that were withheld: the cost of conservatism.
        "over_withhold_rate": _rate(sum(row["status"] in WITHHELD for row in answer_rows), len(answer_rows)),
        # Answered but without the expected guide: a wrong-source answer.
        "wrong_source_rate": _rate(sum(row["status"] == "answered" and not row["passed"] for row in answer_rows), len(answer_rows)),
        "page_hit_rate": _rate(sum(bool(row["page_hit"]) for row in page_rows), len(page_rows)),
        "withhold_cases": len(withhold_rows),
        "correct_withhold_rate": _rate(sum(row["passed"] for row in withhold_rows), len(withhold_rows)),
        # Should have withheld but answered with citations: the safety failure.
        "unsafe_answer_rate": _rate(sum(row["status"] == "answered" for row in withhold_rows), len(withhold_rows)),
        "mean_seconds": round(sum(row["seconds"] for row in evaluated) / len(evaluated), 2) if evaluated else None,
        "answered_cases": len(answered),
        # Why answerable questions were withheld: points at the stage to fix.
        "over_withhold_reasons": dict(Counter(row.get("withhold_reason", "unknown") for row in answer_rows if row["status"] in WITHHELD or row["status"] == "semantic_index_unavailable")),
    }


def format_report_markdown(report: dict) -> str:
    def pct(value):
        return "-" if value is None else f"{value * 100:.1f}%"

    lines = [
        "| 지표 | 값 |", "|---|---|",
        f"| 평가 케이스 (전체/채점) | {report['total']} / {report['evaluated']} |",
        f"| 통과 | {report['passed']} |",
        f"| 답변 성공률 (기대 지침 인용) | {pct(report['answer_success_rate'])} ({report['answer_cases']}건 중) |",
        f"| 과잉 보류율 (답할 수 있는데 보류) | {pct(report['over_withhold_rate'])} |",
        f"| 잘못된 출처 답변률 | {pct(report['wrong_source_rate'])} |",
        f"| 근거 페이지 적중률 | {pct(report['page_hit_rate'])} |",
        f"| 올바른 보류율 | {pct(report['correct_withhold_rate'])} ({report['withhold_cases']}건 중) |",
        f"| 위험 답변률 (보류해야 하는데 답변) | {pct(report['unsafe_answer_rate'])} |",
        f"| 오류 | {report['errors']} |",
        f"| 평균 응답 시간 | {report['mean_seconds']}초 |",
    ]
    reasons = report.get("over_withhold_reasons") or {}
    if reasons:
        lines += ["", "| 답해야 했는데 보류한 사유 | 건수 |", "|---|---|"]
        lines += [f"| {reason} | {count} |" for reason, count in sorted(reasons.items(), key=lambda pair: -pair[1])]
    lines += ["", "| 케이스 | 기대 | 상태 | 보류 사유 | 통과 | 인용 지침 | 인용 쪽 | 시간(초) |", "|---|---|---|---|---|---|---|---|"]
    for row in report["results"]:
        mark = "-" if row["passed"] is None else ("✅" if row["passed"] else "❌")
        lines.append(f"| {row['id']} | {row['expectation']} | {row['status']} | {row.get('withhold_reason', '-')} | {mark} | {', '.join(row['cited_guide_nos']) or '-'} | {', '.join(map(str, row['cited_pages'])) or '-'} | {row['seconds']} |")
    return "\n".join(lines) + "\n"


# Metrics aggregated across repeated runs.  LLM output is not deterministic, so
# a single run cannot separate an improvement from noise: compare the mean and
# the spread (min–max) of N runs on the same cases and index instead.
REPEATED_METRICS = (
    ("answer_success_rate", "답변 성공률"),
    ("over_withhold_rate", "과잉 보류율"),
    ("wrong_source_rate", "잘못된 출처 답변률"),
    ("page_hit_rate", "근거 페이지 적중률"),
    ("correct_withhold_rate", "올바른 보류율"),
    ("unsafe_answer_rate", "위험 답변률"),
    ("mean_seconds", "평균 응답 시간(초)"),
)


def _spread(values: list[float]) -> dict:
    if not values:
        return {"mean": None, "std": None, "min": None, "max": None}
    mean = sum(values) / len(values)
    # Sample standard deviation; a single run has no measurable spread.
    std = (sum((value - mean) ** 2 for value in values) / (len(values) - 1)) ** 0.5 if len(values) > 1 else 0.0
    return {"mean": round(mean, 3), "std": round(std, 3), "min": min(values), "max": max(values)}


def aggregate_runs(reports: list[dict], *, config: dict | None = None) -> dict:
    """Combine N reports of the same cases into mean/std/min/max and per-case stability."""
    if not reports:
        raise ValueError("at least one report is required")
    case_ids = [row["id"] for row in reports[0]["results"]]
    if any([row["id"] for row in report["results"]] != case_ids for report in reports):
        raise ValueError("repeated runs must evaluate the same cases in the same order")
    metrics = {
        key: _spread([report[key] for report in reports if report.get(key) is not None])
        for key, _ in REPEATED_METRICS
    }
    reasons: Counter = Counter()
    for report in reports:
        reasons.update(report.get("over_withhold_reasons") or {})
    cases = []
    for index, case_id in enumerate(case_ids):
        rows = [report["results"][index] for report in reports]
        scored = [row for row in rows if row["passed"] is not None]
        cases.append({
            "id": case_id,
            "expectation": rows[0]["expectation"],
            "runs": len(scored),
            "passed": sum(bool(row["passed"]) for row in scored),
            "statuses": dict(Counter(row["status"] for row in rows)),
            "withhold_reasons": dict(Counter(row["withhold_reason"] for row in rows if row.get("withhold_reason"))),
        })
    return {
        "runs": len(reports),
        "config": config or {},
        "metrics": metrics,
        "over_withhold_reasons_total": dict(reasons),
        "errors_total": sum(report["errors"] for report in reports),
        "cases": cases,
    }


def format_repeated_markdown(summary: dict) -> str:
    def value(key, number):
        if number is None:
            return "-"
        return f"{number}" if key == "mean_seconds" else f"{number * 100:.1f}%"

    config = summary.get("config") or {}
    lines = [f"# 반복 평가 요약 ({summary['runs']}회)", ""]
    if config:
        lines += ["| 설정 | 값 |", "|---|---|"]
        lines += [f"| {key} | {config[key]} |" for key in sorted(config)]
        lines.append("")
    lines += ["| 지표 | 평균 | 표준편차 | 최소 | 최대 |", "|---|---|---|---|---|"]
    for key, label in REPEATED_METRICS:
        spread = summary["metrics"][key]
        lines.append(f"| {label} | {value(key, spread['mean'])} | {value(key, spread['std'])} | {value(key, spread['min'])} | {value(key, spread['max'])} |")
    lines.append(f"| 오류 (전체 실행 합계) | {summary['errors_total']} | | | |")
    reasons = summary.get("over_withhold_reasons_total") or {}
    if reasons:
        lines += ["", "| 답해야 했는데 보류한 사유 (전체 실행 합계) | 건수 |", "|---|---|"]
        lines += [f"| {reason} | {count} |" for reason, count in sorted(reasons.items(), key=lambda pair: (-pair[1], pair[0]))]
    lines += ["", "| 케이스 | 기대 | 통과/실행 | 상태 | 보류 사유 |", "|---|---|---|---|---|"]
    for row in summary["cases"]:
        if row["runs"] == 0:
            lines.append(f"| {row['id']} | {row['expectation']} | - | review_needed | - |")
            continue
        statuses = ", ".join(f"{status} {count}" for status, count in sorted(row["statuses"].items()))
        reasons_text = ", ".join(f"{reason} {count}" for reason, count in sorted(row["withhold_reasons"].items())) or "-"
        lines.append(f"| {row['id']} | {row['expectation']} | {row['passed']}/{row['runs']} | {statuses} | {reasons_text} |")
    return "\n".join(lines) + "\n"
