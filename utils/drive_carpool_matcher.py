"""Carpool and group-transport matcher for students attending the same drive."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class CommuteEntry:
    student_id: str
    drive_id: str
    pickup_zone: str
    has_vehicle: bool = False


def group_carpools(entries: List[CommuteEntry]) -> Dict[str, List[str]]:
    groups: Dict[str, List[str]] = {}
    for entry in entries:
        key = f"{entry.drive_id}::{entry.pickup_zone.strip().lower()}"
        groups.setdefault(key, []).append(entry.student_id)
    return {k: v for k, v in groups.items() if len(v) >= 2}
