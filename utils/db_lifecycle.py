"""Serverless database connection URL inspection and pooler helpers.

Validates Postgres/SQLite connection URLs and checks for recommended pooler
parameters in serverless environments.
"""

from __future__ import annotations

from typing import Dict, List
from urllib.parse import urlparse


def inspect_db_url(database_url: str) -> Dict[str, object]:
    """Inspect a database URL and return dialect and serverless pooling recommendations."""
    raw = database_url.strip()
    if not raw:
        return {"dialect": "sqlite", "serverless_ready": True, "notes": ["Using local SQLite fallback."]}

    parsed = urlparse(raw)
    scheme = parsed.scheme.lower()
    notes: List[str] = []
    if scheme.startswith("sqlite"):
        return {"dialect": "sqlite", "serverless_ready": True, "notes": ["SQLite detected."]}

    serverless_ready = "sslmode=" in parsed.query or "pooler" in parsed.netloc.lower()
    if not serverless_ready:
        notes.append("Consider using a connection pooler (e.g., Neon/Supabase pooler) with sslmode=require.")
    return {
        "dialect": scheme,
        "serverless_ready": serverless_ready,
        "notes": notes,
    }
