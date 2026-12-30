"""Shareable 'copy view link' URL builder for filtered and searched views."""
from __future__ import annotations

from typing import Dict
from urllib.parse import urlencode


def build_view_url(base_path: str, filters: Dict[str, object]) -> str:
    cleaned = {
        k: str(v).strip()
        for k, v in sorted(filters.items())
        if v is not None and str(v).strip() != ""
    }
    if not cleaned:
        return base_path
    return f"{base_path}?{urlencode(cleaned)}"
