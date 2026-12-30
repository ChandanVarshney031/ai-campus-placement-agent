"""Empty-state audit catalog and component slot builders for list/table/chart pages.

Provides tailored titles, explanations, example previews, and primary CTAs for
every major list/table/chart surface so students never hit a bare 'No data' screen.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List


@dataclass(frozen=True)
class EmptyStateSpec:
    """Structured empty-state slot definition for a list, table, or chart view."""

    page_id: str
    title: str
    what_this_is: str
    why_it_matters: str
    example_preview: str
    cta_label: str
    cta_url: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


EMPTY_STATE_CATALOG: Dict[str, EmptyStateSpec] = {
    "tracker": EmptyStateSpec(
        page_id="tracker",
        title="No applications tracked yet",
        what_this_is="Your central pipeline for campus drives and off-campus roles.",
        why_it_matters="Tracking stages and deadlines prevents missed OAs and interviews.",
        example_preview="e.g. TCS Digital — Stage: Assessment — Due in 4 days",
        cta_label="Add First Application",
        cta_url="/jobs",
    ),
    "history": EmptyStateSpec(
        page_id="history",
        title="No resume analyses yet",
        what_this_is="A timeline of every ATS and skill-gap report you have run.",
        why_it_matters="Comparing versions shows whether your edits actually improve match score.",
        example_preview="e.g. Resume v2 — ATS Score: 82/100 (+11 vs v1)",
        cta_label="Run Sample Analysis",
        cta_url="/demo",
    ),
    "experiences": EmptyStateSpec(
        page_id="experiences",
        title="No interview experiences saved",
        what_this_is="Notes and real questions from drives you attended or bookmarked.",
        why_it_matters="Fresh debriefs turn every interview into reusable prep material.",
        example_preview="e.g. Amazon SDE-1 — 3 rounds, focus on Trees & Leadership Principles",
        cta_label="Browse Experiences",
        cta_url="/companies",
    ),
    "notifications": EmptyStateSpec(
        page_id="notifications",
        title="You are all caught up",
        what_this_is="Drive deadline reminders, streak nudges, and status updates.",
        why_it_matters="Alerts surface time-sensitive actions before they expire.",
        example_preview="e.g. Reminder: Submit Infosys SP registration by 6 PM today",
        cta_label="Explore Upcoming Drives",
        cta_url="/jobs",
    ),
    "vault": EmptyStateSpec(
        page_id="vault",
        title="Your document vault is empty",
        what_this_is="Quick-access storage for resumes, transcripts, and certificates.",
        why_it_matters="Having verified files ready saves stress on drive day.",
        example_preview="e.g. BTech_Transcript_Sem6.pdf — Verified",
        cta_label="Upload Resume",
        cta_url="/",
    ),
}


def get_empty_state_spec(page_id: str) -> Dict[str, Any]:
    """Return the tailored empty-state spec for a given page ID."""
    key = page_id.strip().lower()
    spec = EMPTY_STATE_CATALOG.get(key)
    if spec is None:
        return {
            "page_id": key or "default",
            "title": "Nothing here yet",
            "what_this_is": "This section fills up as you use placement prep tools.",
            "why_it_matters": "Completing your first step unlocks personalized insights.",
            "example_preview": "Try the interactive sample analysis to see a live preview.",
            "cta_label": "Try Demo Mode",
            "cta_url": "/demo",
        }
    return spec.to_dict()


def list_audited_pages() -> List[str]:
    """Return all page IDs covered by the empty-state audit catalog."""
    return sorted(EMPTY_STATE_CATALOG.keys())
