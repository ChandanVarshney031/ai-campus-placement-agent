"""Placement season countdown widget configuration and payload helpers.

Generates embeddable widget payloads for partner college placement cells
showing days remaining until upcoming campus drives.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Dict, List


@dataclass(frozen=True)
class DriveCountdownConfig:
    college_name: str
    company_name: str
    drive_date: str
    target_url: str = "https://ai-campus-placement-agent.vercel.app/"


def build_countdown_payload(
    config: DriveCountdownConfig,
    today: date | None = None,
) -> Dict[str, object]:
    """Build JSON payload for the embeddable placement countdown widget."""
    ref = today or date.today()
    drive_dt = date.fromisoformat(config.drive_date)
    days_remaining = (drive_dt - ref).days
    status = (
        "upcoming" if days_remaining > 0 else ("today" if days_remaining == 0 else "completed")
    )
    return {
        "college_name": config.college_name.strip(),
        "company_name": config.company_name.strip(),
        "drive_date": config.drive_date,
        "days_remaining": max(0, days_remaining),
        "status": status,
        "label": (
            f"{config.college_name} — {days_remaining} days to {config.company_name} drive"
            if days_remaining > 0
            else f"{config.college_name} — {config.company_name} drive is {status}"
        ),
        "target_url": config.target_url,
    }


def build_partner_calendar(
    configs: List[DriveCountdownConfig],
    today: date | None = None,
) -> List[Dict[str, object]]:
    """Build a sorted list of upcoming countdown payloads for a partner college."""
    payloads = [build_countdown_payload(c, today=today) for c in configs]
    return sorted(payloads, key=lambda item: (item["drive_date"], item["company_name"]))
