#!/usr/bin/env python3
"""Validate dataset provenance metadata and review freshness (#3397).

Checks every dataset under ``data/`` (``*.json`` and ``*.md``, excluding
``data/schemas/`` and sidecar ``*.meta.yml`` / ``*.meta.yaml`` files) for
required provenance metadata:

- ``source``: non-empty string identifying the origin or curation reference
- ``license``: non-empty string specifying the license (e.g. ``MIT``)
- ``last_reviewed``: ISO calendar date ``YYYY-MM-DD``

Metadata may live in a sidecar file next to the dataset
(``<dataset_path>.meta.yml`` or ``<dataset_path>.meta.yaml``), inside an inline
JSON ``_metadata`` object (or root-level provenance fields on dict JSON files),
or in YAML frontmatter on Markdown files.

Missing, malformed, or incomplete metadata always fails with exit code 1.
Dates older than the configurable ``max_age_days`` threshold (configured via
``--max-age-days``, ``DATASET_MAX_AGE_DAYS``, or ``[tool.datasets.provenance]``
in ``pyproject.toml``) emit warnings in default warning-first mode, or fail CI
when ``--fail-on-stale`` (or ``DATASET_FAIL_ON_STALE=1``) is set.
"""

from __future__ import annotations

import argparse
import dataclasses
from datetime import date, timedelta
import json
import os
from pathlib import Path
import re
import sys
import tomllib
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_PYPROJECT_PATH = PROJECT_ROOT / "pyproject.toml"
DEFAULT_MAX_AGE_DAYS = 180

DATASET_EXTENSIONS = (".json", ".md")
SIDECAR_SUFFIXES = (".meta.yml", ".meta.yaml")
DEFAULT_EXCLUDE_DIRS = ("schemas",)
REQUIRED_FIELDS = ("source", "license", "last_reviewed")
_PLACEHOLDER_VALUES = {"todo", "tbd", "yyyy-mm-dd", "unknown", "n/a", "none", "null", "?"}
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_YAML_KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.*)$")


@dataclasses.dataclass(frozen=True)
class DatasetProvenanceResult:
    """Validation result for a single dataset file."""

    path: str
    origin: str
    source: str | None
    license: str | None
    last_reviewed: str | None
    age_days: int | None
    stale: bool
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        """Return True when no fatal provenance errors occurred."""
        return not self.errors


@dataclasses.dataclass(frozen=True)
class ProvenanceReport:
    """Aggregate provenance validation summary across inspected datasets."""

    data_dir: str
    reference_date: str
    max_age_days: int
    fail_on_stale: bool
    total_files: int
    passed_count: int
    stale_count: int
    error_count: int
    results: tuple[DatasetProvenanceResult, ...]

    @property
    def exit_code(self) -> int:
        """Return 0 when valid (warnings allowed in warning-first mode), else 1."""
        return 1 if self.error_count > 0 else 0


def get_configured_max_age_days(pyproject_path: Path | None = None) -> int:
    """Return configured max review age in days from env or pyproject.toml."""
    env_raw = os.environ.get("DATASET_MAX_AGE_DAYS", "").strip()
    if env_raw:
        value = int(env_raw)
        if value < 1:
            raise ValueError("DATASET_MAX_AGE_DAYS must be a positive integer.")
        return value

    target_pyproject = pyproject_path or DEFAULT_PYPROJECT_PATH
    if target_pyproject.is_file():
        with target_pyproject.open("rb") as fh:
            parsed = tomllib.load(fh)
        tool_cfg = parsed.get("tool", {})
        datasets_cfg = tool_cfg.get("datasets", {}) if isinstance(tool_cfg, dict) else {}
        prov_cfg = datasets_cfg.get("provenance", {}) if isinstance(datasets_cfg, dict) else {}
        if isinstance(prov_cfg, dict) and "max_age_days" in prov_cfg:
            value = int(prov_cfg["max_age_days"])
            if value < 1:
                raise ValueError("[tool.datasets.provenance].max_age_days must be >= 1.")
            return value

    return DEFAULT_MAX_AGE_DAYS


def discover_dataset_files(
    data_dir: Path,
    *,
    exclude_dirs: tuple[str, ...] = DEFAULT_EXCLUDE_DIRS,
) -> list[Path]:
    """Return sorted dataset paths under ``data_dir`` skipping schemas and sidecars."""
    if not data_dir.exists():
        return []

    excluded_roots = {data_dir / name for name in exclude_dirs}
    discovered: list[Path] = []
    for path in sorted(data_dir.rglob("*")):
        if not path.is_file():
            continue
        if any(parent in excluded_roots for parent in path.parents):
            continue
        if path.name.endswith(SIDECAR_SUFFIXES):
            continue
        if path.suffix.lower() in DATASET_EXTENSIONS:
            discovered.append(path)
    return discovered


def _strip_yaml_inline_comment(raw_value: str) -> str:
    """Strip unquoted trailing `# comment` from a scalar YAML value."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(raw_value):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or raw_value[idx - 1].isspace():
                return raw_value[:idx].strip()
    return raw_value.strip()


def _unquote_yaml_scalar(scalar: str) -> str:
    """Unquote a YAML scalar string while preserving literal content cleanly."""
    if len(scalar) >= 2 and scalar[0] == '"' and scalar[-1] == '"':
        inner = scalar[1:-1]
        return (
            inner.replace('\\"', '"')
            .replace("\\\\", "\\")
            .replace("\\n", "\n")
            .replace("\\t", "\t")
        )
    if len(scalar) >= 2 and scalar[0] == "'" and scalar[-1] == "'":
        return scalar[1:-1].replace("''", "'")
    return scalar


def parse_simple_yaml_mapping(raw_text: str, *, origin_label: str) -> tuple[dict[str, Any] | None, list[str]]:
    """Parse a flat YAML key-value mapping without external dependencies."""
    errors: list[str] = []
    result: dict[str, Any] = {}
    for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped in {"---", "..."}:
            continue
        match = _YAML_KEY_RE.match(stripped)
        if not match:
            errors.append(
                f"{origin_label}:{line_no}: expected 'key: value' mapping entry, got {stripped!r}"
            )
            continue
        key, raw_val = match.group(1), match.group(2)
        cleaned = _strip_yaml_inline_comment(raw_val)
        result[key] = _unquote_yaml_scalar(cleaned)
    if errors:
        return None, errors
    if not result:
        return None, [f"{origin_label}: metadata mapping is empty"]
    return result, []


def _extract_markdown_frontmatter(dataset_path: Path) -> tuple[dict[str, Any] | None, str, list[str]]:
    """Extract YAML frontmatter from a Markdown file when provenance keys are present."""
    try:
        text = dataset_path.read_text(encoding="utf-8")
    except OSError as exc:
        return None, "markdown", [f"unable to read file: {exc}"]

    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, "missing", []

    closing_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            closing_idx = idx
            break
    if closing_idx is None:
        return None, "frontmatter", ["unterminated YAML frontmatter delimiter '---'"]

    block = "\n".join(lines[1:closing_idx])
    mapping, errors = parse_simple_yaml_mapping(block, origin_label=f"{dataset_path.name} frontmatter")
    if errors or mapping is None:
        return None, "frontmatter", errors

    if not any(field in mapping for field in REQUIRED_FIELDS):
        return None, "missing", []
    return mapping, "frontmatter", []


def find_sidecar_paths(dataset_path: Path) -> list[Path]:
    """Return existing sidecar paths (`.meta.yml` / `.meta.yaml`) for ``dataset_path``."""
    return [
        Path(f"{dataset_path}{suffix}")
        for suffix in SIDECAR_SUFFIXES
        if Path(f"{dataset_path}{suffix}").is_file()
    ]


def extract_provenance_metadata(
    dataset_path: Path,
) -> tuple[dict[str, Any] | None, str, list[str]]:
    """Resolve provenance metadata from sidecar, inline JSON block, or MD frontmatter."""
    sidecars = find_sidecar_paths(dataset_path)
    if len(sidecars) > 1:
        names = ", ".join(p.name for p in sidecars)
        return None, "sidecar", [f"multiple provenance sidecar files found: {names}"]
    if len(sidecars) == 1:
        sidecar_path = sidecars[0]
        try:
            raw_yaml = sidecar_path.read_text(encoding="utf-8")
        except OSError as exc:
            return None, f"sidecar:{sidecar_path.name}", [f"unable to read sidecar: {exc}"]
        mapping, errors = parse_simple_yaml_mapping(
            raw_yaml, origin_label=sidecar_path.name
        )
        return mapping, f"sidecar:{sidecar_path.name}", errors

    suffix = dataset_path.suffix.lower()
    if suffix == ".json":
        try:
            payload = json.loads(dataset_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return None, "inline-json", [f"invalid JSON while reading metadata: {exc}"]

        if isinstance(payload, dict):
            if "_metadata" in payload:
                meta = payload["_metadata"]
                if not isinstance(meta, dict):
                    return None, "inline:_metadata", ["'_metadata' must be a JSON object"]
                return meta, "inline:_metadata", []
            if any(field in payload for field in REQUIRED_FIELDS):
                return payload, "inline:top-level", []
        return None, "missing", []

    if suffix == ".md":
        return _extract_markdown_frontmatter(dataset_path)

    return None, "missing", []


def _validate_non_empty_text(value: Any, field_name: str) -> tuple[str | None, str | None]:
    """Validate required non-empty provenance string field without placeholders."""
    if value is None:
        return None, f"missing required provenance field '{field_name}'"
    if not isinstance(value, str):
        return None, f"field '{field_name}' must be a string, got {type(value).__name__}"
    cleaned = value.strip()
    if not cleaned:
        return None, f"field '{field_name}' must not be blank"
    if cleaned.lower() in _PLACEHOLDER_VALUES:
        return None, f"field '{field_name}' contains placeholder value {cleaned!r}"
    return cleaned, None


def validate_single_dataset(
    dataset_path: Path,
    *,
    data_dir: Path,
    reference_date: date,
    max_age_days: int,
    fail_on_stale: bool = False,
) -> DatasetProvenanceResult:
    """Validate one dataset file's provenance metadata and review freshness."""
    try:
        rel_path = dataset_path.relative_to(data_dir).as_posix()
    except ValueError:
        rel_path = dataset_path.as_posix()

    metadata, origin, parse_errors = extract_provenance_metadata(dataset_path)
    errors: list[str] = list(parse_errors)
    warnings: list[str] = []

    if metadata is None:
        if not errors:
            errors.append(
                f"missing provenance metadata (add sidecar '{dataset_path.name}.meta.yml' "
                "or inline '_metadata' with source, license, last_reviewed)"
            )
        return DatasetProvenanceResult(
            path=rel_path,
            origin=origin,
            source=None,
            license=None,
            last_reviewed=None,
            age_days=None,
            stale=False,
            errors=tuple(errors),
            warnings=tuple(warnings),
        )

    source, src_err = _validate_non_empty_text(metadata.get("source"), "source")
    license_val, lic_err = _validate_non_empty_text(metadata.get("license"), "license")
    reviewed_raw, rev_err = _validate_non_empty_text(metadata.get("last_reviewed"), "last_reviewed")
    for err in (src_err, lic_err, rev_err):
        if err:
            errors.append(err)

    age_days: int | None = None
    stale = False
    if reviewed_raw is not None:
        if not _ISO_DATE_RE.match(reviewed_raw):
            errors.append(
                f"field 'last_reviewed' must follow YYYY-MM-DD ISO format, got {reviewed_raw!r}"
            )
        else:
            try:
                reviewed_date = date.fromisoformat(reviewed_raw)
            except ValueError as exc:
                errors.append(f"invalid calendar date in 'last_reviewed' ({reviewed_raw!r}): {exc}")
            else:
                if reviewed_date > reference_date + timedelta(days=1):
                    errors.append(
                        f"'last_reviewed' date {reviewed_raw} cannot be in the future "
                        f"(reference date: {reference_date.isoformat()})"
                    )
                else:
                    age_days = max(0, (reference_date - reviewed_date).days)
                    if age_days > max_age_days:
                        stale = True
                        stale_msg = (
                            f"dataset review is stale ({age_days} days old, "
                            f"last_reviewed={reviewed_raw}, limit={max_age_days} days)"
                        )
                        if fail_on_stale:
                            errors.append(stale_msg)
                        else:
                            warnings.append(stale_msg)

    return DatasetProvenanceResult(
        path=rel_path,
        origin=origin,
        source=source,
        license=license_val,
        last_reviewed=reviewed_raw,
        age_days=age_days,
        stale=stale,
        errors=tuple(errors),
        warnings=tuple(warnings),
    )


def validate_all_datasets(
    data_dir: Path = DEFAULT_DATA_DIR,
    *,
    max_age_days: int | None = None,
    fail_on_stale: bool = False,
    reference_date: date | None = None,
    allow_empty: bool = False,
    files: list[Path] | None = None,
) -> ProvenanceReport:
    """Validate provenance metadata across all dataset files in ``data_dir``."""
    resolved_max_age = (
        max_age_days if max_age_days is not None else get_configured_max_age_days()
    )
    if resolved_max_age < 1:
        raise ValueError("max_age_days must be a positive integer.")

    resolved_ref_date = reference_date or date.today()
    targets = sorted(files) if files is not None else discover_dataset_files(data_dir)

    if not targets and not allow_empty:
        missing_result = DatasetProvenanceResult(
            path=".",
            origin="discovery",
            source=None,
            license=None,
            last_reviewed=None,
            age_days=None,
            stale=False,
            errors=(f"no dataset files found under {data_dir}",),
        )
        return ProvenanceReport(
            data_dir=data_dir.as_posix(),
            reference_date=resolved_ref_date.isoformat(),
            max_age_days=resolved_max_age,
            fail_on_stale=fail_on_stale,
            total_files=0,
            passed_count=0,
            stale_count=0,
            error_count=1,
            results=(missing_result,),
        )

    results = tuple(
        validate_single_dataset(
            path,
            data_dir=data_dir,
            reference_date=resolved_ref_date,
            max_age_days=resolved_max_age,
            fail_on_stale=fail_on_stale,
        )
        for path in targets
    )
    error_count = sum(1 for item in results if not item.ok)
    stale_count = sum(1 for item in results if item.stale)
    passed_count = len(results) - error_count

    return ProvenanceReport(
        data_dir=data_dir.as_posix(),
        reference_date=resolved_ref_date.isoformat(),
        max_age_days=resolved_max_age,
        fail_on_stale=fail_on_stale,
        total_files=len(results),
        passed_count=passed_count,
        stale_count=stale_count,
        error_count=error_count,
        results=results,
    )


def render_markdown_summary(report: ProvenanceReport) -> str:
    """Render a concise GitHub Actions Job Summary Markdown report."""
    lines = [
        "## Dataset Provenance & Freshness Check",
        "",
        f"- **Datasets checked:** {report.total_files}",
        f"- **Valid metadata:** {report.passed_count}",
        f"- **Errors (missing/invalid or enforced stale):** {report.error_count}",
        f"- **Stale reviews (> {report.max_age_days} days):** {report.stale_count} "
        f"({'enforced error' if report.fail_on_stale else 'warning-first mode'})",
        f"- **Reference date:** `{report.reference_date}`",
        "",
    ]

    failing = [r for r in report.results if not r.ok]
    if failing:
        lines.append("### Metadata Errors")
        lines.append("")
        lines.append("| Dataset | Origin | Issue |")
        lines.append("| :--- | :--- | :--- |")
        for item in failing:
            joined = "; ".join(item.errors).replace("|", "\\|")
            lines.append(f"| `{item.path}` | `{item.origin}` | {joined} |")
        lines.append("")

    stale_warnings = [r for r in report.results if r.warnings]
    if stale_warnings:
        lines.append("### Stale Dataset Warnings")
        lines.append("")
        lines.append("| Dataset | Last Reviewed | Age (days) | Warning |")
        lines.append("| :--- | :--- | ---: | :--- |")
        for item in stale_warnings:
            joined = "; ".join(item.warnings).replace("|", "\\|")
            lines.append(
                f"| `{item.path}` | `{item.last_reviewed}` | {item.age_days} | {joined} |"
            )
        lines.append("")

    if not failing and not stale_warnings:
        lines.append("All dataset files have valid, up-to-date provenance metadata.")
        lines.append("")

    return "\n".join(lines)


def _emit_github_annotations(report: ProvenanceReport) -> None:
    """Emit GitHub Actions workflow commands for errors and warnings."""
    for item in report.results:
        repo_rel = f"data/{item.path}" if not item.path.startswith("data/") else item.path
        for err in item.errors:
            print(f"::error file={repo_rel}::{err}")
        for warn in item.warnings:
            print(f"::warning file={repo_rel}::{warn}")


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate dataset provenance metadata (source, license, last_reviewed)."
    )
    parser.add_argument(
        "files",
        nargs="*",
        type=Path,
        help="Optional specific dataset file paths to validate instead of scanning --data-dir.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Directory containing dataset files (default: data/).",
    )
    parser.add_argument(
        "--max-age-days",
        type=int,
        default=None,
        help="Override maximum review age in days (defaults to pyproject.toml / 180).",
    )
    parser.add_argument(
        "--fail-on-stale",
        action="store_true",
        default=os.environ.get("DATASET_FAIL_ON_STALE", "").strip().lower() in {"1", "true", "yes"},
        help="Fail with exit code 1 when last_reviewed exceeds max_age_days (otherwise warning-first).",
    )
    parser.add_argument(
        "--reference-date",
        type=str,
        default=None,
        help="Override reference date in YYYY-MM-DD format (useful for deterministic testing).",
    )
    parser.add_argument(
        "--allow-empty",
        action="store_true",
        help="Do not fail if --data-dir contains zero dataset files.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit structured JSON output.",
    )
    parser.add_argument(
        "--summary-file",
        type=Path,
        default=None,
        help="Append Markdown summary table to this path (defaults to $GITHUB_STEP_SUMMARY when set).",
    )
    parser.add_argument(
        "--github-annotations",
        action="store_true",
        default=os.environ.get("GITHUB_ACTIONS", "").lower() == "true",
        help="Emit ::error / ::warning GitHub Actions annotations.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for dataset provenance validation."""
    args = _parse_args(argv)
    ref_date = date.fromisoformat(args.reference_date) if args.reference_date else None
    report = validate_all_datasets(
        args.data_dir,
        max_age_days=args.max_age_days,
        fail_on_stale=args.fail_on_stale,
        reference_date=ref_date,
        allow_empty=args.allow_empty,
        files=args.files if args.files else None,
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

    if args.github_annotations:
        _emit_github_annotations(report)

    print(
        f"Dataset provenance check: {report.passed_count}/{report.total_files} valid "
        f"(errors={report.error_count}, stale={report.stale_count}, "
        f"max_age_days={report.max_age_days}, mode={'strict' if report.fail_on_stale else 'warning-first'})"
    )
    for item in report.results:
        for warn in item.warnings:
            print(f"[WARN] {item.path} ({item.origin}): {warn}")
        for err in item.errors:
            print(f"[FAIL] {item.path} ({item.origin}): {err}")

    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
