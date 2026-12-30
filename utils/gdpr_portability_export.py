"""GDPR Article-20 machine-readable data portability export builder.

Packages user profile, resumes, analyses, tracker history, and preferences
into a versioned JSON payload with SHA-256 integrity hash.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Dict


PORTABILITY_SECTIONS = ("profile", "resumes", "analyses", "tracker", "preferences")


def build_portability_export(user_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
    """Assemble a GDPR Article-20 portable JSON export bundle."""
    bundle = {sec: data.get(sec, [] if sec in ("resumes", "analyses", "tracker") else {}) for sec in PORTABILITY_SECTIONS}
    serialized = json.dumps(bundle, sort_keys=True, default=str)
    checksum = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return {
        "standard": "GDPR-Article-20",
        "format_version": "1.0",
        "user_id": user_id.strip(),
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "sha256": checksum,
        "data": bundle,
    }
