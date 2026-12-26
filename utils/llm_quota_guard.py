"""Scoped LLM API key resolution, kill switch, and per-user quota guard (#2774)."""

from __future__ import annotations

import os


def is_llm_kill_switch_active() -> bool:
    """Returns True when the global LLM emergency kill switch is enabled."""
    return os.getenv("LLM_KILL_SWITCH", "false").strip().lower() in ("true", "1", "yes")


def get_scoped_llm_api_key(feature: str) -> str:
    """Resolves a feature-scoped API key, falling back to the global GEMINI_API_KEY."""
    normalized = "".join(ch if ch.isalnum() else "_" for ch in str(feature or "").upper()).strip("_")
    if normalized:
        scoped = os.getenv(f"GEMINI_API_KEY_{normalized}", "").strip()
        if scoped:
            return scoped
    return os.getenv("GEMINI_API_KEY", "").strip()


def is_within_daily_quota(used_calls: int, *, limit: int = 50) -> bool:
    """Checks whether a user has remaining daily LLM calls."""
    return not is_llm_kill_switch_active() and int(used_calls) < max(0, int(limit))
