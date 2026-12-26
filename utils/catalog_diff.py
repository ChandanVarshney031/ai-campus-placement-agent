"""JSON data catalog versioning and diff summary helpers.

Computes added/removed/modified entry keys between two versions of a catalog.
"""

from __future__ import annotations

from typing import Dict, List


def diff_catalog_entries(
    old_catalog: Dict[str, object],
    new_catalog: Dict[str, object],
) -> Dict[str, List[str]]:
    """Return added, removed, and modified top-level keys between two catalogs."""
    old_keys = set(old_catalog.keys())
    new_keys = set(new_catalog.keys())
    added = sorted(new_keys - old_keys)
    removed = sorted(old_keys - new_keys)
    modified = sorted(k for k in (old_keys & new_keys) if old_catalog[k] != new_catalog[k])
    return {"added": added, "removed": removed, "modified": modified}
