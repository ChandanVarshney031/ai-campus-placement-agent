"""Print stylesheet rules generator for reports, checklists, and certificates.

Produces lightweight @media print CSS hiding navigation chrome, preserving
black-and-white readability, and preventing awkward page splits.
"""

from __future__ import annotations


def get_print_stylesheet_css() -> str:
    """Return standardized @media print CSS for printable placement artifacts."""
    return (
        "@media print {"
        "  nav, header .navbar, footer, .no-print, .btn-print { display: none !important; }"
        "  body { background: #ffffff !important; color: #000000 !important; font-size: 11pt; }"
        "  .card, .printable-section { break-inside: avoid; page-break-inside: avoid; border: 1px solid #ccc; }"
        "  a[href]::after { content: ''; }"
        "}"
    )
