"""
Lightweight thread-safe sliding-window and token bucket in-memory rate limiter for Flask.

Provides IP-based and route-based throttling to defend computationally expensive endpoints
(such as multi-agent LLM analysis and mock interview answer evaluation) against denial-of-service,
brute-force abuse, and third-party quota exhaustion.
"""

import time
import threading
from typing import Dict, List, Optional, Tuple, Callable, Any
from functools import wraps
from flask import request, jsonify, flash, redirect, url_for, make_response, render_template
import logging
from db.connection import open_sqlite_connection

logger = logging.getLogger(__name__)


class InMemoryRateLimiter:
    """
    Sliding-window rate limiter maintaining request timestamps per client identifier.
    Thread-safe implementation with automatic background cleanup of stale records.
    """

    def __init__(self, default_limit: int = 60, default_window_seconds: int = 60):
        self.default_limit = default_limit
        self.default_window_seconds = default_window_seconds
        self._records: Dict[str, List[float]] = {}
        self._lock = threading.Lock()

    def get_client_ip(self) -> str:
        """
        Extracts genuine client IP address using trusted reverse-proxy settings.
        """
        from utils.proxy_security import get_client_ip

        return get_client_ip(request)

    def is_allowed(
        self, key: str, max_requests: int, window_seconds: int
    ) -> Tuple[bool, int, float]:
        """
        Checks whether the specified key has exceeded max_requests in window_seconds.

        Returns:
            Tuple[bool, int, float]:
                - allowed: True if request is allowed, False if throttled
                - remaining: Number of permitted requests left in current window
                - reset_seconds: Seconds until current sliding window expires
        """
        now = time.time()
        cutoff = now - window_seconds

        with self._lock:
            # Retrieve or initialize timestamp history
            timestamps = self._records.get(key, [])
            # Filter out timestamps older than the sliding window cutoff
            fresh_timestamps = [ts for ts in timestamps if ts > cutoff]

            if len(fresh_timestamps) >= max_requests:
                earliest_active_ts = fresh_timestamps[0]
                reset_seconds = max(1.0, (earliest_active_ts + window_seconds) - now)
                self._records[key] = fresh_timestamps
                return False, 0, reset_seconds

            fresh_timestamps.append(now)
            self._records[key] = fresh_timestamps
            remaining = max(0, max_requests - len(fresh_timestamps))
            earliest_active_ts = fresh_timestamps[0]
            reset_seconds = max(1.0, (earliest_active_ts + window_seconds) - now)
            return True, remaining, reset_seconds

    def get_remaining(
        self, key: str, max_requests: int, window_seconds: int
    ) -> Tuple[int, int, float]:
        """
        Calculates remaining permitted requests and reset seconds without consuming an attempt (#652).

        Returns:
            Tuple[int, int, float]:
                - remaining: Number of permitted requests left in current window
                - max_requests: Configured ceiling for window
                - reset_seconds: Seconds until earliest timestamp in window expires (0.0 if empty)
        """
        now = time.time()
        cutoff = now - window_seconds

        with self._lock:
            timestamps = self._records.get(key, [])
            fresh_timestamps = [ts for ts in timestamps if ts > cutoff]
            self._records[key] = fresh_timestamps

            used = len(fresh_timestamps)
            remaining = max(0, max_requests - used)
            if fresh_timestamps:
                earliest_active_ts = fresh_timestamps[0]
                reset_seconds = max(1.0, (earliest_active_ts + window_seconds) - now)
            else:
                reset_seconds = 0.0

            return remaining, max_requests, reset_seconds

    def reset(self):
        """Clears all in-memory rate limit records (useful for test isolation)."""
        with self._lock:
            self._records.clear()


# Global rate limiter instance
import os as _os
import sqlite3 as _sqlite3
import json as _json
import tempfile as _tempfile


class SharedRateLimiter(InMemoryRateLimiter):
    """
    Sliding-window rate limiter backed by SQLite so instances sharing a writable
    filesystem enforce the same limits (#1039).
    """

    def __init__(
        self,
        db_path: Optional[str] = None,
        default_limit: int = 60,
        default_window_seconds: int = 60,
    ):
        super().__init__(
            default_limit=default_limit,
            default_window_seconds=default_window_seconds,
        )
        default_db_path = _os.path.join(
            _tempfile.gettempdir() if _os.environ.get("VERCEL") == "1"
            else _os.path.join(_os.path.dirname(_os.path.dirname(__file__)), "instance"),
            "rate_limits.db",
        )
        self.db_path = db_path or _os.environ.get("RATE_LIMIT_DB_PATH") or default_db_path
        _os.makedirs(_os.path.dirname(_os.path.abspath(self.db_path)), exist_ok=True)
        self._init_db()

    def _connect(self) -> _sqlite3.Connection:
        conn = open_sqlite_connection(self.db_path, timeout=10.0, isolation_level=None)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS rate_limit_records (
                        rate_key TEXT PRIMARY KEY,
                        timestamps_json TEXT NOT NULL,
                        updated_at REAL NOT NULL
                    )
                    """
                )
            finally:
                conn.close()

    def is_allowed(
        self, key: str, max_requests: int, window_seconds: int
    ) -> Tuple[bool, int, float]:
        now = time.time()
        cutoff = now - window_seconds

        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT timestamps_json FROM rate_limit_records WHERE rate_key = ?",
                    (key,),
                ).fetchone()
                timestamps = _json.loads(row[0]) if row else []
                fresh = [ts for ts in timestamps if ts > cutoff]

                if len(fresh) >= max_requests:
                    earliest = fresh[0]
                    reset_seconds = max(1.0, (earliest + window_seconds) - now)
                    conn.execute(
                        "INSERT OR REPLACE INTO rate_limit_records (rate_key, timestamps_json, updated_at) VALUES (?, ?, ?)",
                        (key, _json.dumps(fresh), now),
                    )
                    conn.execute("COMMIT")
                    return False, 0, reset_seconds

                fresh.append(now)
                conn.execute(
                    "INSERT OR REPLACE INTO rate_limit_records (rate_key, timestamps_json, updated_at) VALUES (?, ?, ?)",
                    (key, _json.dumps(fresh), now),
                )
                conn.execute("COMMIT")
                remaining = max(0, max_requests - len(fresh))
                earliest = fresh[0]
                reset_seconds = max(1.0, (earliest + window_seconds) - now)
                return True, remaining, reset_seconds
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
                raise
            finally:
                conn.close()

    def get_remaining(
        self, key: str, max_requests: int, window_seconds: int
    ) -> Tuple[int, int, float]:
        now = time.time()
        cutoff = now - window_seconds

        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT timestamps_json FROM rate_limit_records WHERE rate_key = ?",
                    (key,),
                ).fetchone()
                timestamps = _json.loads(row[0]) if row else []
                fresh = [ts for ts in timestamps if ts > cutoff]
                used = len(fresh)
                remaining = max(0, max_requests - used)
                reset_seconds = (
                    max(1.0, (fresh[0] + window_seconds) - now) if fresh else 0.0
                )
                return remaining, max_requests, reset_seconds
            finally:
                conn.close()

    def reset(self):
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("DELETE FROM rate_limit_records")
            finally:
                conn.close()


def create_rate_limiter() -> InMemoryRateLimiter:
    backend = _os.environ.get("RATE_LIMIT_BACKEND", "shared").lower()
    if backend == "memory":
        return InMemoryRateLimiter()
    return SharedRateLimiter()


limiter = create_rate_limiter()


def parse_rate_limit(limit_val: Any) -> Tuple[int, int]:
    """
    Parses a rate limit definition into (max_requests, window_seconds).
    Supports:
        - Flask-Limiter style strings: "5/hour", "30/hour", "100/minute", "10/day", "5/second", "60/min", "10/hr"
        - Tuples or lists: (5, 3600)
        - Integers: 5 (defaults to a 60-second window)
    """
    if limit_val is None:
        return 60, 60

    if isinstance(limit_val, (tuple, list)) and len(limit_val) >= 2:
        try:
            return int(limit_val[0]), int(limit_val[1])
        except (ValueError, TypeError):
            return 60, 60

    if isinstance(limit_val, (int, float)):
        return max(1, int(limit_val)), 60

    val_str = str(limit_val).strip().lower()
    if "/" in val_str:
        parts = val_str.split("/", 1)
        try:
            req_count = max(1, int(parts[0].strip()))
        except ValueError:
            req_count = 60

        unit = parts[1].strip()
        if unit.startswith("s"):
            window = 1
        elif unit.startswith("m"):
            window = 60
        elif unit.startswith("h"):
            window = 3600
        elif unit.startswith("d"):
            window = 86400
        else:
            try:
                window = max(1, int(unit))
            except ValueError:
                window = 60
        return req_count, window

    try:
        return max(1, int(val_str)), 60
    except ValueError:
        return 60, 60


def format_time_hint(seconds: float) -> str:
    """
    Formats the seconds remaining until quota reset into a human-readable hint:
    e.g. 'try again in 59 minutes', 'try again in 1 minute', 'try again in 30 seconds'.
    """
    secs = max(1, int(round(seconds)))
    if secs < 60:
        return f"try again in {secs} second" if secs == 1 else f"try again in {secs} seconds"
    mins = max(1, round(secs / 60))
    return f"try again in {mins} minute" if mins == 1 else f"try again in {mins} minutes"


def get_limit_for_scope(
    scope: Optional[str] = None,
    default_max: Optional[int] = None,
    default_window: Optional[int] = None,
) -> Tuple[int, int]:
    """
    Resolves (max_requests, window_seconds) dynamically from config.py or environment.
    Allows rate limits to be modified centrally without editing route code (#160).
    """
    import os

    norm_scope = scope.upper() if scope else ""

    # Check direct environment variable first
    if norm_scope and os.getenv(f"RATE_LIMIT_{norm_scope}"):
        return parse_rate_limit(os.getenv(f"RATE_LIMIT_{norm_scope}"))
    if "ANALYZE" in norm_scope and os.getenv("RATE_LIMIT_ANALYZE"):
        return parse_rate_limit(os.getenv("RATE_LIMIT_ANALYZE"))
    if "INTERVIEW" in norm_scope and os.getenv("RATE_LIMIT_INTERVIEW"):
        return parse_rate_limit(os.getenv("RATE_LIMIT_INTERVIEW"))

    try:
        import config

        rate_limits = getattr(config, "RATE_LIMITS", {})
        if scope and isinstance(rate_limits, dict) and scope in rate_limits:
            return parse_rate_limit(rate_limits[scope])

        if scope:
            if hasattr(config, f"RATE_LIMIT_{norm_scope}"):
                return parse_rate_limit(getattr(config, f"RATE_LIMIT_{norm_scope}"))
            if "ANALYZE" in norm_scope and hasattr(config, "RATE_LIMIT_ANALYZE"):
                return parse_rate_limit(getattr(config, "RATE_LIMIT_ANALYZE"))
            if "INTERVIEW" in norm_scope and hasattr(config, "RATE_LIMIT_INTERVIEW"):
                return parse_rate_limit(getattr(config, "RATE_LIMIT_INTERVIEW"))

        if default_max is None and hasattr(config, "RATE_LIMIT_DEFAULT"):
            return parse_rate_limit(getattr(config, "RATE_LIMIT_DEFAULT"))

    except Exception as exc:
        logger.warning(f"Error reading rate limit configuration for scope '{scope}': {exc}")

    if os.getenv("RATE_LIMIT_DEFAULT"):
        return parse_rate_limit(os.getenv("RATE_LIMIT_DEFAULT"))

    return (
        default_max if default_max is not None else 60,
        default_window if default_window is not None else 60,
    )


def _map_scope_to_daily_op(scope: Optional[str]) -> Optional[str]:
    if scope in ("analyze", "analyze_submission", "batch_compare"):
        return "analysis"
    if scope in ("interview_eval", "star_eval"):
        return "interview_eval"
    if scope in ("generate_outreach", "summary"):
        return "summary"
    return None


def get_rate_limit_status(
    scope: str = "analyze", client_ip: Optional[str] = None
) -> Dict[str, Any]:
    """
    Returns current rate limit quota status and remaining requests for a scope (#652).
    Allows server-rendered templates and frontend status polls to check usage without consuming quota.
    """
    effective_max, effective_window = get_limit_for_scope(scope=scope)
    if not client_ip:
        try:
            client_ip = limiter.get_client_ip()
        except Exception:
            client_ip = "127.0.0.1"

    bucket_key = f"{scope}:{client_ip}"
    remaining, max_requests, reset_seconds = limiter.get_remaining(
        bucket_key, effective_max, effective_window
    )
    reset_secs_int = int(reset_seconds) + 1 if (remaining < max_requests and reset_seconds > 0) else 0

    status = {
        "scope": scope,
        "limit": max_requests,
        "remaining": remaining,
        "reset_seconds": reset_secs_int,
        "window_seconds": effective_window,
    }

    # Integrate daily per-account (or per-session when logged out) AI quota remaining (#923, #1810)
    try:
        from flask import session as flask_session
        from utils.daily_quota_service import daily_quota_service, resolve_daily_quota_subject

        daily_op = _map_scope_to_daily_op(scope)
        if daily_op:
            subject_id = resolve_daily_quota_subject(
                flask_session,
                include_anonymous_session=(daily_op == "analysis"),
                create_if_missing=True,
            )
            if subject_id:
                d_status = daily_quota_service.get_quota_status(user_id=subject_id, operation=daily_op)
                if d_status.get("enabled", True):
                    status["daily_limit"] = d_status["limit"]
                    status["daily_remaining"] = d_status["remaining"]
                    status["daily_used"] = d_status["used"]
                    status["daily_reset_seconds"] = d_status["reset_seconds"]
                    status["daily_reset_time"] = d_status["reset_time"]
                    status["daily_reset_in_text"] = d_status.get("reset_in_text", "")
                    status["timezone"] = d_status.get("timezone", "")
    except Exception:
        pass

    return status


def rate_limit(
    max_requests: Optional[int] = None,
    window_seconds: Optional[int] = None,
    scope: Optional[str] = None,
    is_api: Optional[bool] = None,
    redirect_endpoint: str = "index",
):
    """
    Decorator for Flask view endpoints enforcing request throttling (#160, #652).
    Dynamically loads configurable limits from config.py / environment variables.
    Returns HTTP 429 with Retry-After and X-RateLimit-* headers, a friendly message, and live countdown data.

    Parameters:
        max_requests: Optional override for max requests within window_seconds.
        window_seconds: Optional override for sliding window duration in seconds.
        scope: Unique string identifier for endpoint throttling group (e.g. 'analyze', 'interview_eval').
        is_api: If True, returns HTTP 429 JSON; if False, renders 429 UI template; if None, detects automatically.
        redirect_endpoint: Fallback endpoint for non-API route.
    """
    def decorator(f: Callable):
        @wraps(f)
        def wrapped(*args, **kwargs):
            try:
                import os
                import config
                env_enabled = os.getenv("RATE_LIMIT_ENABLED")
                if env_enabled is not None:
                    if env_enabled.lower() in ("false", "0", "no", "off"):
                        return f(*args, **kwargs)
                elif hasattr(config, "RATE_LIMIT_ENABLED") and not config.RATE_LIMIT_ENABLED:
                    return f(*args, **kwargs)
            except Exception:
                pass

            effective_max, effective_window = get_limit_for_scope(
                scope=scope or f.__name__,
                default_max=max_requests,
                default_window=window_seconds,
            )

            # Check Daily Per-Account (or Per-Session when logged out) AI Quota (#923, #1810)
            from flask import session as flask_session
            from utils.daily_quota_service import (
                daily_quota_service,
                format_reset_countdown,
                resolve_daily_quota_subject,
            )

            daily_op = _map_scope_to_daily_op(scope)
            subject_id = resolve_daily_quota_subject(
                flask_session,
                include_anonymous_session=(daily_op == "analysis"),
                create_if_missing=True,
            )
            daily_status: Optional[Dict[str, Any]] = None

            if subject_id and daily_op:
                try:
                    quota_ok, q_status = daily_quota_service.consume_quota(user_id=subject_id, operation=daily_op)
                    daily_status = q_status
                    if not quota_ok:
                        reset_secs = q_status["reset_seconds"]
                        time_str = q_status.get("reset_in_text") or format_reset_countdown(reset_secs)
                        friendly_message = (
                            f"You have reached your daily limit of {q_status['limit']} {daily_op} requests. "
                            f"Daily quota resets at midnight in {time_str}."
                        )
                        logger.warning(f"Daily quota exhausted for subject {subject_id} on operation '{daily_op}'.")

                        is_json_request = (
                            is_api is True
                            or (is_api is None and (
                                request.is_json
                                or request.path.startswith("/api/")
                                or request.headers.get("Accept") == "application/json"
                                or request.headers.get("X-Requested-With") == "XMLHttpRequest"
                            ))
                        )

                        if is_json_request:
                            resp = jsonify({
                                "success": False,
                                "code": "rate_limit_exceeded",
                                "error": "Daily Quota Exceeded",
                                "message": friendly_message,
                                "daily_limit": q_status["limit"],
                                "daily_remaining": 0,
                                "daily_used": q_status["used"],
                                "reset_seconds": reset_secs,
                                "reset_time": q_status["reset_time"],
                                "reset_in_text": time_str,
                            })
                            resp.status_code = 429
                            resp.headers["Retry-After"] = str(reset_secs)
                            resp.headers["X-Daily-Limit"] = str(q_status["limit"])
                            resp.headers["X-Daily-Remaining"] = "0"
                            resp.headers["X-Daily-Reset"] = str(reset_secs)
                            return resp

                        try:
                            html_content = render_template(
                                "429.html",
                                message=friendly_message,
                                retry_hint=f"try again tomorrow (resets in {time_str})",
                                retry_after=reset_secs,
                                retry_after_seconds=reset_secs,
                                scope=daily_op,
                            )
                            resp = make_response(html_content, 429)
                        except Exception:
                            flash(friendly_message, "error")
                            resp = make_response(redirect(url_for(redirect_endpoint)))
                        resp.headers["Retry-After"] = str(reset_secs)
                        resp.headers["X-Daily-Limit"] = str(q_status["limit"])
                        resp.headers["X-Daily-Remaining"] = "0"
                        resp.headers["X-Daily-Reset"] = str(reset_secs)
                        return resp
                except Exception as q_err:
                    logger.error(f"Error checking daily quota for subject {subject_id}: {q_err}")

            client_ip = limiter.get_client_ip()
            bucket_key = f"{scope or f.__name__}:{client_ip}"

            allowed, remaining, reset_seconds = limiter.is_allowed(
                bucket_key, effective_max, effective_window
            )

            if not allowed:
                retry_hint = format_time_hint(reset_seconds)
                retry_after_val = int(reset_seconds) + 1
                retry_after_str = str(retry_after_val)
                friendly_message = (
                    f"You have temporarily exceeded the request rate limit for this action. "
                    f"Please {retry_hint}."
                )

                from utils.security_activity_service import anonymize_ip
                safe_client_ip = anonymize_ip(client_ip)
                logger.warning(
                    f"Rate limit exceeded for client {safe_client_ip} on '{scope}'. "
                    f"Throttled for {reset_seconds:.1f}s ({retry_hint})."
                )

                # Detect whether request is API / AJAX
                is_json_request = (
                    is_api is True
                    or (is_api is None and (
                        request.is_json
                        or request.path.startswith("/api/")
                        or request.headers.get("Accept") == "application/json"
                        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
                    ))
                )

                if is_json_request:
                    response = jsonify({
                        "success": False,
                        "code": "rate_limit_exceeded",
                        "error": "Too Many Requests",
                        "message": friendly_message,
                        "retry_after": retry_after_val,
                        "retry_after_seconds": retry_after_val,
                        "retry_after_hint": retry_hint,
                        "limit": effective_max,
                        "remaining": 0,
                    })
                    response.status_code = 429
                    response.headers["Retry-After"] = retry_after_str
                    response.headers["X-RateLimit-Limit"] = str(effective_max)
                    response.headers["X-RateLimit-Remaining"] = "0"
                    response.headers["X-RateLimit-Reset"] = retry_after_str
                    return response

                # Non-API / Browser UI: render friendly 429 page
                try:
                    html_content = render_template(
                        "429.html",
                        message=friendly_message,
                        retry_hint=retry_hint,
                        retry_after=retry_after_val,
                        retry_after_seconds=retry_after_val,
                        scope=scope or f.__name__,
                    )
                    resp = make_response(html_content, 429)
                except Exception as err:
                    logger.warning(f"Failed to render 429.html: {err}")
                    flash(friendly_message, "error")
                    resp = make_response(
                        f"<!DOCTYPE html><html><head><title>429 Too Many Requests</title></head>"
                        f"<body style='font-family:sans-serif;text-align:center;padding:50px;'>"
                        f"<h1>429 - Too Many Requests</h1><p>{friendly_message}</p>"
                        f"<p><a href='/'>Return to Home</a></p></body></html>",
                        429,
                    )

                resp.headers["Retry-After"] = retry_after_str
                resp.headers["X-RateLimit-Limit"] = str(effective_max)
                resp.headers["X-RateLimit-Remaining"] = "0"
                resp.headers["X-RateLimit-Reset"] = retry_after_str
                return resp

            # Successful allowed request: append X-RateLimit and X-Daily headers (#652, #1810)
            result = f(*args, **kwargs)
            resp = make_response(result)
            resp.headers["X-RateLimit-Limit"] = str(effective_max)
            resp.headers["X-RateLimit-Remaining"] = str(remaining)
            resp.headers["X-RateLimit-Reset"] = str(int(reset_seconds) + 1)
            if daily_status and daily_status.get("enabled", True):
                resp.headers["X-Daily-Limit"] = str(daily_status["limit"])
                resp.headers["X-Daily-Remaining"] = str(daily_status["remaining"])
                resp.headers["X-Daily-Reset"] = str(daily_status["reset_seconds"])
            return resp

        return wrapped
    return decorator
