"""Explainability receipts for auditing AI-generated artifacts and scores.

Persists prompt version, model version, SHA-256 input hash, output payload,
and timestamp so score disputes and regressions can be inspected deterministically.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class ExplainabilityReceipt:
    receipt_id: str
    artifact_type: str
    prompt_version: str
    model_version: str
    input_hash: str
    output_summary: Dict[str, Any]
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def compute_input_hash(payload: Any) -> str:
    """Compute a deterministic SHA-256 digest of an input payload."""
    serialized = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def create_receipt(
    artifact_type: str,
    prompt_version: str,
    model_version: str,
    input_payload: Any,
    output_summary: Dict[str, Any],
) -> ExplainabilityReceipt:
    """Create a signed-like explainability receipt for an AI output."""
    input_hash = compute_input_hash(input_payload)
    created_at = datetime.now(timezone.utc).isoformat()
    receipt_id = f"RCP-{hashlib.sha256(f'{artifact_type}|{input_hash}|{created_at}'.encode('utf-8')).hexdigest()[:12].upper()}"
    return ExplainabilityReceipt(
        receipt_id=receipt_id,
        artifact_type=artifact_type.strip(),
        prompt_version=prompt_version.strip(),
        model_version=model_version.strip(),
        input_hash=input_hash,
        output_summary=dict(output_summary),
        created_at=created_at,
    )


def query_receipts(
    receipts: List[ExplainabilityReceipt],
    artifact_type: Optional[str] = None,
    prompt_version: Optional[str] = None,
) -> List[ExplainabilityReceipt]:
    """Filter receipts by artifact type and/or prompt version for audits."""
    results = receipts
    if artifact_type:
        results = [r for r in results if r.artifact_type == artifact_type]
    if prompt_version:
        results = [r for r in results if r.prompt_version == prompt_version]
    return results
