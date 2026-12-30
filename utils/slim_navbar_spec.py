"""Slim SaaS top-navbar specification collapsing mega-menus into <=7 items.

Defines the canonical top navigation bar backed by searchable hub pages
while keeping all existing tool URLs accessible in <=2 clicks.
"""

from __future__ import annotations

from typing import Dict, List


SLIM_TOP_NAV: List[Dict[str, str]] = [
    {"id": "dashboard", "label": "Dashboard", "url": "/dashboard"},
    {"id": "resume", "label": "Resume", "url": "/hub/resume"},
    {"id": "practice", "label": "Practice", "url": "/hub/practice"},
    {"id": "applications", "label": "Applications", "url": "/hub/applications"},
    {"id": "insights", "label": "Insights", "url": "/hub/insights"},
    {"id": "help", "label": "Help", "url": "/hub/help"},
]

MAX_TOP_NAV_ITEMS = 7


def get_slim_top_nav() -> List[Dict[str, str]]:
    """Return a copy of the canonical slim top navbar items."""
    return [dict(item) for item in SLIM_TOP_NAV]


def validate_nav_budget(items: List[Dict[str, str]] | None = None) -> Dict[str, object]:
    """Verify the top navigation bar stays within the <=7 item SaaS budget."""
    nav = items if items is not None else SLIM_TOP_NAV
    count = len(nav)
    return {
        "item_count": count,
        "max_allowed": MAX_TOP_NAV_ITEMS,
        "within_budget": count <= MAX_TOP_NAV_ITEMS,
    }
