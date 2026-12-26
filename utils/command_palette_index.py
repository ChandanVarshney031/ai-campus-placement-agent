"""Command palette search index and fuzzy filter helpers (Ctrl+K).

Indexes platform tools/actions and ranks matches for keyboard-first navigation.
"""

from __future__ import annotations

from typing import Dict, List


DEFAULT_COMMANDS: List[Dict[str, str]] = [
    {"id": "analyze_resume", "label": "Analyze Resume", "url": "/"},
    {"id": "demo_mode", "label": "Try Sample Analysis (Demo)", "url": "/demo"},
    {"id": "jobs", "label": "Campus Job Board", "url": "/jobs"},
    {"id": "tracker", "label": "Application Tracker", "url": "/tracker"},
    {"id": "companies", "label": "Company Prep Guides", "url": "/companies"},
]


def search_commands(
    query: str,
    commands: List[Dict[str, str]] = DEFAULT_COMMANDS,
    limit: int = 8,
) -> List[Dict[str, str]]:
    """Return commands matching a case-insensitive substring query."""
    q = query.strip().lower()
    if not q:
        return list(commands[: max(1, limit)])
    matches = [
        cmd
        for cmd in commands
        if q in cmd.get("label", "").lower() or q in cmd.get("id", "").lower()
    ]
    return matches[: max(1, limit)]
