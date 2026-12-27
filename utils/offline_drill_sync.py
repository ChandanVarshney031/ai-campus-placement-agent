"""PWA offline drill pack manifest and queued-result sync helpers.

Packages lightweight drill metadata for offline caching and deduplicates
queued practice submissions when connectivity returns.
"""

from __future__ import annotations

from typing import Dict, List


def deduplicate_sync_queue(queued_results: List[Dict[str, object]]) -> List[Dict[str, object]]:
    """Deduplicate offline drill results by result_id preserving first occurrence."""
    seen = set()
    unique: List[Dict[str, object]] = []
    for item in queued_results:
        rid = str(item.get("result_id", "")).strip()
        if not rid or rid in seen:
            continue
        seen.add(rid)
        unique.append(item)
    return unique
