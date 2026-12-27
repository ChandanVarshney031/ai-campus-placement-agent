"""Score and CGPA invariant validators for property-based testing.

Normalizes CGPA across 4/10/100 scales and clamps scores strictly to [0, 100].
"""

from __future__ import annotations


def clamp_score(value: float) -> float:
    """Clamp any numeric score strictly into the closed interval [0.0, 100.0]."""
    return round(min(100.0, max(0.0, float(value))), 2)


def normalize_cgpa(value: float, scale: float = 10.0) -> float:
    """Convert CGPA from a given scale (e.g. 4.0, 10.0, 100.0) to a 0-100 percentage."""
    if scale <= 0:
        return 0.0
    return clamp_score((float(value) / float(scale)) * 100.0)
