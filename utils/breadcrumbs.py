"""Breadcrumb trail derivation and JSON-LD BreadcrumbList schema helpers.

Automatically generates navigation breadcrumbs from URL paths and emits
schema.org JSON-LD markup for SEO-friendly public pages.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List


SEGMENT_LABELS: Dict[str, str] = {
    "dashboard": "Dashboard",
    "practice": "Practice",
    "aptitude": "Aptitude",
    "interview": "Mock Interview",
    "companies": "Companies",
    "tracker": "Application Tracker",
    "jobs": "Job Board",
    "history": "History",
    "reports": "Reports",
    "settings": "Settings",
}


def build_breadcrumbs(
    path: str,
    include_home: bool = True,
) -> List[Dict[str, Any]]:
    """Derive breadcrumb items from a route path with current-page flag."""
    crumbs: List[Dict[str, Any]] = []
    if include_home:
        crumbs.append({"label": "Home", "url": "/", "is_current": False})

    parts = [p for p in path.strip("/").split("/") if p]
    accumulated = ""
    for idx, part in enumerate(parts):
        accumulated += f"/{part}"
        label = SEGMENT_LABELS.get(part.lower(), part.replace("-", " ").replace("_", " ").title())
        crumbs.append(
            {
                "label": label,
                "url": accumulated,
                "is_current": idx == len(parts) - 1,
            }
        )

    if not parts and crumbs:
        crumbs[0]["is_current"] = True
    return crumbs


def build_breadcrumb_jsonld(
    path: str,
    base_url: str = "https://ai-campus-placement-agent.vercel.app",
) -> str:
    """Emit schema.org JSON-LD BreadcrumbList markup for a given path."""
    root = base_url.rstrip("/")
    crumbs = build_breadcrumbs(path)
    items = [
        {
            "@type": "ListItem",
            "position": idx + 1,
            "name": c["label"],
            "item": f"{root}{c['url']}",
        }
        for idx, c in enumerate(crumbs)
    ]
    payload = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": items,
    }
    return json.dumps(payload, indent=2)
