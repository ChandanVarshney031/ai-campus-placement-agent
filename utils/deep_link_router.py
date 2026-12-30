"""Stable deep-link URL builder and state validator for tools and sub-tabs.

Encodes tool names, active sub-tabs, and filter parameters into bookmarkable
URLs so multi-step wizards and views survive reloads and sharing.
"""

from __future__ import annotations

from typing import Dict
from urllib.parse import parse_qs, urlencode, urlparse


def build_deep_link(
    path: str,
    tab: str = "",
    step: int | None = None,
    params: Dict[str, object] | None = None,
) -> str:
    """Construct a stable deep-link URL with optional tab, step, and query params."""
    clean_path = path.strip() or "/"
    query: Dict[str, str] = {}
    if tab.strip():
        query["tab"] = tab.strip().lower()
    if step is not None:
        query["step"] = str(max(1, int(step)))
    if params:
        for key in sorted(params.keys()):
            val = params[key]
            if val is not None and str(val).strip():
                query[key] = str(val).strip()
    qs = urlencode(query)
    return f"{clean_path}?{qs}" if qs else clean_path


def parse_deep_link(url: str) -> Dict[str, object]:
    """Parse a deep-link URL back into path, active tab, step, and params."""
    parsed = urlparse(url.strip())
    raw_qs = parse_qs(parsed.query, keep_blank_values=False)
    flat: Dict[str, str] = {k: v[0] for k, v in raw_qs.items() if v}
    tab = flat.pop("tab", "")
    raw_step = flat.pop("step", "")
    step: int | None = None
    if raw_step.isdigit():
        step = int(raw_step)
    return {
        "path": parsed.path or "/",
        "tab": tab,
        "step": step,
        "params": flat,
    }
