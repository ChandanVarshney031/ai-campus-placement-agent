"""Alumni job-referral ledger with outcome tracking."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


VALID_OUTCOMES = ("pending", "referred", "interviewing", "hired", "declined")


@dataclass
class ReferralRecord:
    referral_id: str
    alumni_id: str
    student_id: str
    company: str
    role: str
    outcome: str = "pending"


class ReferralLedger:
    def __init__(self) -> None:
        self._records: Dict[str, ReferralRecord] = {}

    def add(self, record: ReferralRecord) -> None:
        if record.outcome not in VALID_OUTCOMES:
            raise ValueError(f"Invalid outcome: {record.outcome}")
        self._records[record.referral_id] = record

    def update_outcome(self, referral_id: str, outcome: str) -> ReferralRecord:
        if outcome not in VALID_OUTCOMES:
            raise ValueError(f"Invalid outcome: {outcome}")
        rec = self._records[referral_id]
        rec.outcome = outcome
        return rec

    def summary(self) -> Dict[str, int]:
        counts = {k: 0 for k in VALID_OUTCOMES}
        for rec in self._records.values():
            counts[rec.outcome] += 1
        return counts
