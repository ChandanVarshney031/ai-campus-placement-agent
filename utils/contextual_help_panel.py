"""Contextual slide-over help panel content registry per tool page.

Provides inline tips, FAQs, and quick links tailored to each placement tool.
"""

from __future__ import annotations

from typing import Any, Dict, List


HELP_PANELS: Dict[str, Dict[str, Any]] = {
    "resume_analyzer": {
        "title": "Resume Analyzer Help",
        "tips": ["Upload a text-based PDF or DOCX under 2 MB.", "Paste a full JD for accurate keyword matching."],
        "faq_url": "/knowledge-base",
    },
    "tracker": {
        "title": "Application Tracker Help",
        "tips": ["Move cards as stages progress.", "Add deadlines to trigger reminder digests."],
        "faq_url": "/knowledge-base",
    },
}


def get_contextual_help(tool_id: str) -> Dict[str, Any]:
    """Return contextual help panel content for a given tool identifier."""
    key = (tool_id or "").strip().lower()
    return dict(
        HELP_PANELS.get(
            key,
            {
                "title": "Tool Help",
                "tips": ["Use the search bar or Knowledge Base for step-by-step guides."],
                "faq_url": "/knowledge-base",
            },
        )
    )
