"""Stripe webhook signature verification and idempotent event-tracking helpers.

Verifies HMAC-SHA256 webhook signatures and maps subscription lifecycle events
to normalized entitlement status values.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Any, Dict, Set


EVENT_STATUS_MAP: Dict[str, str] = {
    "customer.subscription.created": "active",
    "customer.subscription.updated": "active",
    "invoice.payment_failed": "past_due",
    "customer.subscription.deleted": "canceled",
}


def verify_webhook_signature(payload_bytes: bytes, signature: str, secret: str) -> bool:
    """Verify an HMAC-SHA256 webhook signature using constant-time comparison."""
    expected = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, (signature or "").strip().lower())


def process_idempotent_event(
    event_id: str,
    event_type: str,
    processed_ids: Set[str],
) -> Dict[str, Any]:
    """Process a billing webhook event at most once using processed_ids."""
    eid = event_id.strip()
    if eid in processed_ids:
        return {"processed": False, "reason": "duplicate_event", "status": None}
    processed_ids.add(eid)
    new_status = EVENT_STATUS_MAP.get(event_type.strip().lower())
    return {"processed": True, "event_id": eid, "status": new_status}
