"""Streak freeze and comeback recovery mechanics for practice retention.

Tracks earnable freeze tokens, applies graceful streak protection, and
returns encouraging comeback messages.
"""

from __future__ import annotations

from typing import Dict


def apply_streak_freeze(
    current_streak: int,
    freezes_available: int,
    missed_today: bool,
) -> Dict[str, object]:
    """Preserve a streak using an available freeze token or return a comeback prompt."""
    if not missed_today:
        return {
            "streak_days": current_streak,
            "freezes_available": freezes_available,
            "freeze_used": False,
            "message": "Streak active — keep going!",
        }
    if freezes_available > 0:
        return {
            "streak_days": current_streak,
            "freezes_available": freezes_available - 1,
            "freeze_used": True,
            "message": "Streak freeze applied! Complete a quick drill tomorrow to stay on track.",
        }
    return {
        "streak_days": 0,
        "freezes_available": 0,
        "freeze_used": False,
        "message": "Fresh start! Complete a 10-minute comeback quest to rebuild momentum.",
    }
