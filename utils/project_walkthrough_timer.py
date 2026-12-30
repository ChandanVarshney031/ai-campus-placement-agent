"""Project-walkthrough timer and demo script builder."""
from __future__ import annotations

from typing import Dict, List


def build_demo_script(project_name: str, total_minutes: int = 5) -> Dict[str, object]:
    total = max(2, total_minutes)
    weights = [
        ("Problem & Context", 0.15),
        ("Architecture & Tech Stack", 0.25),
        ("Live Demo Walkthrough", 0.40),
        ("Impact, Tradeoffs & Next Steps", 0.20),
    ]
    segments: List[Dict[str, object]] = []
    for title, ratio in weights:
        secs = max(15, int(round(total * 60 * ratio)))
        segments.append({"section": title, "duration_seconds": secs})
    return {
        "project_name": project_name,
        "total_minutes": total,
        "segments": segments,
    }
