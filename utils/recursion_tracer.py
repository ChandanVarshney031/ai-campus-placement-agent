"""Recursion tracing exercise generator for factorial and Fibonacci call trees."""
from __future__ import annotations

from typing import Dict, List


def trace_factorial(n: int) -> List[Dict[str, int]]:
    if n < 0:
        raise ValueError("n must be non-negative")
    steps: List[Dict[str, int]] = []

    def _rec(k: int, depth: int) -> int:
        steps.append({"event": 1, "n": k, "depth": depth})
        if k <= 1:
            return 1
        return k * _rec(k - 1, depth + 1)

    result = _rec(n, 0)
    steps.append({"result": result, "total_calls": len(steps)})
    return steps


def trace_fibonacci(n: int) -> List[Dict[str, int]]:
    if n < 0 or n > 10:
        raise ValueError("n must be between 0 and 10")
    steps: List[Dict[str, int]] = []

    def _fib(k: int, depth: int) -> int:
        steps.append({"n": k, "depth": depth})
        if k <= 1:
            return k
        return _fib(k - 1, depth + 1) + _fib(k - 2, depth + 1)

    result = _fib(n, 0)
    steps.append({"result": result, "total_calls": len(steps)})
    return steps
