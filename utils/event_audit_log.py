"""Append-only event-sourced audit log with hash-chain integrity verification."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from typing import Dict, List


@dataclass(frozen=True)
class AuditEvent:
    seq: int
    actor: str
    action: str
    resource: str
    metadata: Dict[str, object]
    prev_hash: str
    event_hash: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


def _compute_hash(seq: int, actor: str, action: str, resource: str, metadata: Dict[str, object], prev_hash: str) -> str:
    payload = json.dumps(
        {"seq": seq, "actor": actor, "action": action, "resource": resource, "metadata": metadata, "prev_hash": prev_hash},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class EventSourcedAuditLog:
    def __init__(self) -> None:
        self.events: List[AuditEvent] = []

    def append(self, actor: str, action: str, resource: str, metadata: Dict[str, object] | None = None) -> AuditEvent:
        meta = dict(metadata or {})
        prev_hash = self.events[-1].event_hash if self.events else "0" * 64
        seq = len(self.events) + 1
        event_hash = _compute_hash(seq, actor, action, resource, meta, prev_hash)
        ev = AuditEvent(
            seq=seq,
            actor=actor,
            action=action,
            resource=resource,
            metadata=meta,
            prev_hash=prev_hash,
            event_hash=event_hash,
        )
        self.events.append(ev)
        return ev

    def verify_chain(self) -> bool:
        expected_prev = "0" * 64
        for ev in self.events:
            if ev.prev_hash != expected_prev:
                return False
            recomputed = _compute_hash(ev.seq, ev.actor, ev.action, ev.resource, ev.metadata, ev.prev_hash)
            if ev.event_hash != recomputed:
                return False
            expected_prev = ev.event_hash
        return True
