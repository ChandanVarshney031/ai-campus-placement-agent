"""HMAC-signed placement outcome partnership webhook hooks (#2911)."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any, Mapping

VALID_OUTCOME_EVENTS = frozenset(
    {"shortlisted", "interview_completed", "offer_received", "placed", "withdrawn"}
)


def build_outcome_event_payload(
    *,
    partner_id: str,
    event_type: str,
    cohort_id: str,
    anonymized_student_ref: str,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Constructs a structured, PII-minimized placement outcome webhook payload."""
    ev = str(event_type or "").strip().lower()
    if ev not in VALID_OUTCOME_EVENTS:
        raise ValueError(f"Unsupported outcome event '{ev}'.")
    return {
        "schema_version": "1.0",
        "partner_id": str(partner_id).strip(),
        "event_type": ev,
        "cohort_id": str(cohort_id).strip(),
        "student_ref": str(anonymized_student_ref).strip(),
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "metadata": dict(metadata or {}),
    }


def sign_outcome_payload(payload: Mapping[str, Any], secret: str) -> str:
    """Computes an HMAC-SHA256 hex signature over the canonical JSON payload."""
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(str(secret).encode("utf-8"), body, hashlib.sha256).hexdigest()


def verify_outcome_signature(payload: Mapping[str, Any], secret: str, signature_hex: str) -> bool:
    """Verifies an outcome webhook HMAC signature in constant time."""
    if not secret or not signature_hex:
        return False
    expected = sign_outcome_payload(payload, secret)
    return hmac.compare_digest(expected, str(signature_hex).strip().lower())
