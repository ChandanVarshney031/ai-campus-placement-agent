"""Real-time collaboration room state for shared practice sessions."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class CollabEvent:
    seq: int
    user_id: str
    event_type: str
    data: Dict[str, object]


@dataclass
class CollabRoom:
    room_id: str
    members: Dict[str, str] = field(default_factory=dict)
    events: List[CollabEvent] = field(default_factory=list)

    def join(self, user_id: str, display_name: str) -> CollabEvent:
        self.members[user_id] = display_name
        return self.publish(user_id, "member_joined", {"display_name": display_name})

    def leave(self, user_id: str) -> CollabEvent:
        self.members.pop(user_id, None)
        return self.publish(user_id, "member_left", {})

    def publish(self, user_id: str, event_type: str, data: Dict[str, object]) -> CollabEvent:
        ev = CollabEvent(
            seq=len(self.events) + 1,
            user_id=user_id,
            event_type=event_type,
            data=dict(data),
        )
        self.events.append(ev)
        return ev

    def events_since(self, last_seq: int) -> List[CollabEvent]:
        return [e for e in self.events if e.seq > last_seq]
