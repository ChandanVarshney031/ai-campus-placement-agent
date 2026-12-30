"""In-app changelog widget and release-notes feed helpers."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List, Set


@dataclass(frozen=True)
class ChangelogEntry:
    version: str
    title: str
    summary: str
    category: str = "feature"
    released_at: str = ""
    tags: tuple[str, ...] = field(default_factory=tuple)


def filter_entries(
    entries: Iterable[ChangelogEntry],
    category: str | None = None,
    limit: int = 20,
) -> List[ChangelogEntry]:
    result = [
        e for e in entries
        if category is None or e.category.lower() == category.lower()
    ]
    result.sort(key=lambda e: e.released_at, reverse=True)
    return result[: max(0, limit)]


def unread_count(entries: Iterable[ChangelogEntry], seen_versions: Set[str]) -> int:
    return sum(1 for e in entries if e.version not in seen_versions)


def serialize_feed(entries: Iterable[ChangelogEntry], seen_versions: Set[str] | None = None) -> dict:
    seen = seen_versions or set()
    items = list(entries)
    return {
        "unread_count": unread_count(items, seen),
        "entries": [
            {
                "version": e.version,
                "title": e.title,
                "summary": e.summary,
                "category": e.category,
                "released_at": e.released_at,
                "tags": list(e.tags),
                "read": e.version in seen,
            }
            for e in items
        ],
    }
