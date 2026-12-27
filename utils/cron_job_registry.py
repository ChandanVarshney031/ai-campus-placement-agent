"""Scheduled job registry and idempotency key helpers for serverless crons.

Provides a lightweight job descriptor and deterministic time-bucketed
idempotency keys to prevent duplicate execution across overlapping invokes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from typing import Dict


@dataclass(frozen=True)
class ScheduledJob:
    name: str
    schedule: str
    enabled: bool = True
    max_retries: int = 3


def build_idempotency_key(job_name: str, when: datetime | None = None, bucket: str = "hour") -> str:
    """Create a deterministic idempotency key for a scheduled job execution window."""
    ts = when or datetime.now(timezone.utc)
    if bucket == "day":
        stamp = ts.strftime("%Y-%m-%d")
    elif bucket == "minute":
        stamp = ts.strftime("%Y-%m-%dT%H:%M")
    else:
        stamp = ts.strftime("%Y-%m-%dT%H")
    raw = f"{job_name.strip().lower()}:{stamp}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"job:{job_name.strip().lower()}:{stamp}:{digest}"
