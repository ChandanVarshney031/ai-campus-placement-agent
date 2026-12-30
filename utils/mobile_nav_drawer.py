"""Searchable mobile navigation drawer configuration and filtering helpers.

Provides grouped mobile drawer sections matching hub pages, recent-tools
tracking, and instant search filtering designed for 360px viewports.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


MOBILE_DRAWER_GROUPS: List[Dict[str, Any]] = [
    {
        "group_id": "core",
        "label": "Quick Actions",
        "items": [
            {"id": "dashboard", "label": "Dashboard", "url": "/dashboard"},
            {"id": "analyze", "label": "Analyze Resume", "url": "/"},
            {"id": "demo", "label": "Sample Analysis", "url": "/demo"},
        ],
    },
    {
        "group_id": "practice",
        "label": "Practice & Prep",
        "items": [
            {"id": "interview", "label": "Mock Interview", "url": "/interview"},
            {"id": "coding", "label": "Coding Practice", "url": "/coding-practice"},
            {"id": "aptitude", "label": "Aptitude Trainer", "url": "/aptitude"},
        ],
    },
    {
        "group_id": "applications",
        "label": "Applications & Drives",
        "items": [
            {"id": "tracker", "label": "Application Tracker", "url": "/tracker"},
            {"id": "jobs", "label": "Campus Job Board", "url": "/jobs"},
            {"id": "companies", "label": "Company Prep Guides", "url": "/companies"},
        ],
    },
    {
        "group_id": "insights",
        "label": "Insights & Help",
        "items": [
            {"id": "history", "label": "Analysis History", "url": "/history"},
            {"id": "streaks", "label": "Streaks & Goals", "url": "/streaks"},
            {"id": "kb", "label": "Knowledge Base", "url": "/knowledge-base"},
        ],
    },
]


def build_mobile_drawer(
    query: str = "",
    recent_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Return filtered mobile drawer groups plus optional recent-tools section."""
    q = query.strip().lower()
    all_items: Dict[str, Dict[str, str]] = {}
    filtered_groups: List[Dict[str, Any]] = []

    for group in MOBILE_DRAWER_GROUPS:
        matched: List[Dict[str, str]] = []
        for item in group["items"]:
            all_items[item["id"]] = dict(item)
            if not q or q in item["label"].lower() or q in item["id"].lower():
                matched.append(dict(item))
        if matched:
            filtered_groups.append(
                {
                    "group_id": group["group_id"],
                    "label": group["label"],
                    "items": matched,
                }
            )

    recents: List[Dict[str, str]] = []
    if not q and recent_ids:
        for rid in recent_ids[:5]:
            if rid in all_items:
                recents.append(all_items[rid])

    return {
        "query": query.strip(),
        "recent_items": recents,
        "groups": filtered_groups,
        "total_results": sum(len(g["items"]) for g in filtered_groups),
    }
