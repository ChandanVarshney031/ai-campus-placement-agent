"""Post-interview follow-up CRM and relationship temperature helpers.

Tracks interviewer contacts, touch logs, follow-up due dates, and computes
relationship temperature (hot/warm/cold) based on recency.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Dict, List


@dataclass
class InterviewerContact:
    """Represents a recruiter, interviewer, or alumni contact in the CRM."""

    contact_id: str
    name: str
    company: str
    role: str
    last_touch_date: str  # YYYY-MM-DD
    response_status: str = "awaiting"  # awaiting, replied, ghosted
    referral_asked: bool = False
    touch_log: List[Dict[str, str]] = field(default_factory=list)

    def log_touch(self, note: str, touch_date: str) -> None:
        self.touch_log.append({"date": touch_date, "note": note.strip()})
        self.last_touch_date = touch_date

    def compute_temperature(self, today: date | None = None) -> str:
        ref = today or date.today()
        try:
            days = (ref - date.fromisoformat(self.last_touch_date.strip())).days
        except ValueError:
            return "cold"
        if self.response_status == "replied" and days <= 7:
            return "hot"
        if days <= 14:
            return "warm"
        return "cold"

    def to_dict(self, today: date | None = None) -> Dict[str, Any]:
        payload = asdict(self)
        payload["temperature"] = self.compute_temperature(today=today)
        return payload
