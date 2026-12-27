"""Lightweight in-process domain event bus for cross-cutting concerns.

Supports subscribing handlers to named events (e.g., analysis.completed)
and emitting payloads cleanly without tight route coupling.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Callable, Dict, List


EventHandler = Callable[[Dict[str, Any]], None]


class DomainEventBus:
    """Simple publish/subscribe event bus for application domain events."""

    def __init__(self) -> None:
        self._subscribers: Dict[str, List[EventHandler]] = defaultdict(list)

    def subscribe(self, event_name: str, handler: EventHandler) -> None:
        self._subscribers[event_name.strip().lower()].append(handler)

    def emit(self, event_name: str, payload: Dict[str, Any]) -> int:
        handlers = list(self._subscribers.get(event_name.strip().lower(), []))
        for handler in handlers:
            handler(payload)
        return len(handlers)
