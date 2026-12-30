"""Design-pattern catalog helper for interactive OOP practice."""
from __future__ import annotations

from typing import Dict


PATTERNS: Dict[str, Dict[str, str]] = {
    "singleton": {"category": "creational", "use_case": "Shared config or connection pool instance."},
    "factory": {"category": "creational", "use_case": "Create objects without exposing instantiation logic."},
    "strategy": {"category": "behavioral", "use_case": "Swap algorithms cleanly at runtime."},
    "observer": {"category": "behavioral", "use_case": "Broadcast state updates to subscribed listeners."},
    "adapter": {"category": "structural", "use_case": "Bridge incompatible interfaces cleanly."},
}


def get_pattern_info(name: str) -> Dict[str, str]:
    key = name.strip().lower()
    info = PATTERNS.get(key)
    if not info:
        return {"name": key, "category": "unknown", "use_case": "Pattern not found in catalog."}
    return {"name": key, **info}
