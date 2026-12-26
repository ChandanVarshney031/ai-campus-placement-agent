"""Personalized 'what changed' email digest delta builder.

Computes per-user digest highlights (new notices, deadline countdowns, streak
status, roadmap progress) while respecting notification opt-in preferences.
"""

from __future__ import annotations

from typing import Dict, List


def build_digest_delta(
    new_notices: List[str],
    expiring_deadlines: List[str],
    streak_days: int,
    roadmap_progress_pct: float,
    email_opt_in: bool = True,
) -> Dict[str, object]:
    """Build a personalized digest payload or suppress if user opted out."""
    if not email_opt_in:
        return {"send": False, "reason": "opted_out", "sections": {}}

    has_updates = bool(new_notices or expiring_deadlines)
    return {
        "send": has_updates,
        "reason": "updates_available" if has_updates else "no_changes",
        "sections": {
            "new_notices": list(new_notices),
            "expiring_deadlines": list(expiring_deadlines),
            "streak_days": max(0, int(streak_days)),
            "roadmap_progress_pct": round(min(100.0, max(0.0, float(roadmap_progress_pct))), 1),
        },
    }
