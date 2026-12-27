"""Placement portfolio bundle manifest builder for PDF/print export.

Organizes selected portfolio sections (resume, scores, certificates, projects)
in the user's chosen order for campus-drive, off-campus, or higher-ed exports.
"""

from __future__ import annotations

from typing import Dict, List


DEFAULT_SECTION_ORDER = ("resume", "scores", "certificates", "projects")


def build_portfolio_manifest(
    student_name: str,
    audience: str = "campus_drive",
    selected_sections: List[str] | None = None,
    theme: str = "light",
) -> Dict[str, object]:
    """Build a normalized manifest for assembling a printable placement portfolio."""
    sections = [s.strip().lower() for s in (selected_sections or DEFAULT_SECTION_ORDER) if s.strip()]
    ordered = [s for s in sections if s in DEFAULT_SECTION_ORDER] or list(DEFAULT_SECTION_ORDER)
    return {
        "student_name": student_name.strip(),
        "audience": audience.strip().lower() or "campus_drive",
        "theme": theme.strip().lower() if theme.strip().lower() in ("light", "dark") else "light",
        "sections": ordered,
    }
