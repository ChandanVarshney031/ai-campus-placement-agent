"""Bulk action authorization validator for tracker and history items.

Ensures every item ID in a bulk operation belongs to the requesting user
before applying changes.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Set


def partition_authorized_ids(
    requested_ids: Iterable[str],
    owned_ids: Set[str],
) -> Dict[str, List[str]]:
    """Split requested bulk IDs into authorized and rejected lists."""
    authorized: List[str] = []
    rejected: List[str] = []
    seen: Set[str] = set()
    for item_id in requested_ids:
        clean = str(item_id).strip()
        if not clean or clean in seen:
            continue
        seen.add(clean)
        if clean in owned_ids:
            authorized.append(clean)
        else:
            rejected.append(clean)
    return {"authorized": authorized, "rejected": rejected}
