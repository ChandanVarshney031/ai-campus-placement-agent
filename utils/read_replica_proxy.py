"""Read-replica routing proxy with read-after-write consistency pinning."""
from __future__ import annotations

import time
from typing import Dict


class ReadReplicaRouter:
    def __init__(self, primary_url: str, replicas: list[str], pin_seconds: float = 5.0) -> None:
        self.primary_url = primary_url
        self.replicas = list(replicas)
        self.pin_seconds = pin_seconds
        self._last_write_by_user: Dict[str, float] = {}
        self._rr_index = 0

    def record_write(self, user_id: str) -> None:
        self._last_write_by_user[user_id] = time.time()

    def route_read(self, user_id: str) -> str:
        last_write = self._last_write_by_user.get(user_id)
        if not self.replicas or (last_write is not None and (time.time() - last_write) < self.pin_seconds):
            return self.primary_url
        target = self.replicas[self._rr_index % len(self.replicas)]
        self._rr_index += 1
        return target
