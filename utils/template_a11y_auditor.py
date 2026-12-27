from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple


class TemplateA11yAuditorError(Exception):
    """Raised when template accessibility auditor inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class _TemplateA11yParser(HTMLParser):
    """
    Lightweight stdlib HTML parser that inspects accessibility landmarks,
    document language/title metadata, `aria-live` regions, and `<label for="...">`
    to form-control `id` associations without external dependencies.
    """

    LABELABLE_TAGS: Set[str] = {"input", "select", "textarea"}
    NON_LABELED_INPUT_TYPES: Set[str] = {
        "hidden",
        "submit",
        "reset",
        "button",
        "image",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.has_html_tag = False
        self.html_lang: Optional[str] = None
        self.has_main_landmark = False
        self.has_title_tag = False
        self._inside_title = False
        self.title_chunks: List[str] = []

        self.aria_live_regions: List[str] = []
        self.label_for_targets: List[Tuple[str, int]] = []
        self.control_ids: Set[str] = set()
        self.form_controls: List[Dict[str, Any]] = []
        self.all_ids: Set[str] = set()

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v if v is not None else "") for k, v in attrs}
        line_no, _ = self.getpos()

        elem_id = attr_map.get("id", "").strip()
        if elem_id:
            self.all_ids.add(elem_id)

        if t == "html":
            self.has_html_tag = True
            lang_val = attr_map.get("lang", "").strip()
            if lang_val:
                self.html_lang = lang_val

        elif t == "main" or attr_map.get("role", "").strip().lower() == "main":
            self.has_main_landmark = True

        elif t == "title":
            self.has_title_tag = True
            self._inside_title = True

        if "aria-live" in attr_map:
            live_val = attr_map.get("aria-live", "").strip().lower() or "polite"
            self.aria_live_regions.append(live_val)

        if t == "label":
            for_val = attr_map.get("for", "").strip()
            if for_val:
                self.label_for_targets.append((for_val, line_no))

        if t in self.LABELABLE_TAGS:
            input_type = attr_map.get("type", "").strip().lower()
            if t == "input" and input_type in self.NON_LABELED_INPUT_TYPES:
                return
            if elem_id:
                self.control_ids.add(elem_id)
            self.form_controls.append(
                {
                    "tag": t,
                    "type": input_type or t,
                    "id": elem_id,
                    "line": line_no,
                    "has_aria_label": bool(attr_map.get("aria-label", "").strip()),
                    "has_aria_labelledby": bool(attr_map.get("aria-labelledby", "").strip()),
                }
            )

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._inside_title = False

    def handle_data(self, data: str) -> None:
        if self._inside_title:
            self.title_chunks.append(data)

    @property
    def title_text(self) -> str:
        return " ".join("".join(self.title_chunks).split()).strip()


def discover_html_templates(templates_dir: str | Path = Path("templates")) -> List[Path]:
    root = Path(templates_dir).resolve()
    if not root.exists() or not root.is_dir():
        raise TemplateA11yAuditorError(
            f"Templates directory does not exist: '{root}'.",
            status_code=404,
        )
    return sorted(fp for fp in root.glob("*.html") if fp.is_file())


def audit_single_template(
    template_path: Path,
    require_aria_live: bool = False,
) -> Dict[str, Any]:
    """
    Audits one HTML template for:
      - `<html lang="...">`
      - `<main>` (or `role="main"`) landmark
      - Non-empty `<title>`
      - `aria-live` status region presence (warning or error in strict mode)
      - Explicit `<label for="...">` associations with matching form control IDs
    """
    resolved = template_path.resolve()
    raw_html = resolved.read_text(encoding="utf-8", errors="replace")

    parser = _TemplateA11yParser()
    parser.feed(raw_html)
    parser.close()

    errors: List[str] = []
    warnings: List[str] = []

    # 1. <html lang="...">
    if not parser.has_html_tag:
        warnings.append("No root <html> element found (partial/fragment template).")
    elif not parser.html_lang:
        errors.append("Missing non-empty lang attribute on <html> (WCAG 3.1.1).")

    # 2. <title>
    if parser.has_html_tag:
        if not parser.has_title_tag:
            errors.append("Missing <title> element in document <head> (WCAG 2.4.2).")
        elif not parser.title_text:
            errors.append("Empty <title> element; provide a descriptive page title (WCAG 2.4.2).")

    # 3. <main> landmark
    if parser.has_html_tag and not parser.has_main_landmark:
        errors.append("Missing <main> landmark (or role=\"main\") element (WCAG 1.3.1).")

    # 4. aria-live status regions
    has_aria_live = len(parser.aria_live_regions) > 0
    if parser.has_html_tag and not has_aria_live:
        msg = "No aria-live status region found for dynamic feedback announcements."
        if require_aria_live:
            errors.append(msg)
        else:
            warnings.append(msg)

    # 5. <label for="..."> associations & unlabeled controls
    bound_for_ids: Set[str] = set()
    orphan_labels: List[str] = []
    for target_id, line_no in parser.label_for_targets:
        if "{{" in target_id or "}}" in target_id:
            # Skip Jinja-interpolated dynamic IDs
            continue
        bound_for_ids.add(target_id)
        if target_id not in parser.all_ids:
            orphan_labels.append(f"{target_id} (line {line_no})")
            errors.append(
                f"Orphan <label for=\"{target_id}\"> at line {line_no} has no matching id."
            )

    unlabeled_controls: List[str] = []
    for ctrl in parser.form_controls:
        ctrl_id = ctrl["id"]
        if "{{" in ctrl_id or "}}" in ctrl_id:
            continue
        has_explicit_label = bool(ctrl_id and ctrl_id in bound_for_ids)
        has_aria = ctrl["has_aria_label"] or ctrl["has_aria_labelledby"]
        if not has_explicit_label and not has_aria:
            descriptor = f"<{ctrl['tag']} type=\"{ctrl['type']}\"> (line {ctrl['line']})"
            unlabeled_controls.append(descriptor)
            errors.append(
                f"Unlabeled form control {descriptor} lacks matching <label for=\"...\"> or aria-label (WCAG 1.3.1 / 4.1.2)."
            )

    return {
        "file_name": resolved.name,
        "file_path": str(resolved),
        "html_lang": parser.html_lang,
        "has_title": bool(parser.title_text),
        "has_main_landmark": parser.has_main_landmark,
        "aria_live_count": len(parser.aria_live_regions),
        "label_for_count": len(parser.label_for_targets),
        "controls_checked": len(parser.form_controls),
        "orphan_labels": orphan_labels,
        "unlabeled_controls": unlabeled_controls,
        "errors": errors,
        "warnings": warnings,
        "passed": len(errors) == 0,
    }


def audit_templates_directory(
    templates_dir: str | Path = Path("templates"),
    require_aria_live: bool = False,
) -> Dict[str, Any]:
    """
    Scans all `templates/*.html` files and returns a structured accessibility
    audit summary with per-file error and warning details.
    """
    files = discover_html_templates(templates_dir)
    if not files:
        raise TemplateA11yAuditorError(
            f"No *.html templates found in '{Path(templates_dir).resolve()}'.",
            status_code=404,
        )

    results = [audit_single_template(fp, require_aria_live=require_aria_live) for fp in files]
    total_errors = sum(len(r["errors"]) for r in results)
    total_warnings = sum(len(r["warnings"]) for r in results)
    passed_count = sum(1 for r in results if r["passed"])

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "templates_dir": str(Path(templates_dir).resolve()),
        "require_aria_live": bool(require_aria_live),
        "passed": total_errors == 0,
        "summary": {
            "templates_scanned": len(results),
            "templates_passed": passed_count,
            "templates_failed": len(results) - passed_count,
            "total_errors": total_errors,
            "total_warnings": total_warnings,
        },
        "templates": results,
    }


def render_a11y_audit_markdown(report: Dict[str, Any]) -> str:
    s = report["summary"]
    badge = "PASS" if report["passed"] else "FAIL"

    lines: List[str] = [
        f"# Template Accessibility (WCAG) Static Audit Report [{badge}]",
        "",
        f"- **Generated At:** `{report['generated_at_utc']}`",
        f"- **Templates Scanned:** `{s['templates_scanned']}` (`{s['templates_passed']}` passed, `{s['templates_failed']}` failed)",
        f"- **Total Errors / Warnings:** `{s['total_errors']}` errors | `{s['total_warnings']}` warnings",
        "",
        "| Template | `lang` | `<title>` | `<main>` | `aria-live` | Labels | Errors | Result |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for t in report["templates"]:
        res = "PASS" if t["passed"] else "**FAIL**"
        lines.append(
            f"| `{t['file_name']}` | `{t['html_lang'] or '-'}` | "
            f"{'Yes' if t['has_title'] else 'No'} | "
            f"{'Yes' if t['has_main_landmark'] else 'No'} | "
            f"{t['aria_live_count']} | {t['label_for_count']}/{t['controls_checked']} | "
            f"{len(t['errors'])} | {res} |"
        )

    findings = [t for t in report["templates"] if t["errors"] or t["warnings"]]
    if findings:
        lines.extend(["", "## Detailed Findings", ""])
        for t in findings:
            lines.append(f"### `{t['file_name']}`")
            for err in t["errors"]:
                lines.append(f"- **[ERROR]** {err}")
            for warn in t["warnings"]:
                lines.append(f"- **[WARN]** {warn}")
            lines.append("")

    return "\n".join(lines)