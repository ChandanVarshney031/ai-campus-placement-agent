"""Report-incorrect-data submission model for company data pages."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class DataCorrectionReport:
    company: str
    field_name: str
    reported_value: str
    suggested_value: str
    note: str = ""

    def to_payload(self) -> Dict[str, str]:
        return {
            "company": self.company.strip(),
            "field_name": self.field_name.strip(),
            "reported_value": self.reported_value.strip(),
            "suggested_value": self.suggested_value.strip(),
            "note": self.note.strip(),
            "status": "pending_review",
        }
