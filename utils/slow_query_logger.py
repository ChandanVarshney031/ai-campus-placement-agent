"""
utils/slow_query_logger.py
Slow Database Query Logging & Monitoring Service (#926, #3404).

Provides privacy-safe slow query detection and logging:
- Off by default (`SLOW_QUERY_LOGGING_ENABLED = False`).
- Configurable threshold in milliseconds (`SLOW_QUERY_THRESHOLD_MS`, overridable via
  `config` or Flask `app.config`).
- STRICT PRIVACY GUARANTEE:
  Logs only the normalized query statement shape (e.g.,
  ``SELECT ... WHERE student_id = ?``) with literals scrubbed and parameter values
  never captured.
"""

from __future__ import annotations

import collections
import datetime as dt
import logging
import re
from typing import Any, Dict, List, Optional

import config

logger = logging.getLogger(__name__)

# In-memory circular buffer for recent slow queries (useful for testing & admin diagnostics)
_MAX_BUFFER_SIZE = 100
_recent_slow_queries: collections.deque[Dict[str, Any]] = collections.deque(
    maxlen=_MAX_BUFFER_SIZE
)

_SQL_SINGLE_QUOTED_RE = re.compile(r"'(?:''|[^'])*'")
_SQL_NUMERIC_LITERAL_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?(?![A-Za-z0-9_])")
_SQL_IN_LIST_RE = re.compile(r"\bIN\s*\(\s*\?(?:\s*,\s*\?)+\s*\)", re.IGNORECASE)


def _flask_app_config() -> Optional[Any]:
    """Return active Flask app.config mapping when executing inside an app context."""
    try:
        from flask import current_app, has_app_context

        if has_app_context():
            return current_app.config
    except Exception:
        pass
    return None


def is_slow_query_logging_enabled() -> bool:
    """Return whether slow query logging is currently active."""
    app_cfg = _flask_app_config()
    if app_cfg is not None and "SLOW_QUERY_LOGGING_ENABLED" in app_cfg:
        return bool(app_cfg["SLOW_QUERY_LOGGING_ENABLED"])
    return bool(getattr(config, "SLOW_QUERY_LOGGING_ENABLED", False))


def get_slow_query_threshold_ms() -> float:
    """Return the configured slow query threshold in milliseconds."""
    app_cfg = _flask_app_config()
    if app_cfg is not None and "SLOW_QUERY_THRESHOLD_MS" in app_cfg:
        return max(0.0, float(app_cfg["SLOW_QUERY_THRESHOLD_MS"]))
    return max(0.0, float(getattr(config, "SLOW_QUERY_THRESHOLD_MS", 100.0)))


def normalize_query_shape(sql: str) -> str:
    """Normalize SQL statement whitespace and scrub inline literal values (#3404)."""
    if not sql:
        return ""
    collapsed = " ".join(str(sql).strip().split())
    scrubbed = _SQL_SINGLE_QUOTED_RE.sub("?", collapsed)
    scrubbed = _SQL_NUMERIC_LITERAL_RE.sub("?", scrubbed)
    scrubbed = _SQL_IN_LIST_RE.sub("IN (?)", scrubbed)
    return scrubbed


def record_slow_query(
    sql: str,
    duration_ms: float,
) -> Optional[Dict[str, Any]]:
    """Evaluate query duration and log the normalized statement if >= threshold.

    Strict Privacy Guarantee:
    - Never receives or logs parameter values.
    - Scrubs literal values before logging.
    """
    if not is_slow_query_logging_enabled():
        return None

    threshold_ms = get_slow_query_threshold_ms()
    dur = max(0.0, float(duration_ms))

    if dur < threshold_ms:
        return None

    query_shape = normalize_query_shape(sql)
    entry = {
        "query_shape": query_shape,
        "duration_ms": round(dur, 2),
        "threshold_ms": round(threshold_ms, 2),
        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
    }

    _recent_slow_queries.append(entry)

    logger.warning(
        "[SLOW QUERY] %.2fms (threshold: %.2fms) | %s",
        dur,
        threshold_ms,
        query_shape,
    )
    return entry


def get_recent_slow_queries() -> List[Dict[str, Any]]:
    """Return a list of captured slow query records from the in-memory buffer."""
    return list(_recent_slow_queries)


def clear_recent_slow_queries() -> None:
    """Clear the in-memory slow query records (primarily for test isolation)."""
    _recent_slow_queries.clear()
