"""Dark-mode print stylesheet generator ensuring high-contrast printed output."""
from __future__ import annotations


PRINT_OVERRIDE_CSS = """@media print {
  :root, body, [data-theme="dark"] {
    background: #ffffff !important;
    color: #111111 !important;
    box-shadow: none !important;
  }
  .no-print, nav, .sidebar {
    display: none !important;
  }
}
"""


def get_print_override_css() -> str:
    return PRINT_OVERRIDE_CSS
