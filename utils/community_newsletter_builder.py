"""Community newsletter builder with curated highlight sections."""
from __future__ import annotations

from typing import Dict, List


def build_newsletter_digest(issue_number: int, highlights: List[Dict[str, str]]) -> Dict[str, object]:
    sections = [
        {"title": h.get("title", "Highlight"), "summary": h.get("summary", ""), "url": h.get("url", "")}
        for h in highlights
    ]
    return {
        "issue_number": issue_number,
        "subject": f"Placement Prep Weekly Digest #{issue_number}",
        "highlight_count": len(sections),
        "sections": sections,
    }
