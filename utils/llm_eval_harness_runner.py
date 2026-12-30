"""LLM evaluation harness with golden dataset scoring and CI regression gating."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List


@dataclass(frozen=True)
class GoldenCase:
    case_id: str
    expected_keywords: tuple[str, ...]
    actual_output: str


def score_case(case: GoldenCase) -> float:
    if not case.expected_keywords:
        return 1.0
    lowered = case.actual_output.lower()
    hits = sum(1 for kw in case.expected_keywords if kw.lower() in lowered)
    return round(hits / len(case.expected_keywords), 4)


def run_eval_gate(
    cases: Iterable[GoldenCase],
    min_pass_score: float = 0.8,
) -> Dict[str, object]:
    case_list = list(cases)
    scores: List[Dict[str, object]] = []
    for c in case_list:
        s = score_case(c)
        scores.append({"case_id": c.case_id, "score": s, "passed": s >= min_pass_score})
    avg_score = round(sum(float(x["score"]) for x in scores) / len(scores), 4) if scores else 0.0
    return {
        "passed": avg_score >= min_pass_score,
        "average_score": avg_score,
        "threshold": min_pass_score,
        "total_cases": len(scores),
        "cases": scores,
    }
