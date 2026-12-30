"""Certification roadmap tracker with expiry and renewal reminder helpers."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Dict, Iterable, List


@dataclass(frozen=True)
class Certification:
    cert_id: str
    name: str
    provider: str
    expires_on: date
    status: str = "active"


def renewal_reminders(
    certs: Iterable[Certification],
    today: date | None = None,
    warn_days: int = 45,
) -> List[Dict[str, object]]:
    ref = today or date.today()
    reminders: List[Dict[str, object]] = []
    for cert in certs:
        days_left = (cert.expires_on - ref).days
        if days_left <= warn_days:
            urgency = "expired" if days_left < 0 else ("critical" if days_left <= 14 else "upcoming")
            reminders.append({
                "cert_id": cert.cert_id,
                "name": cert.name,
                "provider": cert.provider,
                "days_left": days_left,
                "urgency": urgency,
            })
    reminders.sort(key=lambda r: int(r["days_left"]))
    return reminders
