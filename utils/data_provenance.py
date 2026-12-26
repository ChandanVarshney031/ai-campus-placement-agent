"""Provenance and freshness badge helper for company eligibility and CTC data.

Flags stale dataset entries older than the configured threshold so students
see clear 'data as of' labels.
"""

from __future__ import annotations

from datetime import date
from typing import Dict


def build_provenance_badge(
    source: str,
    as_of_iso: str,
    confidence: str = "community",
    stale_after_days: int = 365,
    today: date | None = None,
) -> Dict[str, object]:
    """Return provenance metadata and a staleness warning flag."""
    ref = today or date.today()
    try:
        as_of_dt = date.fromisoformat(as_of_iso.strip())
        age_days = (ref - as_of_dt).days
        is_stale = age_days > stale_after_days
    except ValueError:
        age_days = -1
        is_stale = True
    return {
        "source": source.strip() or "unknown",
        "as_of": as_of_iso.strip(),
        "confidence": confidence.strip().lower(),
        "age_days": age_days,
        "is_stale": is_stale,
    }
