"""GitHub repository to resume project entry formatter.

Converts GitHub repo metadata into structured resume project drafts and
flags stale repositories.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List


def repo_to_resume_project(repo: Dict[str, object], stale_days: int = 365) -> Dict[str, object]:
    """Format a GitHub repo payload into a structured resume project draft."""
    name = str(repo.get("name", "")).strip()
    description = str(repo.get("description", "") or "").strip()
    language = str(repo.get("language", "") or "Multiple").strip()
    stars = int(repo.get("stargazers_count", 0) or 0)
    updated_at = str(repo.get("updated_at", "") or "")

    is_stale = False
    if updated_at:
        try:
            dt = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
            is_stale = (datetime.now(timezone.utc) - dt).days > stale_days
        except ValueError:
            is_stale = False

    return {
        "title": name,
        "summary": description or f"Built using {language}.",
        "tech_stack": [language] if language else [],
        "stars": stars,
        "is_stale": is_stale,
    }
