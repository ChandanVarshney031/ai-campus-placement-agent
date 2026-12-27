"""Contextual empty-state config builder for placement preparation tool pages.

Provides standardized empty-state copy, primary CTA, and optional demo loader
metadata so first-time users always have a clear next step.
"""

from __future__ import annotations

from typing import Dict


DEFAULT_EMPTY_STATES: Dict[str, Dict[str, str]] = {
    "history": {
        "title": "No analyses yet",
        "description": "Upload a resume or try the sample analysis to see your readiness report.",
        "cta_label": "Try Sample Analysis",
        "cta_url": "/demo",
    },
    "tracker": {
        "title": "Your application tracker is empty",
        "description": "Save a campus drive or job description to start tracking stages and deadlines.",
        "cta_label": "Browse Campus Jobs",
        "cta_url": "/jobs",
    },
    "roadmap": {
        "title": "No learning roadmap generated",
        "description": "Run a skill-gap check to build a personalized 6-week prep plan.",
        "cta_label": "Start Skill Gap Analysis",
        "cta_url": "/",
    },
}


def get_empty_state(tool_key: str) -> Dict[str, str]:
    """Return standardized empty-state metadata for a given tool page."""
    return dict(
        DEFAULT_EMPTY_STATES.get(
            tool_key.strip().lower(),
            {
                "title": "Nothing here yet",
                "description": "Get started by running your first session or loading demo data.",
                "cta_label": "Try Demo Mode",
                "cta_url": "/demo",
            },
        )
    )
