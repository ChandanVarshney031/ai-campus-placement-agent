"""Cohort-based discussion forum filtering helper with topic tagging."""
from __future__ import annotations

from typing import Dict, List


def filter_threads_by_tag(threads: List[Dict[str, object]], tag: str) -> List[Dict[str, object]]:
    target = tag.strip().lower()
    if not target:
        return list(threads)
    return [
        t for t in threads
        if target in {str(x).lower() for x in (t.get("tags") or ())}
    ]
