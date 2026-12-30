"""Post-delete focus-target resolution helpers for accessible lists and tables.

Determines the logical next keyboard focus target after deleting an item
(next sibling -> previous sibling -> parent container / undo toast).
"""

from __future__ import annotations

from typing import Dict, List


def resolve_post_delete_focus(
    item_ids: List[str],
    deleted_id: str,
    fallback_container_id: str = "main-list",
) -> Dict[str, str]:
    """Return the DOM element ID that should receive focus after deletion."""
    if deleted_id not in item_ids:
        return {"focus_target_id": fallback_container_id, "reason": "fallback"}
    idx = item_ids.index(deleted_id)
    remaining = [i for i in item_ids if i != deleted_id]
    if not remaining:
        return {"focus_target_id": fallback_container_id, "reason": "empty_list"}
    if idx < len(remaining):
        return {"focus_target_id": remaining[idx], "reason": "next_item"}
    return {"focus_target_id": remaining[-1], "reason": "previous_item"}
