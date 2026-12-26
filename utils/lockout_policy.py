"""Constant-time token comparison and exponential lockout policy (#2767)."""

from __future__ import annotations

import hashlib
import hmac


def hash_reset_token(raw_token: str) -> str:
    """Returns the SHA-256 hex digest of a single-use reset or OTP token for storage."""
    return hashlib.sha256(str(raw_token or "").encode("utf-8")).hexdigest()


def constant_time_token_match(presented_token: str, stored_digest_hex: str) -> bool:
    """Compares the SHA-256 digest of `presented_token` with `stored_digest_hex` in constant time."""
    if not presented_token or not stored_digest_hex:
        return False
    return hmac.compare_digest(hash_reset_token(presented_token), str(stored_digest_hex))


def compute_lockout_seconds(failed_attempts: int, *, base_seconds: int = 30, max_seconds: int = 3600, threshold: int = 5) -> int:
    """Computes exponential lockout duration once `failed_attempts >= threshold`."""
    attempts = int(failed_attempts)
    if attempts < threshold:
        return 0
    exponent = min(attempts - threshold, 8)
    return min(max_seconds, base_seconds * (2 ** exponent))
