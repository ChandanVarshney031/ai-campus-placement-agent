"""Feedback context capture and category routing helpers.

Normalizes auto-captured diagnostic context (URL, locale, theme, viewport)
and routes reports to bug, feature, or content triage queues.
"""

from __future__ import annotations

from typing import Dict, List


VALID_CATEGORIES = ("bug", "feature", "content", "other")


def build_feedback_payload(
    category: str,
    message: str,
    context: Dict[str, object] | None = None,
) -> Dict[str, object]:
    """Validate and normalize a structured feedback report with context."""
    cat = category.strip().lower()
    if cat not in VALID_CATEGORIES:
        cat = "other"
    ctx = dict(context or {})
    return {
        "category": cat,
        "message": message.strip(),
        "context": {
            "url": str(ctx.get("url", "")),
            "locale": str(ctx.get("locale", "en")),
            "theme": str(ctx.get("theme", "system")),
            "viewport": str(ctx.get("viewport", "")),
        },
        "has_message": bool(message.strip()),
    }
