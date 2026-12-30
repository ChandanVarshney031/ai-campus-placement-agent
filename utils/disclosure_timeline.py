"""Coordinated security-disclosure timeline and hall-of-fame ranking helpers.

Tracks researcher reports across reported -> triaged -> fixed -> disclosed
stages and computes hall-of-fame credit leaderboards.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List


DISCLOSURE_STAGES = ("reported", "triaged", "fixed", "disclosed")

SEVERITY_POINTS = {"critical": 50, "high": 30, "medium": 15, "low": 5}


@dataclass(frozen=True)
class DisclosureRecord:
    """Represents one coordinated vulnerability disclosure entry."""

    report_id: str
    researcher: str
    severity: str
    stage: str = "reported"
    disclosed_date: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_hall_of_fame(records: List[DisclosureRecord]) -> List[Dict[str, Any]]:
    """Rank researchers credited on disclosed security reports."""
    scores: Dict[str, Dict[str, Any]] = {}
    for rec in records:
        if rec.stage.lower() != "disclosed":
            continue
        name = rec.researcher.strip() or "Anonymous"
        if name not in scores:
            scores[name] = {"researcher": name, "reports": 0, "points": 0}
        scores[name]["reports"] += 1
        scores[name]["points"] += SEVERITY_POINTS.get(rec.severity.lower(), 5)
    ranked = sorted(scores.values(), key=lambda r: (-int(r["points"]), -int(r["reports"]), r["researcher"]))
    return ranked
