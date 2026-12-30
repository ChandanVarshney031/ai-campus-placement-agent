"""Mobile app biometric lock policy and share-target JD intake helpers.

Provides configuration for biometric app-lock timeouts and normalizes URLs or
text shared from external apps into the analyzer intake payload.
"""

from __future__ import annotations

from typing import Any, Dict


def build_biometric_policy(
    enabled: bool = True,
    relock_after_seconds: int = 300,
    allow_pin_fallback: bool = True,
) -> Dict[str, Any]:
    """Return normalized mobile biometric app-lock settings."""
    return {
        "enabled": bool(enabled),
        "relock_after_seconds": max(30, int(relock_after_seconds)),
        "allow_pin_fallback": bool(allow_pin_fallback),
    }


def normalize_share_target_payload(shared_text: str = "", shared_url: str = "") -> Dict[str, str]:
    """Normalize an Android/iOS share-sheet payload for JD analysis intake."""
    url = (shared_url or "").strip()
    text = (shared_text or "").strip()
    if not url and text.startswith(("http://", "https://")):
        url = text.split()[0]
    return {"url": url, "text": text, "source": "mobile_share_sheet"}
