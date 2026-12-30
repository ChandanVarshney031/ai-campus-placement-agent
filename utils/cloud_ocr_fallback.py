"""Consent-gated cloud OCR fallback selector and quality-diff helpers.

Prevents sending scanned resumes to third-party OCR providers without
explicit user consent and compares extracted text yield.
"""

from __future__ import annotations

from typing import Any, Dict


def should_use_cloud_ocr(
    local_char_count: int,
    consent_granted: bool,
    min_local_chars: int = 200,
) -> Dict[str, Any]:
    """Decide whether to invoke cloud OCR fallback based on quality and consent."""
    if local_char_count >= int(min_local_chars):
        return {"use_cloud": False, "reason": "local_ocr_sufficient"}
    if not consent_granted:
        return {"use_cloud": False, "reason": "explicit_consent_required"}
    return {"use_cloud": True, "reason": "low_local_yield_with_consent"}


def compare_ocr_yield(local_text: str, cloud_text: str) -> Dict[str, Any]:
    """Compute text-length improvement from cloud OCR over local OCR."""
    local_len = len((local_text or "").strip())
    cloud_len = len((cloud_text or "").strip())
    delta = cloud_len - local_len
    pct_gain = (delta / local_len * 100.0) if local_len > 0 else (100.0 if cloud_len > 0 else 0.0)
    return {
        "local_chars": local_len,
        "cloud_chars": cloud_len,
        "delta_chars": delta,
        "gain_pct": round(pct_gain, 1),
    }
