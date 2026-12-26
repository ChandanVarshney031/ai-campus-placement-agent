"""Prompt fingerprint and VCR-style LLM contract fixture helpers.

Hashes prompt templates deterministically so changes without fixture updates
are detected during offline CI contract testing.
"""

from __future__ import annotations

import hashlib
from typing import Dict, Iterable


def compute_prompt_fingerprint(prompt_text: str) -> str:
    """Return a short deterministic SHA-256 fingerprint for a prompt template."""
    normalized = " ".join(prompt_text.strip().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def validate_contract_keys(payload: Dict[str, object], required_keys: Iterable[str]) -> bool:
    """Return True if all required keys are present in a recorded LLM JSON payload."""
    return all(key in payload for key in required_keys)
