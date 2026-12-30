"""Cryptographic-erasure verification receipt builder for account deletion.

Produces auditable erasure receipts confirming key destruction and noting
any legal-hold exemptions.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from typing import Any, Dict


def build_erasure_receipt(
    user_id: str,
    key_destroyed: bool,
    records_purged: int,
    legal_hold: bool = False,
) -> Dict[str, Any]:
    """Build an auditable cryptographic-erasure verification receipt."""
    timestamp = datetime.now(timezone.utc).isoformat()
    digest = hashlib.sha256(f"{user_id}|{key_destroyed}|{records_purged}|{timestamp}".encode("utf-8")).hexdigest()
    return {
        "receipt_id": f"ERAS-{digest[:12].upper()}",
        "key_destroyed": bool(key_destroyed),
        "records_purged": max(0, int(records_purged)),
        "legal_hold": bool(legal_hold),
        "verified": bool(key_destroyed) and not legal_hold,
        "timestamp": timestamp,
        "verification_hash": digest,
    }
