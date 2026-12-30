"""Password strength meter and requirements checklist evaluator.

Computes a 0-4 strength score, checklist pass/fail flags, and estimated
feedback tips without ever logging or storing raw passwords.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List


def evaluate_password_strength(password: str) -> Dict[str, Any]:
    """Evaluate password strength on a 0-4 scale with requirement checks."""
    pw = password or ""
    checks = {
        "min_length_8": len(pw) >= 8,
        "has_uppercase": bool(re.search(r"[A-Z]", pw)),
        "has_lowercase": bool(re.search(r"[a-z]", pw)),
        "has_digit": bool(re.search(r"\d", pw)),
        "has_symbol": bool(re.search(r"[^A-Za-z0-9]", pw)),
    }
    passed_count = sum(1 for ok in checks.values() if ok)
    score = min(4, max(0, passed_count - 1 if len(pw) < 12 else passed_count))
    labels = ("Very Weak", "Weak", "Fair", "Good", "Strong")

    tips: List[str] = []
    if not checks["min_length_8"]:
        tips.append("Use at least 8 characters (12+ recommended).")
    if not checks["has_uppercase"] or not checks["has_lowercase"]:
        tips.append("Mix uppercase and lowercase letters.")
    if not checks["has_digit"]:
        tips.append("Add at least one number.")
    if not checks["has_symbol"]:
        tips.append("Add a special character (e.g. ! @ # $).")

    return {
        "score": score,
        "label": labels[score],
        "checks": checks,
        "tips": tips,
    }
