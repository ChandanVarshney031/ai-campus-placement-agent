"""Interactive product tour step definitions for key placement tools.

Provides structured driver.js-compatible tour configs with CSS selectors,
titles, and concise descriptions.
"""

from __future__ import annotations

from typing import Any, Dict, List


TOOL_TOURS: Dict[str, List[Dict[str, str]]] = {
    "resume_analyzer": [
        {"element": "#uploadArea", "title": "Upload Resume", "description": "Drop your PDF or DOCX resume here."},
        {"element": "#jdInput", "title": "Target JD", "description": "Paste the job description to measure skill match."},
        {"element": "#analyzeBtn", "title": "Run Analysis", "description": "Generate your ATS score and action plan."},
    ],
    "tracker": [
        {"element": "#addAppBtn", "title": "Add Application", "description": "Log a new campus drive or job opening."},
        {"element": "#stageBoard", "title": "Track Progress", "description": "Update stages from Saved to Offer."},
    ],
}


def get_tool_tour_steps(tool_id: str) -> List[Dict[str, str]]:
    """Return ordered interactive tour steps for a tool page."""
    return [dict(step) for step in TOOL_TOURS.get((tool_id or "").strip().lower(), [])]
