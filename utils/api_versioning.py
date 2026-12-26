"""API versioning and deprecation header helpers for /api/* endpoints.

Generates consistent Deprecation, Sunset, and replacement headers for legacy routes.
"""

from __future__ import annotations

from typing import Dict


def build_deprecation_headers(
    replacement_path: str,
    sunset_date: str = "Wed, 01 Jan 2030 00:00:00 GMT",
) -> Dict[str, str]:
    """Return standard HTTP deprecation headers pointing callers to /api/v1/*."""
    return {
        "Deprecation": "true",
        "Sunset": sunset_date.strip(),
        "X-API-Replacement": replacement_path.strip(),
    }
