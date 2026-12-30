"""Job-description quality gate warnings before running AI analysis."""
from __future__ import annotations

from typing import Dict, List


def evaluate_jd_quality(jd_text: str) -> Dict[str, object]:
    cleaned = jd_text.strip()
    words = cleaned.split()
    warnings: List[str] = []
    if len(words) < 40:
        warnings.append("jd_too_short")
    lowered = cleaned.lower()
    if not any(k in lowered for k in ("responsibilit", "require", "qualif", "skill")):
        warnings.append("missing_requirements_section")
    return {
        "word_count": len(words),
        "ready_for_analysis": len(warnings) == 0,
        "warnings": warnings,
    }
