"""Lightweight bounded background task executor for CPU-heavy jobs (#2782)."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="bg-job")


def submit_background_job(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Future[Any]:
    """Submits a callable to the shared bounded background executor."""
    return _EXECUTOR.submit(fn, *args, **kwargs)
