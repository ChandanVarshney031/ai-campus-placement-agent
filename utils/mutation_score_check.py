"""Mutation testing score threshold helper for scoring and eligibility engines.

Evaluates killed vs surviving mutant counts against a target mutation score.
"""

from __future__ import annotations

from typing import Dict


def evaluate_mutation_score(
    killed: int,
    survived: int,
    min_score_pct: float = 70.0,
) -> Dict[str, object]:
    """Compute mutation score percentage and threshold pass/fail status."""
    k = max(0, int(killed))
    s = max(0, int(survived))
    total = k + s
    score_pct = round((k / total) * 100.0, 2) if total > 0 else 0.0
    return {
        "killed": k,
        "survived": s,
        "total": total,
        "mutation_score_pct": score_pct,
        "passed": score_pct >= float(min_score_pct),
    }
