"""Server-side XSS sanitization and template |safe audit helpers for UGC paths.

Strips dangerous HTML tags, event-handler attributes, and javascript: URIs,
and scans Jinja templates for potentially unsafe `|safe` filter usages.
"""

from __future__ import annotations

import html
from pathlib import Path
import re
from typing import Dict, List


SCRIPT_TAG_RE = re.compile(r"<\s*(script|style|iframe|object|embed)[^>]*>.*?<\s*/\s*\1\s*>", re.IGNORECASE | re.DOTALL)
EVENT_ATTR_RE = re.compile(r"\s+on[a-z]+\s*=\s*(['\"]).*?\1", re.IGNORECASE | re.DOTALL)
JS_URI_RE = re.compile(r"(href|src)\s*=\s*(['\"])\s*javascript:[^'\"]*\2", re.IGNORECASE)
SAFE_FILTER_RE = re.compile(r"\{\{[^}]*\|\s*safe\b[^}]*\}\}")


def sanitize_ugc_html(raw_html: str) -> str:
    """Escape and strip common XSS vectors from user-generated content strings."""
    cleaned = SCRIPT_TAG_RE.sub("", raw_html or "")
    cleaned = EVENT_ATTR_RE.sub("", cleaned)
    cleaned = JS_URI_RE.sub(r'\1=\2#\2', cleaned)
    return html.escape(cleaned, quote=True)


def sanitize_plain_text(value: str, max_length: int = 5000) -> str:
    """Return HTML-escaped plain text trimmed to max_length."""
    trimmed = (value or "").strip()[: max(0, int(max_length))]
    return html.escape(trimmed, quote=True)


def audit_safe_filter_usage(templates_dir: str | Path) -> Dict[str, object]:
    """Scan HTML templates for `|safe` filter occurrences for manual XSS review."""
    root = Path(templates_dir)
    if not root.exists():
        return {"ok": False, "files_scanned": 0, "findings": []}

    findings: List[Dict[str, object]] = []
    scanned = 0
    for html_file in sorted(root.glob("*.html")):
        scanned += 1
        try:
            lines = html_file.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for lineno, line in enumerate(lines, start=1):
            if SAFE_FILTER_RE.search(line):
                findings.append(
                    {
                        "file": html_file.name,
                        "line": lineno,
                        "snippet": line.strip()[:140],
                    }
                )
    return {
        "ok": len(findings) == 0,
        "files_scanned": scanned,
        "finding_count": len(findings),
        "findings": findings,
    }
