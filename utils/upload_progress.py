"""Upload progress tracking, ETA estimation, and cancel/retry state helpers.

Models multi-file upload queues (queued/uploading/done/failed/canceled) with
percentage and remaining-time calculations for mobile networks.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Dict, Optional


class UploadStatus(str, Enum):
    QUEUED = "queued"
    UPLOADING = "uploading"
    DONE = "done"
    FAILED = "failed"
    CANCELED = "canceled"


@dataclass
class UploadProgressItem:
    """Tracks progress and lifecycle state for a single uploaded file."""

    upload_id: str
    filename: str
    total_bytes: int
    uploaded_bytes: int = 0
    status: UploadStatus = UploadStatus.QUEUED
    error_message: str = ""

    @property
    def percent(self) -> float:
        if self.total_bytes <= 0:
            return 100.0 if self.status == UploadStatus.DONE else 0.0
        return round(min(100.0, max(0.0, (self.uploaded_bytes / self.total_bytes) * 100.0)), 1)

    def estimate_eta_seconds(self, bytes_per_second: float) -> Optional[float]:
        if bytes_per_second <= 0 or self.status != UploadStatus.UPLOADING:
            return None
        remaining = max(0, self.total_bytes - self.uploaded_bytes)
        return round(remaining / float(bytes_per_second), 1)

    def update_progress(self, uploaded_bytes: int) -> None:
        self.uploaded_bytes = min(max(0, int(uploaded_bytes)), max(0, self.total_bytes))
        self.status = UploadStatus.UPLOADING

    def mark_done(self) -> None:
        self.uploaded_bytes = max(0, self.total_bytes)
        self.status = UploadStatus.DONE
        self.error_message = ""

    def mark_failed(self, error: str) -> None:
        self.status = UploadStatus.FAILED
        self.error_message = error.strip()

    def cancel(self) -> None:
        self.status = UploadStatus.CANCELED
        self.error_message = ""

    def retry(self) -> None:
        self.uploaded_bytes = 0
        self.status = UploadStatus.QUEUED
        self.error_message = ""

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["status"] = self.status.value
        payload["percent"] = self.percent
        return payload
