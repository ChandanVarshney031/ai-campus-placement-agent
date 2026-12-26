"""PII masking, deterministic lookup hashing, and retention helpers (#2776)."""

from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone


def hash_sensitive_lookup(value: str, *, key: str | None = None) -> str:
    """Computes an HMAC-SHA256 digest for indexing sensitive fields without storing plaintext."""
    secret = (key or os.getenv("PII_HASH_KEY") or os.getenv("FLASK_SECRET_KEY") or "").encode("utf-8")
    return hmac.new(secret, str(value or "").strip().lower().encode("utf-8"), hashlib.sha256).hexdigest()


def mask_email(email: str) -> str:
    """Masks an email address for safe logs/UI display."""
    raw = str(email or "").strip()
    if "@" not in raw:
        return "***"
    local, domain = raw.split("@", 1)
    head = local[0] if local else "*"
    return f"{head}***@{domain}"


def retention_cutoff_iso(retention_days: int = 365) -> str:
    """Returns the UTC ISO-8601 cutoff timestamp older than `retention_days`."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, int(retention_days)))
    return cutoff.isoformat()
