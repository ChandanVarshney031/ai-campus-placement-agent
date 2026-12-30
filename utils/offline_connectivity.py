"""Offline/poor-connectivity queue helper for safe mutations.

Buffers save/favorite mutations while offline and flushes them in order on
reconnect without duplicating identical actions.
"""

from __future__ import annotations

from typing import Any, Dict, List


def enqueue_offline_action(
    queue: List[Dict[str, Any]],
    action_id: str,
    action_type: str,
    payload: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Append a mutation to the offline queue unless action_id is already queued."""
    clean_id = action_id.strip()
    if any(item.get("action_id") == clean_id for item in queue):
        return list(queue)
    updated = list(queue)
    updated.append(
        {
            "action_id": clean_id,
            "action_type": action_type.strip(),
            "payload": dict(payload),
        }
    )
    return updated


def get_connectivity_banner(is_online: bool, queued_count: int = 0) -> Dict[str, Any]:
    """Return banner visibility and message based on connectivity and queue depth."""
    if is_online and queued_count <= 0:
        return {"visible": False, "message": ""}
    if is_online and queued_count > 0:
        return {"visible": True, "message": f"Back online — syncing {queued_count} queued change(s)."}
    return {"visible": True, "message": "You're offline — changes will sync when your connection returns."}
