"""Tokenized read-only share-link helpers for roadmaps and progress summaries.

Generates URL-safe revocable tokens with expiry checking for mentor/parent views.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import secrets
from typing import Dict


def create_share_link_record(
    artifact_type: str,
    artifact_id: str,
    ttl_days: int = 14,
) -> Dict[str, object]:
    """Create a read-only share link record with a revocable token and expiry."""
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=max(1, int(ttl_days)))
    return {
        "token": secrets.token_urlsafe(18),
        "artifact_type": artifact_type.strip(),
        "artifact_id": artifact_id.strip(),
        "created_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "revoked": False,
        "noindex": True,
    }


def is_share_token_active(record: Dict[str, object], now: datetime | None = None) -> bool:
    """Return True if a share-link record is not revoked and not expired."""
    if bool(record.get("revoked", False)):
        return False
    ref = now or datetime.now(timezone.utc)
    try:
        expiry = datetime.fromisoformat(str(record.get("expires_at", "")).replace("Z", "+00:00"))
    except ValueError:
        return False
    return ref <= expiry
