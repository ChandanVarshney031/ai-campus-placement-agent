"""Search-result caching layer with tag-based invalidation on content change."""
from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any, Dict, Iterable, Set


@dataclass
class CacheEntry:
    value: Any
    expires_at: float
    tags: Set[str] = field(default_factory=set)


class SearchResultCache:
    def __init__(self, default_ttl_seconds: float = 300.0) -> None:
        self.default_ttl_seconds = default_ttl_seconds
        self._store: Dict[str, CacheEntry] = {}

    def set(self, key: str, value: Any, tags: Iterable[str] = (), ttl_seconds: float | None = None) -> None:
        ttl = self.default_ttl_seconds if ttl_seconds is None else max(0.0, ttl_seconds)
        self._store[key] = CacheEntry(value=value, expires_at=time.time() + ttl, tags=set(tags))

    def get(self, key: str) -> Any | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        if time.time() >= entry.expires_at:
            self._store.pop(key, None)
            return None
        return entry.value

    def invalidate_tag(self, tag: str) -> int:
        keys = [k for k, v in self._store.items() if tag in v.tags]
        for k in keys:
            self._store.pop(k, None)
        return len(keys)
