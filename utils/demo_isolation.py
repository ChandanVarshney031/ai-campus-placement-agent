"""Per-visitor isolation helpers for anonymous demo mode on serverless hosts (#2768)."""

from __future__ import annotations

import secrets
from typing import MutableMapping

DEMO_TENANT_KEY = "demo_tenant_id"


def get_or_create_demo_tenant_id(session_store: MutableMapping[str, object]) -> str:
    """Returns an isolated opaque tenant ID unique to the current anonymous session."""
    existing = str(session_store.get(DEMO_TENANT_KEY) or "").strip()
    if existing.startswith("demo_") and len(existing) >= 16:
        return existing
    tenant_id = f"demo_{secrets.token_hex(12)}"
    session_store[DEMO_TENANT_KEY] = tenant_id
    return tenant_id


def build_scoped_demo_key(session_store: MutableMapping[str, object], logical_key: str) -> str:
    """Namespaces a storage/cache key by the visitor's isolated demo tenant ID."""
    tenant = get_or_create_demo_tenant_id(session_store)
    clean_key = str(logical_key or "").strip().lstrip("/")
    return f"{tenant}:{clean_key}"
