"""Email unsubscribe preferences and RFC-8058 List-Unsubscribe header helpers.

Enforces suppression-list checks and per-category opt-in flags across all
outbound email paths.
"""

from __future__ import annotations

from typing import Dict, Set


def build_rfc8058_headers(unsubscribe_url: str) -> Dict[str, str]:
    """Return RFC-8058 one-click unsubscribe email headers."""
    clean_url = unsubscribe_url.strip()
    return {
        "List-Unsubscribe": f"<{clean_url}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }


def can_send_email(
    recipient: str,
    category: str,
    preferences: Dict[str, bool],
    suppression_list: Set[str] | None = None,
) -> Dict[str, object]:
    """Determine whether an outbound email is allowed under preferences & suppression."""
    addr = (recipient or "").strip().lower()
    if suppression_list and addr in {s.strip().lower() for s in suppression_list}:
        return {"allowed": False, "reason": "suppressed"}
    cat = (category or "digest").strip().lower()
    if cat == "security":
        return {"allowed": True, "reason": "transactional_security"}
    if not preferences.get(cat, False):
        return {"allowed": False, "reason": "category_opted_out"}
    return {"allowed": True, "reason": "opted_in"}
