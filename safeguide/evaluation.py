"""Repeatable, offline-testable evaluation harness for grounded answers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable


def load_evaluation_cases(path: Path) -> list[dict]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list):
        raise ValueError("evaluation cases must be a JSON array")
    cases: list[dict] = []
    for row in value:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not isinstance(row.get("question"), str):
            raise ValueError("each evaluation case needs id and question")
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
        cases.append({"id": row["id"], "question": row["question"], "expected_guide_nos": expected, "expectation": expectation, "evidence": evidence})
    return cases


def evaluate_cases(cases: list[dict], answerer: Callable[[str], dict]) -> dict:
    """Evaluate citations/status only; it never treats model prose as truth."""
    results = []
    for case in cases:
        if case["expectation"] == "review":
            results.append({"id": case["id"], "passed": None, "status": "review_needed", "cited_guide_nos": []})
            continue
        result = answerer(case["question"])
        citations = result.get("citations", [])
        cited = {citation.get("guide_no") for citation in citations if isinstance(citation, dict)}
        if case["expectation"] == "withhold":
            passed = result.get("status") in {"insufficient_evidence", "needs_manual_review"} and not citations
        else:
            if not case["expected_guide_nos"]:
                raise ValueError("answer cases need expected_guide_nos")
            passed = result.get("status") == "answered" and set(case["expected_guide_nos"]).issubset(cited)
        results.append({"id": case["id"], "passed": passed, "status": result.get("status"), "cited_guide_nos": sorted(number for number in cited if isinstance(number, str))})
    evaluated = [item for item in results if item["passed"] is not None]
    return {"total": len(results), "evaluated": len(evaluated), "passed": sum(item["passed"] for item in evaluated), "results": results}
