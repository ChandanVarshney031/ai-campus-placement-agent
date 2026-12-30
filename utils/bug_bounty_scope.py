"""Public bug-bounty scope and safe-harbor metadata."""
from __future__ import annotations

from typing import Dict


def get_bug_bounty_scope() -> Dict[str, object]:
    return {
        "in_scope": [
            "Authentication & session handling",
            "Server-side API endpoints",
            "File upload & parsing pipelines",
        ],
        "out_of_scope": [
            "Denial of service (DoS/DDoS)",
            "Social engineering / phishing",
            "Automated high-volume scanning",
        ],
        "safe_harbor": True,
    }
