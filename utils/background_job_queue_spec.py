"""Background job queue payload specs for LLM, PDF, and OCR workloads."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict
import uuid


VALID_QUEUES = ("llm", "pdf", "ocr", "default")


@dataclass(frozen=True)
class BackgroundJobSpec:
    job_id: str
    queue: str
    task_name: str
    payload: Dict[str, object]
    timeout_seconds: int = 120
    max_retries: int = 3
    enqueued_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


def build_job_spec(
    queue: str,
    task_name: str,
    payload: Dict[str, object],
    timeout_seconds: int = 120,
    max_retries: int = 3,
) -> BackgroundJobSpec:
    q = queue.strip().lower()
    if q not in VALID_QUEUES:
        raise ValueError(f"Unsupported queue: {queue}")
    return BackgroundJobSpec(
        job_id=str(uuid.uuid4()),
        queue=q,
        task_name=task_name.strip(),
        payload=dict(payload),
        timeout_seconds=max(10, timeout_seconds),
        max_retries=max(0, max_retries),
    )
