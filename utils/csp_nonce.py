"""
CSP Nonce Generator & Header Builder (utils/csp_nonce.py)
=========================================================
Generates per-request cryptographic nonces for Content-Security-Policy
`script-src` directives so approved inline scripts can execute without
enabling `'unsafe-inline'` (#1296, #3409).
"""

from __future__ import annotations

import base64
import os
from typing import Any


def generate_csp_nonce() -> str:
    """Generates a 128-bit cryptographic nonce encoded cleanly without characters invalid in CSP."""
    return base64.b64encode(os.urandom(16)).decode("ascii")


def get_csp_nonce() -> str:
    """Return the active per-request CSP nonce (generating and storing on ``flask.g`` if needed)."""
    try:
        from flask import g, has_request_context

        if not has_request_context():
            return ""
        nonce = getattr(g, "csp_nonce", None)
        if not nonce:
            nonce = generate_csp_nonce()
            g.csp_nonce = nonce
        return str(nonce)
    except Exception:
        return ""


def build_strict_csp_header(nonce: str) -> str:
    """Builds a strict Content-Security-Policy header using the per-page nonce."""
    return (
        f"default-src 'self'; "
        f"script-src 'self' 'nonce-{nonce}'; "
        f"style-src 'self' 'unsafe-inline'; "
        f"font-src 'self' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://fonts.gstatic.com data:; "
        f"object-src 'none'; "
        f"base-uri 'self';"
    )


def attach_csp_nonce_to_response(response: Any, nonce: str) -> Any:
    """Attach a strict nonce-based Content-Security-Policy header onto a Flask response."""
    response.headers["Content-Security-Policy"] = build_strict_csp_header(nonce)
    return response
