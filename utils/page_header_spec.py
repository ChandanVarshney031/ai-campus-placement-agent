"""Standardized page-header specification builder for tool pages.

Provides a unified dataclass contract (title, subtitle, badges, primary CTA,
secondary actions) so templates render consistent page headers.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class HeaderAction:
    """Single primary or secondary button displayed inside a page header."""

    label: str
    url: str
    variant: str = "primary"
    icon: str = ""

    def to_dict(self) -> Dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class PageHeaderSpec:
    """Canonical page-header structure shared across tool templates."""

    title: str
    subtitle: str = ""
    badges: List[str] = field(default_factory=list)
    primary_action: Optional[HeaderAction] = None
    secondary_actions: List[HeaderAction] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title.strip(),
            "subtitle": self.subtitle.strip(),
            "badges": [b.strip() for b in self.badges if b.strip()],
            "primary_action": self.primary_action.to_dict() if self.primary_action else None,
            "secondary_actions": [a.to_dict() for a in self.secondary_actions],
        }


def build_page_header(
    title: str,
    subtitle: str = "",
    badges: Optional[List[str]] = None,
    primary_label: str = "",
    primary_url: str = "",
) -> Dict[str, Any]:
    """Convenience helper producing a template-ready page header dictionary."""
    primary = (
        HeaderAction(label=primary_label, url=primary_url, variant="primary")
        if primary_label.strip() and primary_url.strip()
        else None
    )
    return PageHeaderSpec(
        title=title,
        subtitle=subtitle,
        badges=list(badges or []),
        primary_action=primary,
    ).to_dict()
