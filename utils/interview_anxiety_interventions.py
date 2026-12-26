"""Curated micro-interventions for pre-interview anxiety (#2909)."""

from __future__ import annotations

from typing import Any

INTERVENTIONS: list[dict[str, Any]] = [
    {
        "id": "box-breathing",
        "title": "Box Breathing (4-4-4-4)",
        "duration_seconds": 64,
        "level": "high",
        "steps": [
            "Inhale slowly through your nose for 4 seconds.",
            "Hold gently for 4 seconds.",
            "Exhale slowly for 4 seconds.",
            "Pause empty for 4 seconds and repeat 4 cycles.",
        ],
    },
    {
        "id": "grounding-54321",
        "title": "5-4-3-2-1 Grounding Reset",
        "duration_seconds": 90,
        "level": "medium",
        "steps": [
            "Name 5 things you can see around you.",
            "Notice 4 things you can physically feel.",
            "Listen for 3 distinct sounds.",
            "Identify 2 things you can smell and 1 positive strength you bring.",
        ],
    },
    {
        "id": "cognitive-reframe",
        "title": "60-Second Reframe",
        "duration_seconds": 60,
        "level": "low",
        "steps": [
            "Remind yourself: an interview is a two-way conversation, not an interrogation.",
            "Swap 'I might fail' with 'I get to practice explaining how I solve problems.'",
            "Take one slow exhale before reading or answering the first question.",
        ],
    },
]


def select_micro_intervention(stress_level: str = "medium") -> dict[str, Any]:
    """Returns a recommended micro-intervention matching `stress_level`."""
    level = str(stress_level or "medium").strip().lower()
    for item in INTERVENTIONS:
        if item["level"] == level:
            return dict(item)
    return dict(INTERVENTIONS[1])
