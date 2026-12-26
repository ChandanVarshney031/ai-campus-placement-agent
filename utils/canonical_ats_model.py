"""Canonical ATS scoring facade combining named sub-scores into one model.

Provides a single weighted ATS score calculation with transparent sub-score
breakdown so related tools return consistent numbers.
"""

from __future__ import annotations

from typing import Dict


ATS_SUBSCORE_WEIGHTS: Dict[str, float] = {
    "keywords": 0.40,
    "bullets": 0.25,
    "formatting": 0.20,
    "quantification": 0.15,
}


def compute_canonical_ats_score(subscores: Dict[str, float]) -> Dict[str, object]:
    """Compute weighted canonical ATS score (0-100) from named sub-scores."""
    normalized: Dict[str, float] = {}
    total = 0.0
    for key, weight in ATS_SUBSCORE_WEIGHTS.items():
        val = min(100.0, max(0.0, float(subscores.get(key, 0.0))))
        normalized[key] = round(val, 2)
        total += val * weight
    return {
        "overall_score": round(total, 2),
        "subscores": normalized,
        "weights": dict(ATS_SUBSCORE_WEIGHTS),
    }
