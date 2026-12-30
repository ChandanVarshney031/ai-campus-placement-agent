"""Event-sourced write audit trail with deterministic state replay."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass(frozen=True)
class WriteEvent:
    seq: int
    entity_id: str
    op: str  # "set" or "delete"
    field: str = ""
    value: object = None


@dataclass
class EventStore:
    events: List[WriteEvent] = field(default_factory=list)

    def record(self, entity_id: str, op: str, field_name: str = "", value: object = None) -> WriteEvent:
        ev = WriteEvent(
            seq=len(self.events) + 1,
            entity_id=entity_id,
            op=op.lower(),
            field=field_name,
            value=value,
        )
        self.events.append(ev)
        return ev

    def replay(self, entity_id: str, up_to_seq: int | None = None) -> Dict[str, object]:
        state: Dict[str, object] = {}
        for ev in self.events:
            if up_to_seq is not None and ev.seq > up_to_seq:
                break
            if ev.entity_id != entity_id:
                continue
            if ev.op == "set":
                state[ev.field] = ev.value
            elif ev.op == "delete":
                state.pop(ev.field, None)
        return state
