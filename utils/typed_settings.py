"""Typed settings loader and startup validator helper for config modules.

Provides safe boolean/integer env parsing and missing-secret startup checks.
"""

from __future__ import annotations

import os
from typing import Dict, Iterable, List


def get_env_bool(name: str, default: bool = False) -> bool:
    """Parse a boolean environment variable safely."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def get_env_int(name: str, default: int = 0) -> int:
    """Parse an integer environment variable safely with fallback."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def validate_required_settings(keys: Iterable[str]) -> List[str]:
    """Return a list of required environment variable names that are unset."""
    return sorted(key for key in keys if not os.environ.get(key))
