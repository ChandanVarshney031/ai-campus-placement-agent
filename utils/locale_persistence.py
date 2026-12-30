"""Locale resolution and persistence helper supporting URL, profile, and cookie.

Resolves the active language using precedence: ?lang= query param -> user profile
-> cookie -> default ('en'), with safe fallback to supported locale codes.
"""

from __future__ import annotations

from typing import Dict, Set


SUPPORTED_LOCALES: Set[str] = {
    "en", "hi", "te", "ta", "kn", "ml", "mr", "bn", "gu", "pa", "or", "es",
}


def resolve_locale(
    query_lang: str = "",
    profile_lang: str = "",
    cookie_lang: str = "",
    default: str = "en",
) -> Dict[str, str]:
    """Resolve active locale and report which source supplied it."""
    candidates = [
        ("query", query_lang),
        ("profile", profile_lang),
        ("cookie", cookie_lang),
    ]
    for source, raw in candidates:
        code = (raw or "").strip().lower()
        if code in SUPPORTED_LOCALES:
            return {"locale": code, "source": source}
    fb = default.strip().lower() if default.strip().lower() in SUPPORTED_LOCALES else "en"
    return {"locale": fb, "source": "default"}
