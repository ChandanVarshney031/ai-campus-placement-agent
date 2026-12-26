"""Pseudo-locale (en-XA) generator for localization layout QA testing.

Expands and accents ASCII strings so UI truncation, overflow, and hard-coded
strings become immediately visible during automated or manual QA.
"""

from __future__ import annotations

from typing import Dict


CHAR_MAP = str.maketrans(
    "aeiouAEIOU",
    "àéîôûÀÉÎÔÛ",
)


def pseudo_localize(text: str) -> str:
    """Wrap and expand text with accented vowels for en-XA pseudo-locale testing."""
    accented = text.translate(CHAR_MAP)
    return f"[{accented} ~~~]"


def build_pseudo_locale_dict(base_messages: Dict[str, str]) -> Dict[str, str]:
    """Generate an en-XA message dictionary from base English locale entries."""
    return {key: pseudo_localize(str(val)) for key, val in base_messages.items()}
