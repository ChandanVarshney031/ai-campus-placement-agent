"""Feynman 'explain-back' concept checker for self-testing comprehension.

Checks a student's plain-language explanation against required core concepts
and flags missing pieces to guide follow-up study.
"""

from __future__ import annotations

from typing import Any, Dict, List


def evaluate_feynman_explanation(
    explanation: str,
    required_concepts: List[str],
) -> Dict[str, Any]:
    """Compare an explanation against required concepts and compute mastery score."""
    lower = (explanation or "").lower()
    cleaned = [c.strip() for c in required_concepts if c.strip()]
    covered = [c for c in cleaned if c.lower() in lower]
    missing = [c for c in cleaned if c.lower() not in lower]
    score = round((len(covered) / len(cleaned)) * 100.0, 1) if cleaned else 100.0
    return {
        "mastery_score_pct": score,
        "covered_concepts": covered,
        "missing_concepts": missing,
        "complete": len(missing) == 0,
    }
