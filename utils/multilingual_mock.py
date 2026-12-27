"""Multilingual mock interview configuration helpers.

Defines supported interview languages and builds locale-aware session configs.
"""

from __future__ import annotations

from typing import Dict


SUPPORTED_INTERVIEW_LOCALES: Dict[str, str] = {
    "en": "English",
    "hi": "Hindi",
    "te": "Telugu",
    "ta": "Tamil",
    "kn": "Kannada",
    "ml": "Malayalam",
    "mr": "Marathi",
    "bn": "Bengali",
    "gu": "Gujarati",
}


def build_mock_session_config(locale: str = "en", accent_feedback: bool = True) -> Dict[str, object]:
    """Return normalized multilingual mock interview session configuration."""
    code = locale.strip().lower()
    if code not in SUPPORTED_INTERVIEW_LOCALES:
        code = "en"
    return {
        "locale": code,
        "language_name": SUPPORTED_INTERVIEW_LOCALES[code],
        "accent_feedback": bool(accent_feedback),
        "fallback_locale": "en",
    }
