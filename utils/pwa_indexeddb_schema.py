"""Offline-first IndexedDB schema versioning and outbox mutation queue helpers.

Defines versioned store schemas and deterministic idempotent outbox queuing
for offline-first PWA practice flows.
"""

from __future__ import annotations

from typing import Any, Dict, List


INDEXEDDB_SCHEMA_VERSION = 2

STORE_DEFINITIONS: Dict[str, List[str]] = {
    "flashcards": ["id", "deck", "updated_at"],
    "tracker_cache": ["id", "stage", "deadline"],
    "mutation_outbox": ["mutation_id", "entity", "created_at"],
}


def enqueue_outbox_mutation(
    outbox: List[Dict[str, Any]],
    mutation_id: str,
    entity: str,
    payload: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Append an offline mutation to the outbox idempotently by mutation_id."""
    mid = mutation_id.strip()
    if any(item.get("mutation_id") == mid for item in outbox):
        return list(outbox)
    updated = list(outbox)
    updated.append(
        {
            "mutation_id": mid,
            "entity": entity.strip().lower(),
            "payload": dict(payload),
            "synced": False,
        }
    )
    return updated
