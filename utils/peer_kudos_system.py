"""Peer-recognition kudos and appreciation ledger."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class KudosEntry:
    sender_id: str
    recipient_id: str
    category: str
    message: str


class KudosLedger:
    def __init__(self) -> None:
        self.entries: List[KudosEntry] = []

    def give(self, sender_id: str, recipient_id: str, category: str, message: str) -> KudosEntry:
        if sender_id == recipient_id:
            raise ValueError("Cannot send kudos to yourself")
        entry = KudosEntry(sender_id=sender_id, recipient_id=recipient_id, category=category.strip(), message=message.strip())
        self.entries.append(entry)
        return entry

    def count_for_user(self, user_id: str) -> int:
        return sum(1 for e in self.entries if e.recipient_id == user_id)

    def leaderboard(self) -> List[Dict[str, object]]:
        counts: Dict[str, int] = {}
        for e in self.entries:
            counts[e.recipient_id] = counts.get(e.recipient_id, 0) + 1
        return [
            {"user_id": uid, "kudos_count": cnt}
            for uid, cnt in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]
