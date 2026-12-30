"""Branded PWA offline fallback HTML builder with queued-actions summary.

Generates a self-contained, zero-dependency offline fallback page displayed
by the service worker when navigations fail without connectivity.
"""

from __future__ import annotations

import html


def render_offline_fallback_html(queued_actions: int = 0) -> str:
    """Return a self-contained HTML offline fallback document."""
    count = max(0, int(queued_actions))
    queue_note = (
        f"<p>You have <strong>{count}</strong> queued action(s) ready to sync when you reconnect.</p>"
        if count > 0
        else "<p>We will automatically retry once your connection is back.</p>"
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Offline — AI Campus Placement Agent</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:520px;margin:4rem auto;padding:0 1rem;text-align:center;color:#1f2937}"
        "button{margin-top:1rem;padding:.6rem 1.2rem;border-radius:6px;border:none;background:#2563eb;color:#fff;cursor:pointer}</style>"
        "</head><body>"
        "<h1>You're currently offline</h1>"
        "<p>This page isn't cached yet, so it needs an internet connection.</p>"
        f"{queue_note}"
        '<button onclick="location.reload()">Try Again</button>'
        "</body></html>"
    )
