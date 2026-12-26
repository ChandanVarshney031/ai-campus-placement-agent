"""Sandboxed coding-problem judge result evaluation helpers.

Compares expected vs actual test-case outputs and produces pass/fail verdicts
with resource-limit status fields.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class TestCaseResult:
    case_id: str
    passed: bool
    runtime_ms: float
    timed_out: bool = False
    is_hidden: bool = False


def evaluate_submission(results: List[TestCaseResult]) -> Dict[str, object]:
    """Summarize coding submission test-case results into a judge verdict."""
    if not results:
        return {"verdict": "no_tests", "passed": 0, "total": 0, "score_pct": 0.0}
    total = len(results)
    passed = sum(1 for r in results if r.passed and not r.timed_out)
    any_timeout = any(r.timed_out for r in results)
    if any_timeout:
        verdict = "TLE"
    elif passed == total:
        verdict = "AC"
    else:
        verdict = "WA"
    return {
        "verdict": verdict,
        "passed": passed,
        "total": total,
        "score_pct": round((passed / total) * 100.0, 2),
        "max_runtime_ms": round(max(r.runtime_ms for r in results), 2),
    }
