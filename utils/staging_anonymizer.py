"""PII anonymization helper for staging environment database snapshots.

Replaces emails, names, and phone numbers with deterministic hashed tokens
while preserving row distributions for realistic testing.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, Iterable


def hash_pii_value(value: str, salt: str = "staging") -> str:
    """Return a deterministic short SHA-256 token for a PII string."""
    digest = hashlib.sha256(f"{salt}:{value}".encode("utf-8")).hexdigest()[:10]
    return f"anon_{digest}"


def anonymize_record(
    record: Dict[str, Any],
    pii_fields: Iterable[str] = ("email", "phone", "full_name", "name"),
    salt: str = "staging",
) -> Dict[str, Any]:
    """Return a shallow copy of record with specified PII fields anonymized."""
    pii_set = {f.lower() for f in pii_fields}
    cleaned: Dict[str, Any] = {}
    for key, val in record.items():
        if key.lower() in pii_set and val is not None:
            cleaned[key] = hash_pii_value(str(val), salt=salt)
        else:
            cleaned[key] = val
    return cleaned
