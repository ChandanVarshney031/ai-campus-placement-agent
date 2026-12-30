"""Workplace-readiness templates for daily standups and weekly status reports."""
from __future__ import annotations

from typing import Dict, List


def format_standup(yesterday: str, today: str, blockers: str = "None") -> Dict[str, str]:
    return {
        "yesterday": yesterday.strip(),
        "today": today.strip(),
        "blockers": blockers.strip() or "None",
        "message": f"Yesterday: {yesterday.strip()}\nToday: {today.strip()}\nBlockers: {blockers.strip() or 'None'}",
    }


def format_status_report(completed: List[str], upcoming: List[str], risks: List[str] | None = None) -> Dict[str, object]:
    return {
        "completed": list(completed),
        "upcoming": list(upcoming),
        "risks": list(risks or ()),
    }
