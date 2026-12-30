"""Screen-time and digital-balance ratio analytics helpers.

Computes study-to-entertainment balance ratios and gentle non-shaming nudges.
"""

from __future__ import annotations

from typing import Any, Dict


def evaluate_digital_balance(
    study_minutes: int,
    entertainment_minutes: int,
) -> Dict[str, Any]:
    """Compute study vs entertainment screen-time ratio and supportive feedback."""
    study = max(0, int(study_minutes))
    ent = max(0, int(entertainment_minutes))
    total = study + ent
    study_pct = round((study / total) * 100.0, 1) if total > 0 else 0.0
    if study_pct >= 65.0:
        nudge = "Great balance today — keep protecting your focused study blocks."
    elif study_pct >= 40.0:
        nudge = "Solid effort. Try one extra 25-minute focus session tomorrow."
    else:
        nudge = "Small steps count — pick a quick 10-minute drill to build momentum."
    return {
        "study_minutes": study,
        "entertainment_minutes": ent,
        "study_share_pct": study_pct,
        "nudge": nudge,
    }
