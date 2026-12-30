"""Static HTML template audit verifying strict CSP readiness (#3409).

Checks that every template under ``templates/`` contains:
- zero inline DOM event handler attributes (``onclick=``, ``onchange=``, ``onsubmit=``, etc.)
- zero ``javascript:`` URIs in links/actions/sources
- zero unauthorized inline ``<script>`` tags (every executable inline script must carry
  a per-request ``nonce="{{ csp_nonce() ... }}"`` attribute).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser
import pathlib
from typing import List

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_TEMPLATES_DIR = REPO_ROOT / "templates"


@dataclass(frozen=True)
class CSPViolationFinding:
    """Single unauthorized inline script, handler, or javascript URI finding."""

    template: str
    line: int
    kind: str
    detail: str

    def format(self) -> str:
        return f"{self.template}:{self.line} [{self.kind}] {self.detail}"


@dataclass
class CSPTemplateAuditReport:
    """Aggregated result of scanning all templates for inline CSP blockers."""

    templates_checked: int
    inline_handlers: List[CSPViolationFinding] = field(default_factory=list)
    unauthorized_inline_scripts: List[CSPViolationFinding] = field(default_factory=list)
    javascript_uris: List[CSPViolationFinding] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (
            self.inline_handlers
            or self.unauthorized_inline_scripts
            or self.javascript_uris
        )

    def format_failures(self) -> str:
        findings = self.inline_handlers + self.unauthorized_inline_scripts + self.javascript_uris
        if not findings:
            return "All templates satisfy strict nonce/static CSP requirements."
        return "\n".join(f.format() for f in findings)


class _TemplateCSPHtmlParser(HTMLParser):
    def __init__(self, rel_path: str):
        super().__init__(convert_charrefs=False)
        self.rel_path = rel_path
        self.handlers: List[CSPViolationFinding] = []
        self.scripts: List[CSPViolationFinding] = []
        self.js_uris: List[CSPViolationFinding] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        line = self.getpos()[0]
        attr_map = {}
        for k, v in attrs:
            if not k:
                continue
            kl = k.lower()
            attr_map[kl] = v or ""
            if kl.startswith("on") and kl != "one":
                self.handlers.append(
                    CSPViolationFinding(
                        template=self.rel_path,
                        line=line,
                        kind="inline-event-handler",
                        detail=f"<{tag} {k}=...> must use static event listeners instead of inline handlers",
                    )
                )
            if kl in ("href", "src", "action", "formaction") and v and v.strip().lower().startswith("javascript:"):
                self.js_uris.append(
                    CSPViolationFinding(
                        template=self.rel_path,
                        line=line,
                        kind="javascript-uri",
                        detail=f"<{tag} {k}=\"javascript:...\"> is blocked under strict CSP",
                    )
                )

        if tag.lower() == "script" and "src" not in attr_map:
            script_type = attr_map.get("type", "").strip().lower()
            if script_type in ("application/json", "application/ld+json"):
                return
            nonce_attr = attr_map.get("nonce", "")
            if "csp_nonce" not in nonce_attr:
                self.scripts.append(
                    CSPViolationFinding(
                        template=self.rel_path,
                        line=line,
                        kind="unnonced-inline-script",
                        detail=f"{self.get_starttag_text()} lacks a static src or per-request csp_nonce",
                    )
                )


def audit_templates_for_csp(
    templates_dir: pathlib.Path = DEFAULT_TEMPLATES_DIR,
) -> CSPTemplateAuditReport:
    """Scan all HTML templates under ``templates_dir`` for strict CSP violations."""
    html_files = sorted(templates_dir.rglob("*.html"))
    report = CSPTemplateAuditReport(templates_checked=len(html_files))

    for html_path in html_files:
        rel_path = html_path.relative_to(templates_dir).as_posix()
        source = html_path.read_text(encoding="utf-8", errors="replace")
        parser = _TemplateCSPHtmlParser(rel_path)
        parser.feed(source)
        report.inline_handlers.extend(parser.handlers)
        report.unauthorized_inline_scripts.extend(parser.scripts)
        report.javascript_uris.extend(parser.js_uris)

    return report
