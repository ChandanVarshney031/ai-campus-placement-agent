"""Per-Blueprint Coverage Aggregator & CI Warning Reporter (#3395).

Parses Cobertura `coverage.xml`, groups coverage per blueprint module
(`blueprints/*.py` and `routes/*.py`), sorts ascending by coverage percentage,
prints a clean report table, and appends a warning summary to `GITHUB_STEP_SUMMARY`
for any non-excluded blueprint below the configured threshold.
"""

from __future__ import annotations

import argparse
from fnmatch import fnmatch
import os
from pathlib import Path
import sys
import tomllib
from typing import Any, Dict, Iterable, List, Optional, Tuple
import xml.etree.ElementTree as ET


DEFAULT_THRESHOLD = 50.0
DEFAULT_PREFIXES: Tuple[str, ...] = ("blueprints/", "routes/")
DEFAULT_EXCLUDES: Tuple[str, ...] = ("routes/__init__.py", "blueprints/__init__.py")


def load_blueprint_coverage_config(
    pyproject_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Load threshold, excluded modules, and path prefixes from `pyproject.toml`."""
    threshold = DEFAULT_THRESHOLD
    excludes: List[str] = list(DEFAULT_EXCLUDES)
    prefixes: List[str] = list(DEFAULT_PREFIXES)

    path = Path(pyproject_path) if pyproject_path else Path("pyproject.toml")
    if path.is_file():
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        bp_cfg = (
            data.get("tool", {})
            .get("coverage", {})
            .get("blueprint_report", {})
        )
        if isinstance(bp_cfg, dict):
            if bp_cfg.get("threshold") is not None:
                threshold = float(bp_cfg["threshold"])
            if isinstance(bp_cfg.get("exclude"), list):
                excludes = [str(item).replace("\\", "/").strip() for item in bp_cfg["exclude"] if str(item).strip()]
            if isinstance(bp_cfg.get("prefixes"), list) and bp_cfg["prefixes"]:
                prefixes = [str(item).replace("\\", "/").strip() for item in bp_cfg["prefixes"] if str(item).strip()]

    env_threshold = os.getenv("BLUEPRINT_COVERAGE_THRESHOLD")
    if env_threshold is not None and env_threshold.strip():
        threshold = float(env_threshold.strip())

    env_exclude = os.getenv("BLUEPRINT_COVERAGE_EXCLUDE")
    if env_exclude is not None and env_exclude.strip():
        excludes.extend(p.strip().replace("\\", "/") for p in env_exclude.split(",") if p.strip())

    return {
        "threshold": threshold,
        "exclude": excludes,
        "prefixes": prefixes,
    }


def _is_excluded(module_path: str, exclude_patterns: Iterable[str]) -> bool:
    norm = module_path.replace("\\", "/").lstrip("./")
    for raw_pat in exclude_patterns:
        pat = raw_pat.replace("\\", "/").lstrip("./")
        if not pat:
            continue
        if norm == pat or fnmatch(norm, pat) or Path(norm).name == pat:
            return True
    return False


def _matches_prefix(module_path: str, prefixes: Iterable[str]) -> bool:
    norm = module_path.replace("\\", "/").lstrip("./")
    return any(norm.startswith(p.lstrip("./")) for p in prefixes)


def parse_blueprint_coverage_xml(
    xml_content: str,
    *,
    prefixes: Iterable[str] = DEFAULT_PREFIXES,
    exclude: Iterable[str] = DEFAULT_EXCLUDES,
) -> Dict[str, Any]:
    """Group Cobertura XML coverage rows by blueprint module and sort by coverage ascending."""
    root = ET.fromstring(xml_content)
    per_file: Dict[str, Dict[str, Any]] = {}
    excluded_modules: List[str] = []

    for cls in root.findall(".//class"):
        raw_filename = (cls.attrib.get("filename") or cls.attrib.get("name") or "").replace("\\", "/").lstrip("./")
        if not raw_filename or not _matches_prefix(raw_filename, prefixes):
            continue

        if _is_excluded(raw_filename, exclude):
            if raw_filename not in excluded_modules:
                excluded_modules.append(raw_filename)
            continue

        entry = per_file.setdefault(
            raw_filename,
            {"line_hits": {}, "rates": [], "lines_valid": 0, "lines_covered": 0},
        )
        lines_el = cls.find("lines")
        if lines_el is not None:
            line_nodes = lines_el.findall("line")
            if line_nodes:
                for ln in line_nodes:
                    num = int(ln.attrib.get("number", "0"))
                    hits = int(ln.attrib.get("hits", "0"))
                    prev = entry["line_hits"].get(num, 0)
                    entry["line_hits"][num] = max(prev, hits)
                continue

        if "line-rate" in cls.attrib:
            entry["rates"].append(float(cls.attrib.get("line-rate", "0.0")))

    modules: List[Dict[str, Any]] = []
    for mod_path, info in per_file.items():
        if info["line_hits"]:
            valid = len(info["line_hits"])
            covered = sum(1 for h in info["line_hits"].values() if h > 0)
            pct = round((covered / valid) * 100.0, 1) if valid else 100.0
        elif info["rates"]:
            avg_rate = sum(info["rates"]) / len(info["rates"])
            valid = 0
            covered = 0
            pct = round(avg_rate * 100.0, 1)
        else:
            valid = 0
            covered = 0
            pct = 0.0

        modules.append(
            {
                "module": mod_path,
                "lines_covered": covered,
                "lines_valid": valid,
                "coverage_pct": pct,
            }
        )

    modules.sort(key=lambda item: (item["coverage_pct"], item["module"]))
    excluded_modules.sort()

    return {
        "modules": modules,
        "excluded_modules": excluded_modules,
    }


def build_blueprint_coverage_report(
    xml_content: str,
    *,
    threshold: Optional[float] = None,
    exclude: Optional[Iterable[str]] = None,
    prefixes: Optional[Iterable[str]] = None,
    pyproject_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Build sorted per-blueprint coverage table and threshold warning summary."""
    cfg = load_blueprint_coverage_config(pyproject_path=pyproject_path)
    resolved_threshold = float(threshold) if threshold is not None else float(cfg["threshold"])
    resolved_exclude = list(exclude) if exclude is not None else list(cfg["exclude"])
    resolved_prefixes = list(prefixes) if prefixes is not None else list(cfg["prefixes"])

    parsed = parse_blueprint_coverage_xml(
        xml_content,
        prefixes=resolved_prefixes,
        exclude=resolved_exclude,
    )
    modules = parsed["modules"]
    below_threshold = [m for m in modules if m["coverage_pct"] < resolved_threshold]

    lines: List[str] = [
        "### Blueprint Module Coverage Report (#3395)",
        "",
        f"- **Blueprint Warning Threshold:** `{resolved_threshold:.1f}%`",
        f"- **Blueprints Evaluated:** `{len(modules)}`",
        f"- **Below Threshold:** `{len(below_threshold)}`",
        "",
    ]

    if below_threshold:
        lines.extend(
            [
                "> [!WARNING]",
                f"> {len(below_threshold)} blueprint module(s) are below the `{resolved_threshold:.1f}%` coverage warning threshold.",
                "",
                "#### Blueprints Below Threshold",
                "",
                "| Blueprint Module | Coverage | Covered / Valid Lines |",
                "|---|---:|---:|",
            ]
        )
        for mod in below_threshold:
            line_stat = f"{mod['lines_covered']} / {mod['lines_valid']}" if mod["lines_valid"] else "n/a"
            lines.append(f"| `{mod['module']}` | `{mod['coverage_pct']:.1f}%` | {line_stat} |")
        lines.append("")
    else:
        lines.append(f"All `{len(modules)}` blueprint modules meet or exceed `{resolved_threshold:.1f}%` line coverage.\n")

    if modules:
        lines.extend(
            [
                "#### All Blueprints Sorted by Coverage",
                "",
                "| Blueprint Module | Coverage | Covered / Valid Lines | Status |",
                "|---|---:|---:|---|",
            ]
        )
        for mod in modules:
            line_stat = f"{mod['lines_covered']} / {mod['lines_valid']}" if mod["lines_valid"] else "n/a"
            status = "WARN" if mod["coverage_pct"] < resolved_threshold else "OK"
            lines.append(
                f"| `{mod['module']}` | `{mod['coverage_pct']:.1f}%` | {line_stat} | {status} |"
            )
        lines.append("")

    if parsed["excluded_modules"]:
        excl_str = ", ".join(f"`{m}`" for m in parsed["excluded_modules"])
        lines.append(f"_Excluded modules:_ {excl_str}\n")

    return {
        "threshold": resolved_threshold,
        "exclude": resolved_exclude,
        "modules": modules,
        "below_threshold": below_threshold,
        "excluded_modules": parsed["excluded_modules"],
        "markdown": "\n".join(lines),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Group coverage.xml by blueprint module, sort by coverage, and warn on weak spots."
    )
    parser.add_argument("--xml", default="blueprint-coverage.xml", help="Path to Cobertura XML file")
    parser.add_argument("--pyproject", default="pyproject.toml", help="Path to pyproject.toml config")
    parser.add_argument("--threshold", type=float, default=None, help="Override warning threshold percentage")
    parser.add_argument(
        "--exclude",
        action="append",
        default=None,
        help="Glob or module path to exclude (repeatable)",
    )
    parser.add_argument("--summary-file", default=None, help="Optional GITHUB_STEP_SUMMARY path")
    parser.add_argument("--output", default=None, help="Optional Markdown file output path")
    parser.add_argument(
        "--fail-below-threshold",
        action="store_true",
        help="Exit non-zero if any non-excluded blueprint is below threshold",
    )
    args = parser.parse_args(argv)

    xml_path = Path(args.xml)
    if not xml_path.is_file():
        print(f"Blueprint coverage XML not found: {xml_path}", file=sys.stderr)
        return 1

    cfg = load_blueprint_coverage_config(pyproject_path=Path(args.pyproject))
    merged_exclude = list(cfg["exclude"])
    if args.exclude:
        merged_exclude.extend(args.exclude)

    report = build_blueprint_coverage_report(
        xml_path.read_text(encoding="utf-8"),
        threshold=args.threshold if args.threshold is not None else cfg["threshold"],
        exclude=merged_exclude,
        prefixes=cfg["prefixes"],
        pyproject_path=Path(args.pyproject),
    )

    print(report["markdown"])

    if os.getenv("GITHUB_ACTIONS") == "true":
        for mod in report["below_threshold"]:
            print(
                f"::warning file={mod['module']}::Blueprint coverage {mod['coverage_pct']:.1f}% is below threshold {report['threshold']:.1f}%"
            )

    summary_target = args.summary_file or os.getenv("GITHUB_STEP_SUMMARY")
    if summary_target:
        with open(summary_target, "a", encoding="utf-8") as fh:
            fh.write(report["markdown"] + "\n")

    if args.output:
        Path(args.output).write_text(report["markdown"], encoding="utf-8")

    if args.fail_below_threshold and report["below_threshold"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
