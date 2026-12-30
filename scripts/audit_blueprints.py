#!/usr/bin/env python3
"""Audit Flask blueprints for completeness: tests, base template, nav/registry, and docs (#3402).

Inspects every Blueprint module under ``blueprints/`` and ``routes/`` and checks:
1. ``test_module``: a test module in ``tests/test_*.py`` covering the blueprint.
2. ``base_template``: at least one rendered HTML template extending ``base.html``.
3. ``nav_or_registry``: an entry in ``utils/tools_registry.py`` or ``templates/base.html`` navigation.
4. ``docs_entry``: documentation reference under ``docs/``, ``README.md``, or ``CONTRIBUTING.md``.

Known legacy or API-only exceptions are tracked in one file
(``data/blueprint_audit_exceptions.json``) with an explicit ``reason`` and exact
``allowed_missing`` list. Intended for PR CI checks when blueprints are added or modified.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Iterable, Sequence

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EXCEPTIONS_PATH = PROJECT_ROOT / "data" / "blueprint_audit_exceptions.json"
EXCLUDED_DOC_PATHS = {
    "docs/BLUEPRINT_COMPLETENESS_CHECK.md",
}

CHECK_NAMES = ("test_module", "base_template", "nav_or_registry", "docs_entry")

HOW_TO_FIX: dict[str, str] = {
    "test_module": "Add a unit/route test file in tests/test_<blueprint>.py importing and exercising the blueprint.",
    "base_template": (
        "Render a template in templates/ extending {% extends \"base.html\" %} (or document an "
        "API-only / legacy exception with a reason in data/blueprint_audit_exceptions.json)."
    ),
    "nav_or_registry": (
        "Register a ToolRegistryEntry in utils/tools_registry.py (TOOLS_REGISTRY) or add a nav link "
        "in templates/base.html."
    ),
    "docs_entry": (
        "Document the feature, blueprint routes, or module overview in docs/ (e.g. "
        "docs/API_ENDPOINTS_REFERENCE.md or docs/BLUEPRINT_INTEGRATION_GUIDE.md)."
    ),
}

_BP_DEF_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*Blueprint\(\s*[\"']([^\"']+)[\"']")
_RENDER_TPL_RE = re.compile(r"render_template\(\s*[\"']([^\"']+)[\"']")
_ROUTE_RE = re.compile(r"@\w+\.route\(\s*[\"']([^\"']+)[\"']")
_EXTENDS_BASE_RE = re.compile(r"\{%\s*extends\s+[\"']base\.html[\"']\s*%\}")


@dataclasses.dataclass(frozen=True)
class BlueprintInfo:
    """Discovered blueprint module metadata."""

    blueprint: str
    var_name: str
    module_path: str  # Repo-relative posix path, e.g. blueprints/career_goals.py
    stem: str
    routes: tuple[str, ...]
    templates: tuple[str, ...]


@dataclasses.dataclass(frozen=True)
class BlueprintAuditResult:
    """Completeness audit result for a single blueprint."""

    blueprint: str
    module_path: str
    raw_missing: tuple[str, ...]
    allowed_missing: tuple[str, ...]
    violations: tuple[str, ...]
    exception_reason: str | None = None

    @property
    def ok(self) -> bool:
        """Return True when zero un-exempted violations remain."""
        return not self.violations


@dataclasses.dataclass(frozen=True)
class BlueprintAuditReport:
    """Aggregate report across inspected blueprints."""

    total_blueprints: int
    passing_blueprints: int
    violating_blueprints: int
    exempted_blueprints: int
    stale_exceptions: tuple[str, ...]
    invalid_exceptions: tuple[str, ...]
    results: tuple[BlueprintAuditResult, ...]

    @property
    def exit_code(self) -> int:
        """Return 0 when zero violations and zero invalid/stale exception errors."""
        if self.violating_blueprints > 0 or self.invalid_exceptions or self.stale_exceptions:
            return 1
        return 0


def discover_blueprints(
    repo_root: Path = PROJECT_ROOT,
    *,
    files: Sequence[str] | None = None,
) -> list[BlueprintInfo]:
    """Discover Blueprint definitions under ``blueprints/`` and ``routes/``."""
    candidates: list[Path] = []
    if files is not None:
        for rel in files:
            candidate = Path(rel)
            if not candidate.is_absolute():
                candidate = repo_root / candidate
            if (
                candidate.is_file()
                and candidate.suffix == ".py"
                and candidate.name not in {"__init__.py", "common.py"}
            ):
                try:
                    rel_posix = candidate.relative_to(repo_root).as_posix()
                except ValueError:
                    continue
                if rel_posix.startswith(("blueprints/", "routes/")):
                    candidates.append(candidate)
    else:
        for folder in ("routes", "blueprints"):
            folder_path = repo_root / folder
            if not folder_path.is_dir():
                continue
            for py_file in sorted(folder_path.glob("*.py")):
                if py_file.name in {"__init__.py", "common.py"}:
                    continue
                candidates.append(py_file)

    discovered: list[BlueprintInfo] = []
    seen_paths: set[str] = set()
    for path in sorted(candidates):
        rel_path = path.relative_to(repo_root).as_posix()
        if rel_path in seen_paths:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        matches = _BP_DEF_RE.findall(text)
        if not matches:
            continue
        seen_paths.add(rel_path)
        routes = tuple(dict.fromkeys(r for r in _ROUTE_RE.findall(text) if len(r) > 1))
        templates = tuple(dict.fromkeys(_RENDER_TPL_RE.findall(text)))
        for var_name, bp_name in matches:
            discovered.append(
                BlueprintInfo(
                    blueprint=bp_name,
                    var_name=var_name,
                    module_path=rel_path,
                    stem=path.stem,
                    routes=routes,
                    templates=templates,
                )
            )
    return discovered


def _load_exceptions(
    exceptions_path: Path,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Load and validate exception entries from a single JSON allowlist file."""
    if not exceptions_path.is_file():
        return {}, [f"Exceptions file not found: {exceptions_path}"]
    try:
        payload = json.loads(exceptions_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {}, [f"Failed reading exceptions file {exceptions_path}: {exc}"]

    raw_map = payload.get("exceptions")
    if not isinstance(raw_map, dict):
        return {}, [f"{exceptions_path}: missing 'exceptions' object"]

    invalid: list[str] = []
    valid_map: dict[str, dict[str, Any]] = {}
    for mod_path, entry in raw_map.items():
        if not isinstance(entry, dict):
            invalid.append(f"{mod_path}: exception entry must be a JSON object")
            continue
        reason = entry.get("reason")
        allowed = entry.get("allowed_missing")
        if not isinstance(reason, str) or not reason.strip():
            invalid.append(f"{mod_path}: missing non-empty 'reason'")
            continue
        if not isinstance(allowed, list) or not allowed:
            invalid.append(f"{mod_path}: 'allowed_missing' must be a non-empty list")
            continue
        unknown = [c for c in allowed if c not in CHECK_NAMES]
        if unknown:
            invalid.append(f"{mod_path}: unknown check names in 'allowed_missing': {unknown}")
            continue
        valid_map[mod_path] = entry
    return valid_map, invalid


def _collect_search_corpora(repo_root: Path) -> dict[str, Any]:
    """Read tests, navigation/registry, docs, and base-template info once."""
    tests_dir = repo_root / "tests"
    test_files: list[tuple[str, str]] = []
    if tests_dir.is_dir():
        for p in sorted(tests_dir.glob("test_*.py")):
            test_files.append((p.name, p.read_text(encoding="utf-8", errors="ignore")))

    nav_chunks: list[str] = []
    for nav_rel in (
        Path("templates/base.html"),
        Path("utils/tools_registry.py"),
        Path("routes/common.py"),
    ):
        nav_p = repo_root / nav_rel
        if nav_p.is_file():
            nav_chunks.append(nav_p.read_text(encoding="utf-8", errors="ignore"))
    nav_corpus = "\n".join(nav_chunks)

    doc_chunks: list[str] = []
    docs_dir = repo_root / "docs"
    if docs_dir.is_dir():
        for doc_p in sorted(docs_dir.rglob("*.md")):
            rel_doc = doc_p.relative_to(repo_root).as_posix()
            if rel_doc in EXCLUDED_DOC_PATHS:
                continue
            doc_chunks.append(doc_p.read_text(encoding="utf-8", errors="ignore"))
    for top_doc in ("README.md", "CONTRIBUTING.md"):
        top_p = repo_root / top_doc
        if top_p.is_file():
            doc_chunks.append(top_p.read_text(encoding="utf-8", errors="ignore"))
    docs_corpus = "\n".join(doc_chunks)

    return {
        "test_files": test_files,
        "nav_corpus": nav_corpus,
        "docs_corpus": docs_corpus,
        "templates_dir": repo_root / "templates",
    }


def _corpus_mentions_any(corpus: str, tokens: Sequence[str]) -> bool:
    """Return True if any blueprint identifier or route token appears cleanly in ``corpus``."""
    for token in tokens:
        if not token:
            continue
        pattern = rf"(?<![A-Za-z0-9_]){re.escape(token)}(?![A-Za-z0-9_])"
        if re.search(pattern, corpus):
            return True
    return False


def _check_single_blueprint(
    bp: BlueprintInfo,
    corpora: dict[str, Any],
) -> list[str]:
    """Return list of missing check names for ``bp``."""
    missing: list[str] = []

    # 1. Test module check
    meaningful_routes = [r for r in bp.routes if len(r) > 3]
    has_test = False
    for tname, ttxt in corpora["test_files"]:
        if (
            bp.stem in tname
            or f"blueprints.{bp.stem}" in ttxt
            or f"routes.{bp.stem}" in ttxt
            or _corpus_mentions_any(ttxt, (bp.var_name, bp.stem, *meaningful_routes))
        ):
            has_test = True
            break
    if not has_test:
        missing.append("test_module")

    # 2. Template extending base.html check
    extends_base = False
    templates_dir: Path = corpora["templates_dir"]
    for tpl_name in bp.templates:
        tpl_path = templates_dir / tpl_name
        if tpl_path.is_file():
            tpl_txt = tpl_path.read_text(encoding="utf-8", errors="ignore")
            if _EXTENDS_BASE_RE.search(tpl_txt):
                extends_base = True
                break
    if not extends_base:
        missing.append("base_template")

    # 3. Navigation or feature registry entry check
    nav_corpus: str = corpora["nav_corpus"]
    has_nav = _corpus_mentions_any(nav_corpus, (bp.blueprint, bp.stem, *meaningful_routes))
    if not has_nav:
        missing.append("nav_or_registry")

    # 4. Documentation entry check
    docs_corpus: str = corpora["docs_corpus"]
    has_docs = _corpus_mentions_any(docs_corpus, (bp.blueprint, bp.stem, *meaningful_routes))
    if not has_docs:
        missing.append("docs_entry")

    return missing


def changed_blueprint_files_from_git(
    repo_root: Path,
    base_ref: str,
) -> list[str]:
    """Return changed or added blueprint paths relative to ``base_ref``."""
    proc = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=AMCR", f"{base_ref}...HEAD"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
    )
    paths: list[str] = []
    for line in proc.stdout.splitlines():
        clean = line.strip()
        if (
            clean.endswith(".py")
            and clean.startswith(("blueprints/", "routes/"))
            and not clean.endswith(("__init__.py", "common.py"))
        ):
            paths.append(clean)
    return paths


def audit_blueprints(
    repo_root: Path = PROJECT_ROOT,
    *,
    exceptions_path: Path | None = None,
    ignore_exceptions: bool = False,
    files: Sequence[str] | None = None,
    check_stale_exceptions: bool = True,
) -> BlueprintAuditReport:
    """Audit discovered blueprints against all completeness rules."""
    resolved_exceptions = exceptions_path or (repo_root / "data" / "blueprint_audit_exceptions.json")
    exc_map: dict[str, dict[str, Any]] = {}
    invalid_exceptions: list[str] = []
    if not ignore_exceptions:
        exc_map, invalid_exceptions = _load_exceptions(resolved_exceptions)

    blueprints = discover_blueprints(repo_root, files=files)
    corpora = _collect_search_corpora(repo_root)

    results: list[BlueprintAuditResult] = []
    stale_exceptions: list[str] = []

    for bp in blueprints:
        raw_missing = _check_single_blueprint(bp, corpora)
        entry = exc_map.get(bp.module_path, {})
        allowed = tuple(entry.get("allowed_missing", ()))
        reason = entry.get("reason")
        violations = tuple(m for m in raw_missing if m not in allowed)

        if check_stale_exceptions and entry:
            unneeded = [m for m in allowed if m not in raw_missing]
            if unneeded:
                stale_exceptions.append(
                    f"{bp.module_path}: allowed_missing entries already satisfied ({unneeded})"
                )

        results.append(
            BlueprintAuditResult(
                blueprint=bp.blueprint,
                module_path=bp.module_path,
                raw_missing=tuple(raw_missing),
                allowed_missing=allowed,
                violations=violations,
                exception_reason=reason,
            )
        )

    # When running full audit, flag exceptions referencing deleted/non-blueprint files.
    if check_stale_exceptions and files is None and not ignore_exceptions:
        discovered_paths = {bp.module_path for bp in blueprints}
        for mod_path in sorted(exc_map):
            if mod_path not in discovered_paths:
                stale_exceptions.append(
                    f"{mod_path}: listed in exceptions file but no Blueprint found"
                )

    violating_count = sum(1 for r in results if not r.ok)
    exempted_count = sum(1 for r in results if r.ok and r.raw_missing)
    passing_count = len(results) - violating_count

    return BlueprintAuditReport(
        total_blueprints=len(results),
        passing_blueprints=passing_count,
        violating_blueprints=violating_count,
        exempted_blueprints=exempted_count,
        stale_exceptions=tuple(stale_exceptions),
        invalid_exceptions=tuple(invalid_exceptions),
        results=tuple(results),
    )


def render_markdown_summary(report: BlueprintAuditReport) -> str:
    """Render concise Markdown summary table for GitHub Actions job summaries."""
    lines = [
        "## Blueprint Completeness Audit (#3402)",
        "",
        f"- **Blueprints inspected:** {report.total_blueprints}",
        f"- **Passing (or allowed exceptions):** {report.passing_blueprints}",
        f"- **Exempted legacy/API modules:** {report.exempted_blueprints}",
        f"- **Violations:** {report.violating_blueprints}",
        "",
    ]

    failing = [r for r in report.results if not r.ok]
    if failing:
        lines.append("### Blueprint Violations")
        lines.append("")
        lines.append("| Blueprint | Module | Missing Checks | How to Fix |")
        lines.append("| :--- | :--- | :--- | :--- |")
        for item in failing:
            fixes = " ".join(HOW_TO_FIX[m] for m in item.violations).replace("|", "\\|")
            lines.append(
                f"| `{item.blueprint}` | `{item.module_path}` | `{', '.join(item.violations)}` | {fixes} |"
            )
        lines.append("")

    if report.invalid_exceptions or report.stale_exceptions:
        lines.append("### Exceptions File Issues")
        lines.append("")
        for msg in (*report.invalid_exceptions, *report.stale_exceptions):
            lines.append(f"- {msg}")
        lines.append("")

    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check Flask blueprints for tests, base.html extension, nav/registry entry, and docs."
    )
    parser.add_argument(
        "--files",
        nargs="*",
        default=None,
        help="Optional repo-relative blueprint file paths to audit.",
    )
    parser.add_argument(
        "--changed-from",
        type=str,
        default=None,
        help="Git base ref (e.g. origin/main) to audit only added/changed blueprints.",
    )
    parser.add_argument(
        "--exceptions-file",
        type=Path,
        default=DEFAULT_EXCEPTIONS_PATH,
        help="Path to known exceptions JSON file (default: data/blueprint_audit_exceptions.json).",
    )
    parser.add_argument(
        "--ignore-exceptions",
        action="store_true",
        help="Ignore exceptions allowlist and report every missing check across all blueprints.",
    )
    parser.add_argument(
        "--no-stale-check",
        action="store_true",
        help="Do not fail if an exception entry is already satisfied.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit structured JSON report.",
    )
    parser.add_argument(
        "--summary-file",
        type=Path,
        default=None,
        help="Append Markdown summary to this file (defaults to $GITHUB_STEP_SUMMARY).",
    )
    parser.add_argument(
        "--github-annotations",
        action="store_true",
        default=os.environ.get("GITHUB_ACTIONS", "").lower() == "true",
        help="Emit ::error GitHub Actions annotations for violations.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for blueprint completeness auditing."""
    args = _parse_args(argv)

    target_files = args.files
    if args.changed_from:
        target_files = changed_blueprint_files_from_git(PROJECT_ROOT, args.changed_from)
        if not target_files:
            print(f"No blueprint files added or modified relative to {args.changed_from}.")
            return 0

    report = audit_blueprints(
        PROJECT_ROOT,
        exceptions_path=args.exceptions_file,
        ignore_exceptions=args.ignore_exceptions,
        files=target_files,
        check_stale_exceptions=not args.no_stale_check and target_files is None,
    )

    summary_target = args.summary_file
    if summary_target is None and os.environ.get("GITHUB_STEP_SUMMARY"):
        summary_target = Path(os.environ["GITHUB_STEP_SUMMARY"])
    if summary_target is not None:
        summary_target.parent.mkdir(parents=True, exist_ok=True)
        with summary_target.open("a", encoding="utf-8") as fh:
            fh.write(render_markdown_summary(report))
            fh.write("\n")

    if args.json_output:
        print(json.dumps(dataclasses.asdict(report), indent=2))
        return report.exit_code

    print(
        f"Blueprint completeness audit: {report.passing_blueprints}/{report.total_blueprints} compliant "
        f"(violations={report.violating_blueprints}, exempted={report.exempted_blueprints}, "
        f"stale_exceptions={len(report.stale_exceptions)}, invalid_exceptions={len(report.invalid_exceptions)})"
    )
    for item in report.results:
        if not item.ok:
            msg = (
                f"{item.module_path} ({item.blueprint}) missing: {', '.join(item.violations)}. "
                + " | ".join(HOW_TO_FIX[m] for m in item.violations)
            )
            if args.github_annotations:
                print(f"::error file={item.module_path}::{msg}")
            print(f"[FAIL] {msg}")
    for err in (*report.invalid_exceptions, *report.stale_exceptions):
        if args.github_annotations:
            print(f"::error file=data/blueprint_audit_exceptions.json::{err}")
        print(f"[FAIL] {err}")

    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
