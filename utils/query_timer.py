"""Lightweight database query timing instrumentation helper (#2780)."""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from typing import Iterator

logger = logging.getLogger("perf.db")


@contextmanager
def timed_query(label: str, *, slow_threshold_ms: float = 100.0) -> Iterator[None]:
    """Measures query wall-clock duration and logs a warning if slow."""
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        if elapsed_ms >= slow_threshold_ms:
            logger.warning("Slow DB query '%s' took %.2f ms (threshold=%.1f ms)", label, elapsed_ms, slow_threshold_ms)
        else:
            logger.debug("DB query '%s' took %.2f ms", label, elapsed_ms)
