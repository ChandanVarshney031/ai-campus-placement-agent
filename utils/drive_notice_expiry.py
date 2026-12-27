"""Drive notice expiry filtering and moderation status helpers.

Filters out stale user-contributed drive notices past their valid_until date.
"""

from __future__ import annotations

from datetime import date
from typing import Dict, List


def filter_active_notices(
    notices: List[Dict[str, object]],
    today: date | None = None,
) -> List[Dict[str, object]]:
    """Return only verified notices whose valid_until date has not passed."""
    ref = today or date.today()
    active: List[Dict[str, object]] = []
    for notice in notices:
        if not bool(notice.get("verified", False)):
            continue
        raw_date = str(notice.get("valid_until", "")).strip()
        try:
            valid_until = date.fromisoformat(raw_date)
        except ValueError:
            continue
        if valid_until >= ref:
            active.append(notice)
    return active
