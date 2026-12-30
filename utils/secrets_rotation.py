"""Secrets manager rotation policy and expiry tracking helpers."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List


@dataclass(frozen=True)
class SecretMetadata:
    name: str
    last_rotated_at: datetime
    rotation_days: int = 90


def secrets_due_for_rotation(
    secrets: Iterable[SecretMetadata],
    now: datetime | None = None,
    warn_days: int = 14,
) -> List[Dict[str, object]]:
    ref = now or datetime.now(timezone.utc)
    due: List[Dict[str, object]] = []
    for sec in secrets:
        expires_at = sec.last_rotated_at + timedelta(days=sec.rotation_days)
        days_left = (expires_at - ref).days
        if days_left <= warn_days:
            due.append({
                "name": sec.name,
                "days_left": days_left,
                "status": "overdue" if days_left < 0 else "due_soon",
                "expires_at": expires_at.isoformat(),
            })
    due.sort(key=lambda item: int(item["days_left"]))
    return due
