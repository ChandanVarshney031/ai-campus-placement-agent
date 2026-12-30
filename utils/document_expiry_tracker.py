"""Document expiry tracker with renewal reminder helpers."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Dict, Iterable, List


@dataclass(frozen=True)
class TrackedDocument:
    doc_id: str
    name: str
    expires_on: date


def get_expiring_documents(
    docs: Iterable[TrackedDocument],
    today: date | None = None,
    warn_days: int = 30,
) -> List[Dict[str, object]]:
    ref = today or date.today()
    alerts: List[Dict[str, object]] = []
    for doc in docs:
        days_left = (doc.expires_on - ref).days
        if days_left <= warn_days:
            alerts.append({
                "doc_id": doc.doc_id,
                "name": doc.name,
                "days_left": days_left,
                "status": "expired" if days_left < 0 else "expiring_soon",
            })
    alerts.sort(key=lambda d: int(d["days_left"]))
    return alerts
