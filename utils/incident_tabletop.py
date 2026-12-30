"""Incident-response tabletop exercise scenario generator."""
from __future__ import annotations

from typing import Dict, List


def get_tabletop_scenario(scenario_id: str = "db_latency") -> Dict[str, object]:
    scenarios: Dict[str, Dict[str, object]] = {
        "db_latency": {
            "title": "Sudden Database Latency Spike",
            "symptoms": ["p95 latency jumped from 120ms to 4.5s", "Error rate at 6%"],
            "prompts": [
                "How do you triage whether the bottleneck is CPU, locks, or I/O?",
                "What immediate mitigation reduces blast radius?",
                "What follow-up action items go into the postmortem?",
            ],
        },
        "auth_outage": {
            "title": "SSO / Auth Provider Outage",
            "symptoms": ["Login failures for all new sessions", "Existing sessions unaffected"],
            "prompts": [
                "How do you communicate status to active users?",
                "Do you extend session TTLs during the outage?",
            ],
        },
    }
    return dict(scenarios.get(scenario_id.strip().lower(), scenarios["db_latency"]))
