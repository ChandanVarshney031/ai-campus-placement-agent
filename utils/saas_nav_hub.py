"""SaaS-style 6-item primary navigation and searchable tool-hub registry.

Consolidates the long tail of placement tools behind 6 clean primary nav
sections (`Dashboard`, `Resume & Profile`, `Practice`, `Applications`,
`Insights`, `Help`) so every tool stays reachable in <=2 clicks.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


PRIMARY_NAV_ITEMS: List[Dict[str, str]] = [
    {"id": "dashboard", "label": "Dashboard", "url": "/dashboard"},
    {"id": "resume", "label": "Resume & Profile", "url": "/hub/resume"},
    {"id": "practice", "label": "Practice", "url": "/hub/practice"},
    {"id": "applications", "label": "Applications", "url": "/hub/applications"},
    {"id": "insights", "label": "Insights", "url": "/hub/insights"},
    {"id": "help", "label": "Help", "url": "/hub/help"},
]


@dataclass(frozen=True)
class HubToolEntry:
    """Single tool entry displayed inside one of the 6 primary hub pages."""

    tool_id: str
    label: str
    hub_id: str
    url: str
    category: str
    description: str = ""
    keywords: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


TOOL_HUB_REGISTRY: List[HubToolEntry] = [
    HubToolEntry("resume_analyzer", "Resume Analyzer", "resume", "/", "Core", "ATS check & skill gap report.", ["ats", "cv", "resume"]),
    HubToolEntry("resume_diff", "Resume Version Diff", "resume", "/resume-diff", "Editing", "Compare two resume versions.", ["diff", "compare"]),
    HubToolEntry("portfolio_audit", "Portfolio Audit", "resume", "/portfolio-audit", "Profile", "Review portfolio & GitHub links.", ["github", "portfolio"]),
    HubToolEntry("mock_interview", "Mock Interview", "practice", "/interview", "Interviews", "AI-guided technical & HR mock interviews.", ["mock", "hr"]),
    HubToolEntry("coding_practice", "Coding Practice", "practice", "/coding-practice", "Technical", "DSA & timed coding drills.", ["dsa", "code"]),
    HubToolEntry("aptitude", "Aptitude Trainer", "practice", "/aptitude", "Quantitative", "Speed math and reasoning drills.", ["quant", "verbal"]),
    HubToolEntry("tracker", "Application Tracker", "applications", "/tracker", "Tracking", "Track stages, deadlines & follow-ups.", ["jobs", "pipeline"]),
    HubToolEntry("jobs", "Campus Job Board", "applications", "/jobs", "Discovery", "Browse campus & off-campus roles.", ["drives", "openings"]),
    HubToolEntry("companies", "Company Prep Guides", "applications", "/companies", "Prep", "Eligibility and interview guides.", ["eligibility", "prep"]),
    HubToolEntry("history", "Analysis History", "insights", "/history", "Reports", "Review past readiness analyses.", ["reports", "scores"]),
    HubToolEntry("streaks", "Streaks & Goals", "insights", "/streaks", "Habits", "Daily prep streak analytics.", ["habits", "goals"]),
    HubToolEntry("knowledge_base", "Knowledge Base", "help", "/knowledge-base", "Guides", "FAQs and placement playbooks.", ["faq", "docs"]),
]


def get_primary_nav() -> List[Dict[str, str]]:
    """Return the <=7 SaaS-style primary navigation items."""
    return [dict(item) for item in PRIMARY_NAV_ITEMS]


def list_hub_tools(
    hub_id: Optional[str] = None,
    category: Optional[str] = None,
    query: str = "",
    recently_used_ids: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Filter and sort hub tools by hub, category, search query, and recency."""
    hub_filter = hub_id.strip().lower() if hub_id else ""
    cat_filter = category.strip().lower() if category else ""
    q = query.strip().lower()
    recent_rank = {tid: idx for idx, tid in enumerate(recently_used_ids or [])}

    matches: List[HubToolEntry] = []
    for entry in TOOL_HUB_REGISTRY:
        if hub_filter and entry.hub_id.lower() != hub_filter:
            continue
        if cat_filter and entry.category.lower() != cat_filter:
            continue
        if q:
            haystack = " ".join([entry.label, entry.category, entry.description, *entry.keywords]).lower()
            if q not in haystack:
                continue
        matches.append(entry)

    matches.sort(key=lambda e: (recent_rank.get(e.tool_id, 9999), e.category, e.label))
    return [m.to_dict() for m in matches]
