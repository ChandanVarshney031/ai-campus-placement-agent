"""
One-Time Submission Token & Double-Submit Guard (#2938)
======================================================
Prevents duplicate AI calls and duplicate database records caused by double
clicks or slow-network retries on resume analysis and mock interview forms.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import secrets
import threading
import time
from typing import Any, Dict, Mapping, Optional, Tuple

import config

DEFAULT_SUBMISSION_WINDOW_SECONDS = 300.0
DEFAULT_INFLIGHT_WAIT_SECONDS = 10.0


@dataclass
class _SubmissionEntry:
    scope: str
    owner_id: str
    token: str
    status: str = "in_flight"  # "in_flight" | "completed"
    created_at: float = field(default_factory=time.monotonic)
    expires_at: float = 0.0
    done_event: threading.Event = field(default_factory=threading.Event)
    result_payload: Optional[Dict[str, Any]] = None
    status_code: int = 200
    redirect_url: Optional[str] = None
    analysis_id: Optional[str] = None


@dataclass(frozen=True)
class TokenClaimResult:
    """Outcome returned when claiming a one-time submission token."""

    acquired: bool
    is_duplicate: bool
    status: str  # "new" | "completed" | "in_flight"
    result_payload: Optional[Dict[str, Any]] = None
    status_code: int = 200
    redirect_url: Optional[str] = None
    analysis_id: Optional[str] = None


def generate_submission_token() -> str:
    """Generate a cryptographically random one-time form submission token."""
    return secrets.token_urlsafe(24)


def extract_submission_token(
    req: Any,
    json_body: Optional[Mapping[str, Any]] = None,
) -> str:
    """Extract submission token from form fields, headers, JSON body, or query params."""
    candidates: list[Any] = []
    if json_body and isinstance(json_body, Mapping):
        candidates.append(json_body.get("submission_token"))
    form = getattr(req, "form", None)
    if form is not None:
        candidates.append(form.get("submission_token"))
    headers = getattr(req, "headers", None)
    if headers is not None:
        candidates.append(headers.get("X-Submission-Token"))
    args = getattr(req, "args", None)
    if args is not None:
        candidates.append(args.get("submission_token"))

    for raw in candidates:
        if isinstance(raw, str) and raw.strip():
            return raw.strip()[:128]
    return ""


class SubmissionTokenGuard:
    """Thread-safe short-window registry deduplicating one-time form tokens."""

    def __init__(self, default_window_seconds: float = DEFAULT_SUBMISSION_WINDOW_SECONDS) -> None:
        self.default_window_seconds = float(default_window_seconds)
        self._lock = threading.Lock()
        self._entries: Dict[Tuple[str, str, str], _SubmissionEntry] = {}

    def _resolve_window(self, window_seconds: Optional[float] = None) -> float:
        if window_seconds is not None:
            return max(1.0, float(window_seconds))
        configured = getattr(config, "SUBMISSION_TOKEN_WINDOW_SECONDS", self.default_window_seconds)
        try:
            return max(1.0, float(configured))
        except (TypeError, ValueError):
            return self.default_window_seconds

    def _prune_expired_locked(self, now: float) -> None:
        expired_keys = [
            key
            for key, entry in self._entries.items()
            if entry.expires_at > 0 and now >= entry.expires_at
        ]
        for key in expired_keys:
            entry = self._entries.pop(key, None)
            if entry is not None:
                entry.done_event.set()

    def claim(
        self,
        token: str,
        *,
        scope: str,
        owner_id: str = "",
        window_seconds: Optional[float] = None,
        wait_seconds: float = DEFAULT_INFLIGHT_WAIT_SECONDS,
    ) -> TokenClaimResult:
        """Attempt to claim a one-time token or return the cached result for duplicates."""
        clean_token = (token or "").strip()
        if not clean_token:
            return TokenClaimResult(acquired=True, is_duplicate=False, status="new")

        key = (str(scope), str(owner_id), clean_token)
        ttl = self._resolve_window(window_seconds)
        now = time.monotonic()

        wait_entry: Optional[_SubmissionEntry] = None
        with self._lock:
            self._prune_expired_locked(now)
            existing = self._entries.get(key)
            if existing is None:
                entry = _SubmissionEntry(
                    scope=key[0],
                    owner_id=key[1],
                    token=clean_token,
                    status="in_flight",
                    created_at=now,
                    expires_at=now + ttl,
                )
                self._entries[key] = entry
                return TokenClaimResult(acquired=True, is_duplicate=False, status="new")

            if existing.status == "completed":
                return TokenClaimResult(
                    acquired=False,
                    is_duplicate=True,
                    status="completed",
                    result_payload=dict(existing.result_payload) if existing.result_payload is not None else None,
                    status_code=existing.status_code,
                    redirect_url=existing.redirect_url,
                    analysis_id=existing.analysis_id,
                )
            wait_entry = existing

        # Wait briefly if the first request is still running
        if wait_entry is not None and wait_seconds > 0:
            wait_entry.done_event.wait(timeout=wait_seconds)

        with self._lock:
            latest = self._entries.get(key)
            if latest is None:
                # Released because first attempt failed before producing a result
                fresh = _SubmissionEntry(
                    scope=key[0],
                    owner_id=key[1],
                    token=clean_token,
                    status="in_flight",
                    created_at=time.monotonic(),
                    expires_at=time.monotonic() + ttl,
                )
                self._entries[key] = fresh
                return TokenClaimResult(acquired=True, is_duplicate=False, status="new")

            if latest.status == "completed":
                return TokenClaimResult(
                    acquired=False,
                    is_duplicate=True,
                    status="completed",
                    result_payload=dict(latest.result_payload) if latest.result_payload is not None else None,
                    status_code=latest.status_code,
                    redirect_url=latest.redirect_url,
                    analysis_id=latest.analysis_id,
                )

            return TokenClaimResult(
                acquired=False,
                is_duplicate=True,
                status="in_flight",
                status_code=202,
            )

    def complete(
        self,
        token: str,
        *,
        scope: str,
        owner_id: str = "",
        result_payload: Optional[Dict[str, Any]] = None,
        status_code: int = 200,
        redirect_url: Optional[str] = None,
        analysis_id: Optional[str] = None,
        window_seconds: Optional[float] = None,
    ) -> None:
        """Record the single completed result for an active token and wake concurrent waiters."""
        clean_token = (token or "").strip()
        if not clean_token:
            return
        key = (str(scope), str(owner_id), clean_token)
        ttl = self._resolve_window(window_seconds)
        now = time.monotonic()

        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                entry = _SubmissionEntry(
                    scope=key[0],
                    owner_id=key[1],
                    token=clean_token,
                    created_at=now,
                )
                self._entries[key] = entry
            entry.status = "completed"
            entry.result_payload = dict(result_payload) if result_payload is not None else None
            entry.status_code = int(status_code)
            entry.redirect_url = redirect_url
            entry.analysis_id = analysis_id
            entry.expires_at = now + ttl
            entry.done_event.set()

    def release(self, token: str, *, scope: str, owner_id: str = "") -> None:
        """Release an in-flight token when validation or server error aborts execution."""
        clean_token = (token or "").strip()
        if not clean_token:
            return
        key = (str(scope), str(owner_id), clean_token)
        with self._lock:
            entry = self._entries.pop(key, None)
            if entry is not None:
                entry.done_event.set()

    def clear(self) -> None:
        """Clear all tracked tokens (intended for test isolation)."""
        with self._lock:
            for entry in self._entries.values():
                entry.done_event.set()
            self._entries.clear()


submission_guard = SubmissionTokenGuard()


def clear_submission_tokens() -> None:
    """Clear the global submission token guard registry."""
    submission_guard.clear()
