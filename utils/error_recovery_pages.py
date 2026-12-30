"""Branded HTTP error page recovery context and reference-ID generator.

Provides consistent error-page copy, recovery CTAs, and support reference IDs
for 403, 404, 429, and 500 error handlers.
"""

from __future__ import annotations

from datetime import datetime, timezone
import secrets
from typing import Any, Dict, List


ERROR_RECOVERY_CATALOG: Dict[int, Dict[str, Any]] = {
    403: {
        "title": "Access Restricted",
        "message": "You do not have permission to view this page.",
        "actions": [
            {"label": "Go to Dashboard", "url": "/dashboard"},
            {"label": "Back Home", "url": "/"},
        ],
    },
    404: {
        "title": "Page Not Found",
        "message": "That report or page may have moved or expired.",
        "actions": [
            {"label": "View Your Reports", "url": "/history"},
            {"label": "Try Sample Analysis", "url": "/demo"},
        ],
    },
    429: {
        "title": "Too Many Requests",
        "message": "Please pause for a moment before trying again.",
        "actions": [
            {"label": "Back Home", "url": "/"},
        ],
    },
    500: {
        "title": "Something Went Wrong",
        "message": "Our team has been notified. Share the reference ID below if you need help.",
        "actions": [
            {"label": "Retry from Home", "url": "/"},
            {"label": "View Sample Demo", "url": "/demo"},
        ],
    },
}


def generate_error_reference_id(now: datetime | None = None) -> str:
    """Create a support-friendly error reference code (e.g. ERR-20261228-A1B2C3)."""
    ts = now or datetime.now(timezone.utc)
    return f"ERR-{ts.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"


def build_error_page_context(
    status_code: int,
    reference_id: str | None = None,
) -> Dict[str, Any]:
    """Return structured recovery context for a branded error template."""
    code = int(status_code)
    spec = ERROR_RECOVERY_CATALOG.get(
        code,
        {
            "title": f"Error {code}",
            "message": "An unexpected error occurred while loading this page.",
            "actions": [{"label": "Back Home", "url": "/"}],
        },
    )
    return {
        "status_code": code,
        "title": spec["title"],
        "message": spec["message"],
        "actions": [dict(a) for a in spec["actions"]],
        "reference_id": reference_id or generate_error_reference_id(),
    }
