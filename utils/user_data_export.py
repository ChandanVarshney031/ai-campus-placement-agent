"""Self-serve user data export and account-deletion grace-period helpers.

Packages user data into a complete JSON export bundle and manages account
deletion scheduling with a reversible grace period before anonymization.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any, Dict, List


EXPORT_SECTIONS = ("profile", "resumes", "analyses", "tracker_items", "notes")


@dataclass(frozen=True)
class DeletionRequest:
    """Tracks a user's self-serve account deletion request with grace period."""

    user_id: str
    requested_at: str
    scheduled_purge_at: str
    grace_days: int
    status: str = "pending_grace_period"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_data_export_bundle(
    user_id: str,
    sections: Dict[str, Any],
) -> Dict[str, Any]:
    """Assemble a complete, checksummed JSON export payload for a user."""
    normalized: Dict[str, Any] = {
        sec: sections.get(sec, [] if sec != "profile" else {})
        for sec in EXPORT_SECTIONS
    }
    serialized = json.dumps(normalized, sort_keys=True, default=str)
    checksum = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return {
        "export_version": "1.0",
        "user_id": user_id.strip(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sha256_checksum": checksum,
        "sections": normalized,
    }


def schedule_account_deletion(
    user_id: str,
    grace_days: int = 30,
    now: datetime | None = None,
) -> DeletionRequest:
    """Schedule an account deletion after a configurable reversible grace period."""
    ref = now or datetime.now(timezone.utc)
    days = max(1, int(grace_days))
    purge_at = ref + timedelta(days=days)
    return DeletionRequest(
        user_id=user_id.strip(),
        requested_at=ref.isoformat(),
        scheduled_purge_at=purge_at.isoformat(),
        grace_days=days,
    )


def anonymize_deleted_user(user_id: str) -> Dict[str, str]:
    """Return anonymized replacement fields for post-grace-period account purge."""
    token = hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:10]
    return {
        "email": f"deleted_{token}@anonymized.invalid",
        "display_name": "Deleted User",
        "phone": "",
        "status": "anonymized",
    }
