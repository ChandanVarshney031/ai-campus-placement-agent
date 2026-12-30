"""
Centralized HTTP Security Headers & Content-Security-Policy Builder (#1502, #3409).

Applies defense-in-depth headers to all HTTP responses with staged strict CSP
enforcement:
- Enforced strict script policy uses per-request nonces (``'nonce-<value>'``) and
  disallows ``'unsafe-inline'`` and ``'unsafe-eval'`` in ``script-src``.
- Supports ``report_only`` observation stage before switching ``CSP_ENFORCEMENT_STAGE``
  to ``enforce``.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import config
from utils.csp_nonce import get_csp_nonce

BOOTSTRAP_CDN_ORIGIN = "https://cdn.jsdelivr.net"
FONTAWESOME_CDN_ORIGIN = "https://cdnjs.cloudflare.com"


def build_csp_directives(
    *,
    captcha_enabled: bool = False,
    captcha_provider: str = "",
    nonce: Optional[str] = None,
    strict_scripts: bool = True,
    report_uri: Optional[str] = None,
) -> List[str]:
    """Build Content-Security-Policy directives supporting local scripts, nonces, and CDN assets."""
    script_sources: List[str] = ["'self'"]
    if strict_scripts:
        if nonce:
            script_sources.append(f"'nonce-{nonce}'")
    else:
        script_sources.extend(["'unsafe-inline'", "'unsafe-eval'"])

    script_sources.extend([
        BOOTSTRAP_CDN_ORIGIN,
        FONTAWESOME_CDN_ORIGIN,
        "https://va.vercel-scripts.com",
    ])
    style_sources = [
        "'self'",
        "'unsafe-inline'",
        BOOTSTRAP_CDN_ORIGIN,
        FONTAWESOME_CDN_ORIGIN,
        "https://fonts.googleapis.com",
    ]
    font_sources = [
        "'self'",
        BOOTSTRAP_CDN_ORIGIN,
        FONTAWESOME_CDN_ORIGIN,
        "https://fonts.gstatic.com",
        "data:",
    ]
    connect_sources = [
        "'self'",
        BOOTSTRAP_CDN_ORIGIN,
        "https://va.vercel-scripts.com",
        "https://vitals.vercel-insights.com",
    ]
    frame_sources = ["'self'"]

    if captcha_enabled:
        provider = (captcha_provider or "").strip().lower()
        if provider == "turnstile":
            script_sources.append("https://challenges.cloudflare.com")
            frame_sources.append("https://challenges.cloudflare.com")
            connect_sources.append("https://challenges.cloudflare.com")
        elif provider == "hcaptcha":
            script_sources.extend(["https://js.hcaptcha.com", "https://newassets.hcaptcha.com"])
            frame_sources.extend(["https://newassets.hcaptcha.com", "https://*.hcaptcha.com"])
            connect_sources.extend(["https://api.hcaptcha.com", "https://newassets.hcaptcha.com"])
            style_sources.append("https://newassets.hcaptcha.com")

    directives = [
        "default-src 'self'",
        f"script-src {' '.join(script_sources)}",
        f"style-src {' '.join(style_sources)}",
        f"font-src {' '.join(font_sources)}",
        "img-src 'self' data: https:",
        f"connect-src {' '.join(connect_sources)}",
        f"frame-src {' '.join(frame_sources)}",
        "frame-ancestors 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
    ]
    if report_uri:
        directives.append(f"report-uri {report_uri}")
    return directives


def build_security_headers(
    *,
    captcha_enabled: Optional[bool] = None,
    captcha_provider: Optional[str] = None,
    report_only_enabled: Optional[bool] = None,
    nonce: Optional[str] = None,
    strict_scripts: Optional[bool] = None,
    enforcement_stage: Optional[str] = None,
) -> Dict[str, str]:
    """Return standard HTTP security headers for Flask responses."""
    if captcha_enabled is None or captcha_provider is None:
        try:
            from utils.captcha import get_captcha_provider, is_captcha_enabled

            captcha_enabled = is_captcha_enabled()
            captcha_provider = get_captcha_provider() if captcha_enabled else ""
        except Exception:
            captcha_enabled = False
            captcha_provider = ""

    resolved_nonce = nonce if nonce is not None else get_csp_nonce()
    stage = (
        enforcement_stage
        if enforcement_stage is not None
        else str(getattr(config, "CSP_ENFORCEMENT_STAGE", "enforce") or "enforce")
    ).strip().lower()
    if strict_scripts is None:
        strict_scripts = stage != "report_only"

    csp_value = "; ".join(
        build_csp_directives(
            captcha_enabled=bool(captcha_enabled),
            captcha_provider=str(captcha_provider or ""),
            nonce=resolved_nonce or None,
            strict_scripts=bool(strict_scripts),
            report_uri="/api/csp-report",
        )
    )

    headers: Dict[str, str] = {
        "Content-Security-Policy": csp_value,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "SAMEORIGIN",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(self), microphone=(self), geolocation=()",
    }

    if report_only_enabled is None:
        report_only_enabled = bool(getattr(config, "CSP_REPORT_ONLY_ENABLED", True))

    if report_only_enabled:
        try:
            from utils.csp_report_service import build_csp_report_only_header

            headers["Content-Security-Policy-Report-Only"] = build_csp_report_only_header(
                report_uri="/api/csp-report",
                captcha_provider=str(captcha_provider or ""),
                captcha_enabled=bool(captcha_enabled),
                nonce=resolved_nonce or None,
            )
        except Exception:
            pass

    return headers


def apply_security_headers(
    response: Any,
    *,
    report_only_enabled: Optional[bool] = None,
    nonce: Optional[str] = None,
    strict_scripts: Optional[bool] = None,
    enforcement_stage: Optional[str] = None,
) -> Any:
    """Attach standard security headers onto a Flask/Werkzeug Response object."""
    headers = build_security_headers(
        report_only_enabled=report_only_enabled,
        nonce=nonce,
        strict_scripts=strict_scripts,
        enforcement_stage=enforcement_stage,
    )
    for header_name, header_val in headers.items():
        response.headers[header_name] = header_val
    return response
