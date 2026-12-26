"""Storage backend abstraction descriptor for ephemeral vs Postgres modes.

Exposes explicit capability flags so callers do not branch on raw env vars.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class StorageCapabilities:
    backend: str
    supports_persistence: bool
    supports_transactions: bool


def detect_storage_capabilities(database_url: str = "") -> StorageCapabilities:
    """Return explicit StorageCapabilities based on the configured database URL."""
    url = database_url.strip().lower()
    if url.startswith(("postgres://", "postgresql://")):
        return StorageCapabilities(backend="postgres", supports_persistence=True, supports_transactions=True)
    return StorageCapabilities(backend="ephemeral_sqlite", supports_persistence=False, supports_transactions=True)
