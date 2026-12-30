"""Real-time presence room state helpers for shared checklists and drafts.

Tracks active participants in a room with privacy-first defaults (cursor
coordinates omitted unless explicitly opted in).
"""

from __future__ import annotations

from typing import Any, Dict, List


def build_presence_snapshot(
    members: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Return privacy-safe presence entries omitting cursors unless opted in."""
    snapshot: List[Dict[str, Any]] = []
    for member in members:
        entry: Dict[str, Any] = {
            "user_id": str(member.get("user_id", "")).strip(),
            "display_name": str(member.get("display_name", "Anonymous")).strip(),
            "active": bool(member.get("active", True)),
        }
        if bool(member.get("share_cursor", False)) and "cursor" in member:
            entry["cursor"] = member["cursor"]
        snapshot.append(entry)
    return snapshot
