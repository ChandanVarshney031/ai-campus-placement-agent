"""Standardized empty-value display formatting across tables and cards."""
from __future__ import annotations

from typing import Any


def format_empty(value: Any, placeholder: str = "—") -> str:
    if value is None:
        return placeholder
    if isinstance(value, str) and value.strip() == "":
        return placeholder
    return str(value)
