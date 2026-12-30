"""Offline-first mobile sync conflict detection and resolution helpers.

Compares local and server entity versions to detect concurrent edits and
produces structured conflict records for user-facing resolution UI.
"""

from __future__ import annotations

from typing import Any, Dict


def detect_sync_conflict(
    entity_id: str,
    local_version: int,
    server_version: int,
    local_data: Dict[str, Any],
    server_data: Dict[str, Any],
) -> Dict[str, Any]:
    """Detect whether a local offline edit conflicts with a newer server revision."""
    has_conflict = int(server_version) > int(local_version) and local_data != server_data
    return {
        "entity_id": entity_id,
        "has_conflict": has_conflict,
        "local_version": int(local_version),
        "server_version": int(server_version),
        "resolution_options": ["keep_local", "keep_server"] if has_conflict else [],
        "local_data": dict(local_data),
        "server_data": dict(server_data),
    }


def resolve_sync_conflict(
    conflict: Dict[str, Any],
    choice: str = "keep_server",
) -> Dict[str, Any]:
    """Resolve a detected sync conflict using the user's chosen version."""
    selected = choice.strip().lower()
    if selected == "keep_local":
        return {"winner": "local", "data": dict(conflict.get("local_data", {}))}
    return {"winner": "server", "data": dict(conflict.get("server_data", {}))}
