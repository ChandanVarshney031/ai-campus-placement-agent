"""Transactional email HTML template renderer with dark-mode-safe layout.

Wraps email body content in a responsive, escaped layout containing preheader
text, brand header, and unsubscribe footer.
"""

from __future__ import annotations

import html
from typing import Dict


def render_transactional_email(
    subject: str,
    body_html: str,
    preheader: str = "",
    unsubscribe_url: str = "",
) -> Dict[str, str]:
    """Render a dark-mode-aware transactional email HTML and subject payload."""
    safe_subject = html.escape(subject.strip())
    safe_preheader = html.escape(preheader.strip())
    footer_link = (
        f'<p style="font-size:12px;color:#6b7280"><a href="{html.escape(unsubscribe_url)}">Unsubscribe</a></p>'
        if unsubscribe_url.strip()
        else ""
    )
    rendered = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="color-scheme" content="light dark">'
        f"<title>{safe_subject}</title></head>"
        '<body style="font-family:system-ui,sans-serif;max-width:600px;margin:0 auto;padding:16px">'
        f'<div style="display:none;max-height:0;overflow:hidden">{safe_preheader}</div>'
        '<header style="border-bottom:1px solid #e5e7eb;padding-bottom:8px;margin-bottom:16px">'
        "<strong>AI Campus Placement Agent</strong></header>"
        f"<main>{body_html}</main>"
        f'<footer style="border-top:1px solid #e5e7eb;margin-top:24px;padding-top:12px">{footer_link}</footer>'
        "</body></html>"
    )
    return {"subject": subject.strip(), "html": rendered}
