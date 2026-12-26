"""OAuth state/nonce constant-time validation and PKCE S256 helpers (#2775)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets


def generate_pkce_pair() -> tuple[str, str]:
    """Generates a (code_verifier, code_challenge_s256) pair per RFC 7636."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def verify_oauth_state(expected_state: str, received_state: str) -> bool:
    """Validates OAuth CSRF state parameter in constant time."""
    if not expected_state or not received_state:
        return False
    return hmac.compare_digest(str(expected_state), str(received_state))
