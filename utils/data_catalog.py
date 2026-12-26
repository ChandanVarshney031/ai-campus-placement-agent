"""Unified data-catalog loader with caching for data/*.json files.

Replaces ad-hoc json.load calls with a single cached registry interface.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict


class DataCatalog:
    """Cached loader for JSON catalogs stored under a data directory."""

    def __init__(self, data_dir: str | Path = "data") -> None:
        self._data_dir = Path(data_dir)
        self._cache: Dict[str, Any] = {}

    def get(self, name: str, default: Any = None) -> Any:
        """Load and cache data/<name>.json, returning default if missing."""
        key = name.strip().removesuffix(".json")
        if key in self._cache:
            return self._cache[key]
        path = self._data_dir / f"{key}.json"
        if not path.exists():
            return default
        data = json.loads(path.read_text(encoding="utf-8"))
        self._cache[key] = data
        return data

    def clear_cache(self) -> None:
        self._cache.clear()
