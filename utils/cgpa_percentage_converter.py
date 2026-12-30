"""CGPA and percentage normalization helper to eliminate form ambiguity."""
from __future__ import annotations

from typing import Dict


def normalize_academic_score(value: float, scale: str = "auto") -> Dict[str, object]:
    s = scale.strip().lower()
    if s == "cgpa_10" or (s == "auto" and value <= 10.0):
        cgpa = max(0.0, min(10.0, value))
        pct = round(cgpa * 9.5, 2)
        return {"detected_scale": "cgpa_10", "cgpa": round(cgpa, 2), "percentage": pct}
    pct = max(0.0, min(100.0, value))
    cgpa = round(pct / 9.5, 2)
    return {"detected_scale": "percentage", "cgpa": min(10.0, cgpa), "percentage": round(pct, 2)}
