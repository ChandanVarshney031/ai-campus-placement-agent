"""PWA home-screen shortcuts and glanceable widget payload builders.

Provides manifest-compatible app shortcuts and lightweight JSON payloads for
streak, daily mission, and practice-minute widgets.
"""

from __future__ import annotations

from typing import Any, Dict, List


def get_pwa_shortcuts() -> List[Dict[str, str]]:
    """Return manifest-compatible shortcuts for quick mobile access."""
    return [
        {"name": "Start 5-Min Drill", "short_name": "Quick Drill", "url": "/aptitude"},
        {"name": "Log Application", "short_name": "Add Job", "url": "/tracker"},
        {"name": "Try Demo Analysis", "short_name": "Demo", "url": "/demo"},
    ]


def build_widget_snapshot(
    streak_days: int,
    daily_mission: str,
    minutes_practiced_today: int,
) -> Dict[str, Any]:
    """Build a compact JSON payload for glanceable home-screen widgets."""
    return {
        "streak_days": max(0, int(streak_days)),
        "daily_mission": daily_mission.strip() or "Complete 1 quick practice drill",
        "minutes_practiced_today": max(0, int(minutes_practiced_today)),
        "deep_link": "/dashboard",
    }
