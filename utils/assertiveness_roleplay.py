"""Assertiveness and difficult-conversation roleplay prompt helpers."""
from __future__ import annotations

from typing import Dict, List


def get_roleplay_script(topic: str = "scope_creep") -> Dict[str, object]:
    scripts: Dict[str, List[str]] = {
        "scope_creep": [
            "Acknowledge the request and its importance.",
            "State current commitments and timeline constraints clearly.",
            "Offer a concrete tradeoff or phased delivery option.",
        ],
        "deadline_pushback": [
            "Share the realistic completion estimate with reasons.",
            "Highlight risks of rushing quality or skipping tests.",
            "Propose a reduced-scope MVP for the original date.",
        ],
    }
    key = topic.strip().lower()
    return {"topic": key, "steps": list(scripts.get(key, scripts["scope_creep"]))}
