"""Localized data-catalog fallback helper for non-UI content datasets.

Resolves a field for the requested locale with automatic fallback to English.
"""

from __future__ import annotations

from typing import Dict


def resolve_localized_field(
    entry: Dict[str, object],
    field_name: str,
    locale: str = "en",
    fallback_locale: str = "en",
) -> str:
    """Return localized field text with fallback to English when missing."""
    raw = entry.get(field_name, "")
    if isinstance(raw, dict):
        code = locale.strip().lower()
        fb = fallback_locale.strip().lower()
        return str(raw.get(code) or raw.get(fb) or "").strip()
    return str(raw or "").strip()
