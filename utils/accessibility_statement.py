"""Accessibility statement metadata documenting WCAG conformance and known gaps."""
from __future__ import annotations

from typing import Dict


def get_accessibility_statement(last_reviewed: str = "2026-12-29") -> Dict[str, object]:
    return {
        "standard": "WCAG 2.1 Level AA",
        "status": "partially_conformant",
        "last_reviewed": last_reviewed,
        "known_gaps": [
            "Legacy chart canvases may require tabular fallback summaries.",
            "Some third-party embedded widgets have limited keyboard navigation.",
        ],
    }
