"""Audit helper tracking templates that do not extend ``templates/base.html`` (#3410).

Prevents new page templates from silently duplicating ``<head>`` sections or bypassing
shared theme initialization, CSRF meta tags, skip links, and navigation without an
explicit documented exception in ``data/base_template_allowlist.json``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import pathlib
import re
from typing import Any, Dict, List, Mapping, Optional

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_TEMPLATES_DIR = REPO_ROOT / "templates"
DEFAULT_BASE_TEMPLATE_ALLOWLIST_PATH = REPO_ROOT / "data" / "base_template_allowlist.json"

_EXTENDS_PATTERN = re.compile(r"\{%-?\s*extends\s+[\"']([^\"']+)[\"']\s*-?%\}")

VALID_EXCEPTION_CATEGORIES = frozenset(
    {
        "base_template",
        "partial_or_component",
        "email_template",
        "minimal_error_or_offline",
        "standalone_embed_or_print",
        "legacy_standalone_exception",
    }
)


@dataclass
class BaseTemplateAuditReport:
    """Result of auditing ``templates/`` against ``base.html`` inheritance."""

    total_templates: int
    extending_templates: List[str] = field(default_factory=list)
    non_extending_templates: List[str] = field(default_factory=list)
    unallowlisted_templates: List[str] = field(default_factory=list)
    stale_allowlist_entries: List[str] = field(default_factory=list)
    invalid_allowlist_entries: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (
            self.unallowlisted_templates
            or self.stale_allowlist_entries
            or self.invalid_allowlist_entries
        )

    def format_failures(self) -> str:
        lines: List[str] = []
        if self.unallowlisted_templates:
            lines.append(
                f"Templates missing 'extends \"base.html\"' without an allowlist entry "
                f"({len(self.unallowlisted_templates)}):"
            )
            lines.extend(f"  - {item}" for item in self.unallowlisted_templates)
        if self.stale_allowlist_entries:
            lines.append(
                f"Stale allowlist entries (missing file or already extends base.html) "
                f"({len(self.stale_allowlist_entries)}):"
            )
            lines.extend(f"  - {item}" for item in self.stale_allowlist_entries)
        if self.invalid_allowlist_entries:
            lines.append(
                f"Invalid allowlist metadata entries ({len(self.invalid_allowlist_entries)}):"
            )
            lines.extend(f"  - {item}" for item in self.invalid_allowlist_entries)
        return "\n".join(lines) if lines else "All templates accounted for cleanly."


def _extract_extends_target(source: str) -> Optional[str]:
    match = _EXTENDS_PATTERN.search(source)
    return match.group(1) if match else None


def load_base_template_allowlist(
    allowlist_path: pathlib.Path = DEFAULT_BASE_TEMPLATE_ALLOWLIST_PATH,
) -> Dict[str, Dict[str, Any]]:
    """Load the tracked mapping of allowed non-extending templates and their reasons."""
    raw = json.loads(allowlist_path.read_text(encoding="utf-8"))
    exceptions = raw.get("exceptions") if isinstance(raw, dict) else None
    if not isinstance(exceptions, dict):
        raise ValueError(
            f"Allowlist file '{allowlist_path}' must contain a top-level 'exceptions' object."
        )
    return exceptions


def _resolves_to_base(
    template_rel: str,
    extends_map: Mapping[str, Optional[str]],
    base_template: str = "base.html",
) -> bool:
    visited = set()
    current: Optional[str] = template_rel
    while current is not None:
        if current in visited:
            return False
        visited.add(current)
        parent = extends_map.get(current)
        if parent == base_template:
            return True
        current = parent
    return False


def audit_base_template_inheritance(
    templates_dir: pathlib.Path = DEFAULT_TEMPLATES_DIR,
    allowlist_path: pathlib.Path = DEFAULT_BASE_TEMPLATE_ALLOWLIST_PATH,
    base_template: str = "base.html",
) -> BaseTemplateAuditReport:
    """Verify every template either extends ``base.html`` or has a valid allowlist entry."""
    html_files = sorted(templates_dir.rglob("*.html"))
    rel_paths = [p.relative_to(templates_dir).as_posix() for p in html_files]

    extends_map: Dict[str, Optional[str]] = {}
    for p, rel in zip(html_files, rel_paths):
        src = p.read_text(encoding="utf-8", errors="replace")
        extends_map[rel] = _extract_extends_target(src)

    extending: List[str] = []
    non_extending: List[str] = []
    for rel in rel_paths:
        if _resolves_to_base(rel, extends_map, base_template=base_template):
            extending.append(rel)
        else:
            non_extending.append(rel)

    exceptions = load_base_template_allowlist(allowlist_path)
    non_extending_set = set(non_extending)

    unallowlisted = sorted(rel for rel in non_extending if rel not in exceptions)
    stale = sorted(rel for rel in exceptions if rel not in non_extending_set)
    invalid: List[str] = []

    for rel, meta in sorted(exceptions.items()):
        if not isinstance(meta, dict):
            invalid.append(f"{rel}: metadata must be an object with category and reason")
            continue
        category = str(meta.get("category") or "").strip()
        reason = str(meta.get("reason") or "").strip()
        if category not in VALID_EXCEPTION_CATEGORIES:
            invalid.append(f"{rel}: invalid category '{category}'")
        if len(reason) < 12:
            invalid.append(f"{rel}: reason must clearly explain why it does not extend base.html")

    return BaseTemplateAuditReport(
        total_templates=len(rel_paths),
        extending_templates=extending,
        non_extending_templates=non_extending,
        unallowlisted_templates=unallowlisted,
        stale_allowlist_entries=stale,
        invalid_allowlist_entries=invalid,
    )
