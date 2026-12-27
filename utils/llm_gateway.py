"""Shared LLM gateway helper with provider fallback and input-hash caching.

Provides deterministic cache keys for normalized prompts and ordered provider
fallback selection.
"""

from __future__ import annotations

import hashlib
from typing import Dict, List


def compute_prompt_cache_key(prompt: str, model: str = "default") -> str:
    """Return a deterministic SHA-256 cache key for a normalized prompt and model."""
    normalized = " ".join(prompt.strip().split())
    raw = f"{model.strip().lower()}::{normalized}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def select_next_provider(providers: List[str], failed_providers: List[str]) -> str | None:
    """Return the first provider in the fallback chain that has not failed yet."""
    failed = {p.strip().lower() for p in failed_providers}
    for provider in providers:
        if provider.strip().lower() not in failed:
            return provider
    return None
