"""Request-sequence guard preventing stale search/filter race conditions."""
from __future__ import annotations


class SearchSequenceGuard:
    def __init__(self) -> None:
        self._latest_seq = 0

    def next_token(self) -> int:
        self._latest_seq += 1
        return self._latest_seq

    def is_latest(self, token: int) -> bool:
        return token == self._latest_seq
