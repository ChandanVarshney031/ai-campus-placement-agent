"""Data retention and erasure helpers aligned with DPDP/GDPR policies."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List


@dataclass(frozen=True)
class RetentionRecord:
    record_id: str
    category: str
    created_at: datetime


DEFAULT_RETENTION_DAYS: Dict[str, int] = {
    "session_logs": 90,
    "audit_logs": 365,
    "uploaded_resumes": 180,
    "analytics_events": 180,
}


def find_expired_records(
    records: Iterable[RetentionRecord],
    policy_days: Dict[str, int] | None = None,
    now: datetime | None = None,
) -> List[str]:
    ref = now or datetime.now(timezone.utc)
    policy = policy_days or DEFAULT_RETENTION_DAYS
    expired: List[str] = []
    for rec in records:
        ttl = policy.get(rec.category)
        if ttl is None:
            continue
        if ref - rec.created_at >= timedelta(days=ttl):
            expired.append(rec.record_id)
    return expired
