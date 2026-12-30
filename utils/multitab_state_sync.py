"""Cross-tab shared state reconciliation helper (last-write-wins + logout sync).

Standardizes BroadcastChannel/storage event payloads for streak counts,
notification badges, theme changes, and logout propagation.
"""

from __future__ import annotations

from typing import Any, Dict


SYNC_KEYS = ("theme", "streak_days", "unread_notifications", "auth_logged_out")


def merge_tab_event(
    local_state: Dict[str, Any],
    incoming_event: Dict[str, Any],
) -> Dict[str, Any]:
    """Apply an incoming cross-tab storage event using last-write-wins semantics."""
    key = str(incoming_event.get("key", "")).strip()
    if key not in SYNC_KEYS:
        return dict(local_state)

    updated = dict(local_state)
    if key == "auth_logged_out" and bool(incoming_event.get("value")):
        updated["auth_logged_out"] = True
        updated["unread_notifications"] = 0
        return updated

    local_ts = int(local_state.get(f"{key}_ts", 0) or 0)
    incoming_ts = int(incoming_event.get("timestamp", 0) or 0)
    if incoming_ts >= local_ts:
        updated[key] = incoming_event.get("value")
        updated[f"{key}_ts"] = incoming_ts
    return updated
