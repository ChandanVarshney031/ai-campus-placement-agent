"""Hardened CSP report ingestion payload validator (#2773)."""

from __future__ import annotations

from typing import Any, Mapping

MAX_CSP_REPORT_BYTES = 16 * 1024
ALLOWED_KEYS = ("document-uri", "violated-directive", "effective-directive", "blocked-uri", "disposition", "status-code")


def sanitize_csp_report_payload(payload: Mapping[str, Any], *, max_field_len: int = 512) -> dict[str, Any]:
    """Extracts only allowlisted CSP violation fields and truncates string values."""
    report = payload.get("csp-report") if isinstance(payload.get("csp-report"), Mapping) else payload
    cleaned: dict[str, Any] = {}
    for key in ALLOWED_KEYS:
        if key in report and report[key] is not None:
            val = report[key]
            cleaned[key] = str(val)[:max_field_len] if not isinstance(val, int) else val
    return cleaned
