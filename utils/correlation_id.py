"""Correlation ID (X-Request-ID) generation and propagation helpers.

Creates request-scoped correlation IDs for end-to-end structured logging.
"""

from __future__ import annotations

import uuid
from typing import Dict


def resolve_correlation_id(incoming_header: str | None = None) -> str:
    """Reuse a valid incoming X-Request-ID or generate a new UUIDv4 string."""
    if incoming_header and incoming_header.strip():
        return incoming_header.strip()[:64]
    return str(uuid.uuid4())


def attach_correlation_context(record: Dict[str, object], request_id: str) -> Dict[str, object]:
    """Return a copy of a log record dict annotated with request_id."""
    enriched = dict(record)
    enriched["request_id"] = request_id.strip()
    return enriched
