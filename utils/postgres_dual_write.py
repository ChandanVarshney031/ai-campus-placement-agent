"""Dual-write migration coordinator and parity checker for Postgres cutover."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Tuple


@dataclass(frozen=True)
class DualWriteResult:
    primary_ok: bool
    secondary_ok: bool
    primary_error: str = ""
    secondary_error: str = ""


def execute_dual_write(
    primary_fn: Callable[[], object],
    secondary_fn: Callable[[], object],
) -> DualWriteResult:
    primary_ok = True
    secondary_ok = True
    primary_err = ""
    secondary_err = ""
    try:
        primary_fn()
    except Exception as exc:  # pragma: no cover - defensive wrapper
        primary_ok = False
        primary_err = str(exc)
    try:
        secondary_fn()
    except Exception as exc:  # pragma: no cover - defensive wrapper
        secondary_ok = False
        secondary_err = str(exc)
    return DualWriteResult(
        primary_ok=primary_ok,
        secondary_ok=secondary_ok,
        primary_error=primary_err,
        secondary_error=secondary_err,
    )


def cutover_ready(primary_count: int, secondary_count: int, max_drift: int = 0) -> Tuple[bool, Dict[str, int]]:
    drift = abs(primary_count - secondary_count)
    return (drift <= max_drift, {"primary": primary_count, "secondary": secondary_count, "drift": drift})
