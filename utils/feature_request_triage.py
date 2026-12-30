"""Feature-request triage automation linking requests to issues and roadmap."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List, Dict, Tuple


KEYWORD_THEMES: Dict[str, Tuple[str, ...]] = {
    "placement-drives": ("drive", "eligibility", "shortlist", "campus", "placement"),
    "interview-prep": ("interview", "mock", "hr", "gd", "question", "voice"),
    "analytics": ("analytics", "streak", "dashboard", "metric", "report", "fsrs"),
    "accessibility": ("screen-reader", "aria", "a11y", "keyboard", "wcag"),
    "integrations": ("slack", "discord", "calendar", "webhook", "lti", "email"),
}


@dataclass
class FeatureRequest:
    request_id: str
    title: str
    description: str
    votes: int = 1
    labels: List[str] = field(default_factory=list)


@dataclass
class TriageResult:
    request_id: str
    theme: str
    priority: str
    roadmap_quarter: str
    matched_issue: int | None = None


def classify_theme(text: str) -> str:
    lowered = text.lower()
    best_theme = "general"
    best_hits = 0
    for theme, keywords in KEYWORD_THEMES.items():
        hits = sum(1 for kw in keywords if kw in lowered)
        if hits > best_hits:
            best_hits = hits
            best_theme = theme
    return best_theme


def score_priority(votes: int, labels: Iterable[str]) -> str:
    label_set = {lbl.lower() for lbl in labels}
    if votes >= 25 or "blocker" in label_set or "urgent" in label_set:
        return "P1"
    if votes >= 10 or "high" in label_set:
        return "P2"
    return "P3"


def triage_request(req: FeatureRequest, existing_issues: Dict[int, str] | None = None) -> TriageResult:
    combined = f"{req.title} {req.description}"
    theme = classify_theme(combined)
    priority = score_priority(req.votes, req.labels)
    quarter = "Q1" if priority == "P1" else ("Q2" if priority == "P2" else "Backlog")

    matched_issue = None
    if existing_issues:
        req_tokens = set(req.title.lower().split())
        best_overlap = 0
        for issue_num, issue_title in existing_issues.items():
            overlap = len(req_tokens & set(issue_title.lower().split()))
            if overlap >= 2 and overlap > best_overlap:
                best_overlap = overlap
                matched_issue = issue_num

    return TriageResult(
        request_id=req.request_id,
        theme=theme,
        priority=priority,
        roadmap_quarter=quarter,
        matched_issue=matched_issue,
    )
