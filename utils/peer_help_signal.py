"""'Ask for help' signal broadcaster matching students to online peers."""
from __future__ import annotations

from typing import Dict, List


def find_online_helpers(
    topic: str,
    online_peers: List[Dict[str, object]],
    requester_id: str,
) -> List[str]:
    target = topic.strip().lower()
    helpers: List[str] = []
    for peer in online_peers:
        uid = str(peer.get("user_id") or "")
        if not uid or uid == requester_id:
            continue
        skills = {str(s).lower() for s in (peer.get("skills") or ())}
        if target in skills:
            helpers.append(uid)
    return helpers
