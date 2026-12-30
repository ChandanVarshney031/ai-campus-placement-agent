"""Freelance contract clause checker and first-gig checklist."""
from __future__ import annotations

from typing import Dict, List


REQUIRED_CLAUSES = ("scope", "payment", "ip", "termination", "confidentiality")


def check_contract_clauses(contract_text: str) -> Dict[str, object]:
    lowered = contract_text.lower()
    missing: List[str] = [c for c in REQUIRED_CLAUSES if c not in lowered]
    return {"complete": len(missing) == 0, "missing_clauses": missing}
