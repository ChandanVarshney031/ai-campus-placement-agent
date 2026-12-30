"""Screen-sharing session timestamped annotation log helper."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class SessionRecorderLog:
    session_id: str
    annotations: List[Dict[str, object]] = field(default_factory=list)

    def add_annotation(self, timestamp_seconds: float, author: str, note: str) -> None:
        self.annotations.append({
            "timestamp_seconds": max(0.0, round(timestamp_seconds, 2)),
            "author": author.strip(),
            "note": note.strip(),
        })

    def export(self) -> Dict[str, object]:
        ordered = sorted(self.annotations, key=lambda a: float(a["timestamp_seconds"]))
        return {"session_id": self.session_id, "annotations": ordered}
