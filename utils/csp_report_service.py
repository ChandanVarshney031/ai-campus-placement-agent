"""
Content-Security-Policy (CSP) Report-Only & Violation Summary Service (#928)
============================================================================
Provides:
1. Stricter candidate `Content-Security-Policy-Report-Only` policy builder so
   admins can observe what a tightened policy would block without breaking users.
2. Strict validation, size-limiting, and privacy sanitization of incoming
   CSP violation reports (`application/csp-report`, `application/reports+json`,
   or `application/json`).
3. Compact, de-duplicated `(directive, blocked_host, hit_count)` storage:
   - Never stores query strings, paths, fragments, userinfo, `document-uri`,
     `referrer`, `source-file`, `script-sample`, IPs, or user identifiers.
4. Query and reset helpers for the administrative violation summary page.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import config

logger = logging.getLogger(__name__)


def _get_connection(*args, **kwargs):
    from db.connection import get_connection
    return get_connection(*args, **kwargs)


def _transaction(*args, **kwargs):
    from db.connection import transaction
    return transaction(*args, **kwargs)

DEFAULT_MAX_REPORT_BYTES = 16384
MAX_DIRECTIVE_LENGTH = 64
MAX_HOST_LENGTH = 253
MAX_BATCH_REPORTS = 20

_DIRECTIVE_PATTERN = re.compile(r"^[a-z0-9-]+$")
_VALID_CSP_KEYWORDS = frozenset({
    "inline",
    "eval",
    "unsafe-inline",
    "unsafe-eval",
    "unsafe-hashes",
    "wasm-eval",
    "wasm-unsafe-eval",
    "self",
    "none",
    "data",
    "blob",
    "filesystem",
    "mediastream",
    "about",
    "asset",
    "script",
    "strict-dynamic",
    "report-sample",
    "trusted-types-eval",
    "unknown",
})
_NON_NETWORK_SCHEMES = frozenset({
    "data",
    "blob",
    "javascript",
    "about",
    "filesystem",
    "mediastream",
    "chrome-extension",
    "moz-extension",
    "safari-extension",
})


class CSPReportError(ValueError):
    """Base error for CSP violation report ingestion."""


class CSPReportTooLargeError(CSPReportError):
    """Raised when an incoming CSP violation report exceeds the configured size limit."""


class CSPReportValidationError(CSPReportError):
    """Raised when an incoming CSP violation report is malformed or missing required fields."""


def get_max_report_bytes() -> int:
    """Returns configured maximum byte size for incoming CSP report payloads."""
    try:
        val = int(getattr(config, "CSP_REPORT_MAX_BYTES", DEFAULT_MAX_REPORT_BYTES))
        return max(256, val)
    except (TypeError, ValueError):
        return DEFAULT_MAX_REPORT_BYTES


def build_csp_report_only_header(
    report_uri: str = "/api/csp-report",
    captcha_provider: Optional[str] = None,
    captcha_enabled: Optional[bool] = None,
    nonce: Optional[str] = None,
) -> str:
    """
    Constructs a stricter candidate `Content-Security-Policy-Report-Only` header value.
    Tightens unsafe script/style/img/connect/font/object/base/form directives relative to
    the enforced CSP so admins can audit real violations safely before enforcing.
    """
    if captcha_enabled is None:
        try:
            from utils.captcha import is_captcha_enabled, get_captcha_provider
            captcha_enabled = is_captcha_enabled()
            captcha_provider = get_captcha_provider() if captcha_enabled else ""
        except Exception:
            captcha_enabled = False
            captcha_provider = ""

    script_sources = ["'self'"]
    if nonce:
        script_sources.append(f"'nonce-{nonce}'")
    script_sources.extend(["https://cdn.jsdelivr.net", "https://cdnjs.cloudflare.com"])
    style_sources = ["'self'", "https://cdn.jsdelivr.net", "https://cdnjs.cloudflare.com", "https://fonts.googleapis.com"]
    connect_sources = ["'self'"]
    frame_sources = ["'self'"]

    if captcha_enabled:
        if captcha_provider == "turnstile":
            script_sources.append("https://challenges.cloudflare.com")
            frame_sources.append("https://challenges.cloudflare.com")
            connect_sources.append("https://challenges.cloudflare.com")
        elif captcha_provider == "hcaptcha":
            script_sources.extend(["https://js.hcaptcha.com", "https://newassets.hcaptcha.com"])
            frame_sources.extend(["https://newassets.hcaptcha.com", "https://*.hcaptcha.com"])
            connect_sources.extend(["https://api.hcaptcha.com", "https://newassets.hcaptcha.com"])
            style_sources.append("https://newassets.hcaptcha.com")

    directives = [
        "default-src 'self'",
        f"script-src {' '.join(script_sources)}",
        f"style-src {' '.join(style_sources)}",
        "font-src 'self' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://fonts.gstatic.com data:",
        "img-src 'self' data:",
        f"connect-src {' '.join(connect_sources)}",
        f"frame-src {' '.join(frame_sources)}",
        "frame-ancestors 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        f"report-uri {report_uri}",
    ]
    return "; ".join(directives)


def normalize_directive(raw_directive: Any) -> Optional[str]:
    """
    Normalizes and validates a CSP directive name (e.g. 'script-src-elem' or 'script-src').
    Rejects non-strings, empty strings, overly long values, or invalid characters.
    """
    if not isinstance(raw_directive, str):
        return None
    token = raw_directive.strip().lower().split()[0] if raw_directive.strip() else ""
    if not token or len(token) > MAX_DIRECTIVE_LENGTH:
        return None
    if not _DIRECTIVE_PATTERN.match(token):
        return None
    return token


def extract_blocked_host(raw_blocked_uri: Any) -> str:
    """
    Extracts ONLY the host (with optional port) or CSP keyword from `blocked-uri` / `blockedURL`.
    Strictly strips paths, query strings (`?...`), fragments (`#...`), credentials, and payloads.
    """
    if not isinstance(raw_blocked_uri, str):
        return "unknown"

    cleaned = raw_blocked_uri.strip().strip("'\"")
    if not cleaned:
        return "unknown"

    # Strip control characters immediately
    cleaned = re.sub(r"[\x00-\x1f\x7f]", "", cleaned)
    if not cleaned:
        return "unknown"

    lower = cleaned.lower()
    if lower in _VALID_CSP_KEYWORDS:
        return lower

    # Check non-network schemes (data:..., blob:..., about:..., inline/eval variants)
    if ":" in lower:
        scheme_candidate = lower.split(":", 1)[0]
        if scheme_candidate in _NON_NETWORK_SCHEMES:
            return scheme_candidate

    # Parse network URLs safely; prepend scheme if bare host/path
    to_parse = cleaned if "://" in cleaned else f"https://{cleaned.lstrip('/')}"
    try:
        parsed = urlparse(to_parse)
        host = (parsed.hostname or "").lower().strip(".")
        if not host:
            return "unknown"
        port = None
        try:
            port = parsed.port
        except ValueError:
            port = None
        result = f"{host}:{port}" if port else host
    except Exception:
        return "unknown"

    # Strict final safety check: never allow query strings, fragments, slashes, or '@'
    if any(ch in result for ch in ("?", "#", "/", "\\", "@", " ")):
        return "unknown"

    return result[:MAX_HOST_LENGTH]


def _extract_single_violation(report_obj: Any) -> Tuple[str, str]:
    """Extracts and validates `(directive, blocked_host)` from a single report dict."""
    if not isinstance(report_obj, dict):
        raise CSPReportValidationError("CSP violation entry must be a JSON object.")

    # Handle legacy {"csp-report": {...}} or Reporting API {"type": "csp-violation", "body": {...}}
    if "csp-report" in report_obj:
        body = report_obj.get("csp-report")
        if not isinstance(body, dict):
            raise CSPReportValidationError("Field 'csp-report' must be a JSON object.")
    elif "body" in report_obj and isinstance(report_obj.get("body"), dict):
        body = report_obj["body"]
    else:
        body = report_obj

    raw_directive = (
        body.get("effective-directive")
        or body.get("effectiveDirective")
        or body.get("violated-directive")
        or body.get("violatedDirective")
        or body.get("directive")
    )
    directive = normalize_directive(raw_directive)
    if not directive:
        raise CSPReportValidationError(
            "Malformed CSP report: missing or invalid violated/effective directive."
        )

    raw_blocked = (
        body.get("blocked-uri")
        if body.get("blocked-uri") is not None
        else body.get("blockedURL")
    )
    if raw_blocked is None:
        raw_blocked = body.get("blocked_uri") or body.get("blocked-host") or ""

    blocked_host = extract_blocked_host(raw_blocked)
    return directive, blocked_host


def parse_csp_report_payload(raw_bytes: bytes) -> List[Tuple[str, str]]:
    """
    Parses and validates raw HTTP body bytes into normalized `(directive, blocked_host)` pairs.
    Enforces payload size caps and rejects malformed JSON or invalid schemas.
    """
    max_bytes = get_max_report_bytes()
    if raw_bytes is None:
        raise CSPReportValidationError("Empty CSP violation report body.")
    if len(raw_bytes) > max_bytes:
        raise CSPReportTooLargeError(
            f"CSP violation report payload exceeds maximum allowed size ({max_bytes} bytes)."
        )
    if not raw_bytes.strip():
        raise CSPReportValidationError("Empty CSP violation report body.")

    try:
        decoded = raw_bytes.decode("utf-8")
        payload = json.loads(decoded)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CSPReportValidationError(f"Malformed JSON in CSP report: {exc}") from exc

    if isinstance(payload, dict):
        return [_extract_single_violation(payload)]

    if isinstance(payload, list):
        if not payload:
            raise CSPReportValidationError("CSP violation report batch cannot be empty.")
        if len(payload) > MAX_BATCH_REPORTS:
            raise CSPReportTooLargeError(
                f"CSP report batch exceeds maximum of {MAX_BATCH_REPORTS} entries."
            )
        results: List[Tuple[str, str]] = []
        for entry in payload:
            # Skip non-CSP Reporting API entries only if mixed, else validate
            if isinstance(entry, dict) and entry.get("type") and entry.get("type") != "csp-violation":
                continue
            results.append(_extract_single_violation(entry))
        if not results:
            raise CSPReportValidationError("No valid 'csp-violation' entries found in report batch.")
        return results

    raise CSPReportValidationError("Malformed CSP report: expected JSON object or array.")


def _ensure_csp_table(cursor: Any) -> None:
    """Ensures csp_violation_summaries table exists when called before full migration."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS csp_violation_summaries (
            id TEXT PRIMARY KEY,
            directive TEXT NOT NULL,
            blocked_host TEXT NOT NULL,
            hit_count INTEGER NOT NULL DEFAULT 1,
            first_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(directive, blocked_host)
        )
    """)


def record_csp_violations(items: List[Tuple[str, str]]) -> List[Dict[str, Any]]:
    """
    Atomically upserts compact `(directive, blocked_host)` violation counters.
    De-duplicates repeated violations by incrementing `hit_count`.
    """
    if not items:
        return []

    recorded: List[Dict[str, Any]] = []
    with _transaction() as cursor:
        _ensure_csp_table(cursor)
        for directive, blocked_host in items:
            safe_dir = normalize_directive(directive)
            safe_host = extract_blocked_host(blocked_host)
            if not safe_dir:
                continue
            row_id = f"csp-{uuid.uuid4().hex[:12]}"
            cursor.execute(
                """
                INSERT INTO csp_violation_summaries (
                    id, directive, blocked_host, hit_count, first_seen_at, last_seen_at
                ) VALUES (?, ?, ?, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                ON CONFLICT(directive, blocked_host) DO UPDATE SET
                    hit_count = csp_violation_summaries.hit_count + 1,
                    last_seen_at = CURRENT_TIMESTAMP
                """,
                (row_id, safe_dir, safe_host),
            )
            recorded.append({"directive": safe_dir, "blocked_host": safe_host})
    return recorded


def get_csp_violation_summaries(
    directive_filter: Optional[str] = None,
    limit: int = 200,
) -> Dict[str, Any]:
    """
    Retrieves grouped, de-duplicated CSP violation summaries ordered by hit count.
    """
    safe_limit = max(1, min(1000, int(limit or 200)))
    norm_filter = normalize_directive(directive_filter) if directive_filter else None

    with _get_connection() as conn:
        cursor = conn.cursor()
        _ensure_csp_table(cursor)

        if norm_filter:
            cursor.execute(
                """
                SELECT directive, blocked_host, hit_count, first_seen_at, last_seen_at
                FROM csp_violation_summaries
                WHERE directive = ?
                ORDER BY hit_count DESC, last_seen_at DESC
                LIMIT ?
                """,
                (norm_filter, safe_limit),
            )
        else:
            cursor.execute(
                """
                SELECT directive, blocked_host, hit_count, first_seen_at, last_seen_at
                FROM csp_violation_summaries
                ORDER BY hit_count DESC, last_seen_at DESC
                LIMIT ?
                """,
                (safe_limit,),
            )
        rows = [dict(r) for r in cursor.fetchall()]

        cursor.execute(
            """
            SELECT directive,
                   COUNT(*) AS unique_hosts,
                   COALESCE(SUM(hit_count), 0) AS total_hits
            FROM csp_violation_summaries
            GROUP BY directive
            ORDER BY total_hits DESC
            """
        )
        directive_breakdown = [dict(r) for r in cursor.fetchall()]

    total_hits = sum(int(d.get("total_hits", 0) or 0) for d in directive_breakdown)
    unique_rules = sum(int(d.get("unique_hosts", 0) or 0) for d in directive_breakdown)

    return {
        "total_hits": total_hits,
        "unique_rules": unique_rules,
        "directives_affected": len(directive_breakdown),
        "directive_breakdown": directive_breakdown,
        "summaries": rows,
        "candidate_policy": build_csp_report_only_header(),
        "report_only_enabled": bool(getattr(config, "CSP_REPORT_ONLY_ENABLED", True)),
        "active_filter": norm_filter or "",
    }


def get_top_csp_violations(limit: int = 10) -> List[Dict[str, Any]]:
    """Return top recorded CSP violations ordered by descending hit count."""
    summary = get_csp_violation_summaries(limit=limit)
    return list(summary.get("summaries") or [])


def clear_csp_violation_summaries() -> int:
    """Clears all stored CSP violation summary rows and returns removed row count."""
    with _transaction() as cursor:
        _ensure_csp_table(cursor)
        cursor.execute("DELETE FROM csp_violation_summaries")
        return cursor.rowcount
