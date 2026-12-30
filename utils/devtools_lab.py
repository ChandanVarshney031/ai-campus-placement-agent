"""
Browser DevTools Debugging Practice Lab.

Provides:
- Seeded bug scenarios across Console, Network, Elements, and Performance panels
- Guided exercise steps per DevTools panel
- Self-check solutions
- Frontend-interview question links
"""

from __future__ import annotations

from typing import Any, Dict, List

DEVTOOLS_EXERCISES: List[Dict[str, Any]] = [
    {
        "id": "console-null-ref",
        "panel": "Console",
        "title": "Uncaught TypeError on Profile Render",
        "steps": [
            "Open DevTools -> Console tab.",
            "Click 'Trigger Buggy Profile Render' and inspect the stack trace.",
            "Identify which property is accessed on undefined.",
        ],
        "solution": "Guard against missing nested objects (e.g., `user?.profile?.name ?? 'Guest'`) before reading `.toUpperCase()`.",
        "interview_link": "/practice?topic=javascript-error-handling",
    },
    {
        "id": "network-404-payload",
        "panel": "Network",
        "title": "Failing API Request & Status Inspection",
        "steps": [
            "Open DevTools -> Network tab (filter by Fetch/XHR).",
            "Click 'Fetch Non-Existent Endpoint' and inspect the 404 response.",
            "Check the Request URL and Response Headers.",
        ],
        "solution": "Check `if (!res.ok) throw new Error(res.status)` before calling `res.json()`.",
        "interview_link": "/rest-api-trainer",
    },
    {
        "id": "elements-overflow",
        "panel": "Elements",
        "title": "Hidden Overflow & Z-Index Overlap",
        "steps": [
            "Open DevTools -> Elements tab and inspect the clipped badge.",
            "Toggle `overflow: hidden` or adjust `z-index` in the Styles pane.",
        ],
        "solution": "Remove `overflow: hidden` on the parent container or use `position: relative; z-index: 10;`.",
        "interview_link": "/practice?topic=css-layout",
    },
]
