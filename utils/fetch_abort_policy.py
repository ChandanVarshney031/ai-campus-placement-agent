"""Fetch AbortController cleanup policy configuration for navigation transitions."""
from __future__ import annotations

from typing import Dict


def build_fetch_abort_config(timeout_ms: int = 15000, abort_on_navigate: bool = True) -> Dict[str, object]:
    return {
        "timeout_ms": max(1000, timeout_ms),
        "abort_on_navigate": abort_on_navigate,
        "ignore_abort_error": True,
    }
