"""Duplicate session-warning banner detector and singleton guard helper.

Audits rendered HTML for duplicate `#session-warning` or `#inactivityWarningBanner`
elements and deduplicates repeated banner markup.
"""

from __future__ import annotations

import re
from typing import Any, Dict


SESSION_BANNER_RE = re.compile(
    r'id=["\'](session-warning|inactivityWarningBanner)["\']',
    re.IGNORECASE,
)


def count_session_warning_banners(html_text: str) -> int:
    """Count occurrences of session/inactivity warning banner IDs in HTML."""
    return len(SESSION_BANNER_RE.findall(html_text or ""))


def audit_duplicate_session_banners(html_text: str) -> Dict[str, Any]:
    """Report whether rendered HTML contains duplicate session-warning banners."""
    matches = SESSION_BANNER_RE.findall(html_text or "")
    count = len(matches)
    return {
        "banner_count": count,
        "has_duplicates": count > 1,
        "matched_ids": matches,
        "ok": count <= 1,
    }
