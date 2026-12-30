"""Concurrency race-condition simulator comparing unsynchronized vs locked increments."""
from __future__ import annotations

from typing import Dict


def simulate_lost_updates(threads: int = 2, increments_per_thread: int = 50, overlap_loss_pct: float = 0.25) -> Dict[str, int]:
    expected = max(0, threads) * max(0, increments_per_thread)
    lost = int(round(expected * max(0.0, min(0.9, overlap_loss_pct)))) if threads > 1 else 0
    return {
        "expected_with_lock": expected,
        "observed_without_lock": expected - lost,
        "lost_updates": lost,
    }
