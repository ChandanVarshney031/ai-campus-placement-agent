"""Contextual 'Report a problem on this page' payload builder and triage helper.

Auto-attaches page URL, tool name, locale, theme, and app version metadata
so bug reports arrive with actionable reproduction context.
"""

from __future__ import annotations

from datetime import datetime, timezone
import secrets
from typing import Any, Dict


REPORT_CATEGORIES = ("bug", "ui_layout", "content_error", "accessibility", "feature_request")


def create_contextual_bug_report(
    page_url: str,
    tool_name: str,
    description: str,
    category: str = "bug",
    locale: str = "en",
    theme: str = "system",
    app_version: str = "1.0.0",
) -> Dict[str, Any]:
    """Build a normalized contextual problem report ready for triage queues."""
    cat = category.strip().lower()
    if cat not in REPORT_CATEGORIES:
        cat = "bug"
    return {
        "report_id": f"RPT-{secrets.token_hex(4).upper()}",
        "category": cat,
        "page_url": page_url.strip(),
        "tool_name": tool_name.strip() or "unknown",
        "description": description.strip(),
        "context": {
            "locale": locale.strip().lower() or "en",
            "theme": theme.strip().lower() or "system",
            "app_version": app_version.strip(),
        },
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
