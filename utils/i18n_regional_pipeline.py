"""Regional Indian language i18n coverage checker (hi/ta/te/bn/mr).

Computes translation completeness percentages against base English keys.
"""

from __future__ import annotations

from typing import Any, Dict, Set


TARGET_INDIAN_LOCALES = ("hi", "ta", "te", "bn", "mr")


def compute_locale_coverage(
    base_keys: Set[str],
    translated_keys: Set[str],
    locale_code: str,
) -> Dict[str, Any]:
    """Calculate translation completeness and list missing keys for one locale."""
    total = len(base_keys)
    missing = sorted(base_keys - translated_keys)
    covered = total - len(missing)
    pct = round((covered / total) * 100.0, 1) if total > 0 else 100.0
    return {
        "locale": locale_code.strip().lower(),
        "total_keys": total,
        "covered_keys": covered,
        "missing_count": len(missing),
        "coverage_pct": pct,
        "missing_keys": missing,
    }
