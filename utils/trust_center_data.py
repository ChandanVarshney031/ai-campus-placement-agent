"""Public Trust Center security, privacy, and compliance summary data."""
from __future__ import annotations

from typing import Dict


def get_trust_center_summary() -> Dict[str, object]:
    return {
        "encryption_in_transit": "TLS 1.2+",
        "data_retention_policy": "DPDP/GDPR-aligned TTL policies",
        "subprocessors": ["LLM Provider API", "Cloud Hosting", "Email Delivery"],
        "security_contact": "security@example.com",
    }
