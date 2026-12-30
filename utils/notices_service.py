"""Third-party dependency & external dataset attribution notice service (#3398)."""
from __future__ import annotations

import dataclasses
import importlib.metadata
import json
from pathlib import Path
import re
import tomllib
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Recognizable OSI/SPDX license tokens for automatic classification.
RECOGNIZED_LICENSE_TOKENS = (
    "MIT",
    "BSD",
    "BSD-2-CLAUSE",
    "BSD-3-CLAUSE",
    "APACHE",
    "APACHE-2.0",
    "APACHE 2.0",
    "ISC",
    "MPL",
    "MPL-2.0",
    "PSF",
    "PSF-2.0",
    "PYTHON SOFTWARE FOUNDATION",
    "LGPL",
    "LGPL-3.0",
    "GPL",
    "OFL",
    "CC-BY",
    "CC0",
    "UNLICENSE",
    "ZLIB",
)

UNRECOGNIZED_LICENSE_MARKERS = {"", "unknown", "none", "n/a", "other", "custom", "proprietary", "tbd"}

# Verified baseline SPDX metadata for declared repository Python packages when
# inspecting without an active virtualenv installed (overridden if installed
# distribution metadata reports a clearer or unrecognized license).
VERIFIED_PYTHON_CATALOG: Dict[str, Dict[str, str]] = {
    "flask": {"license": "BSD-3-Clause", "homepage": "https://palletsprojects.com/p/flask/", "scope": "runtime"},
    "flask-wtf": {"license": "BSD-3-Clause", "homepage": "https://flask-wtf.readthedocs.io/", "scope": "runtime"},
    "google-genai": {"license": "Apache-2.0", "homepage": "https://github.com/googleapis/python-genai", "scope": "runtime"},
    "pypdf2": {"license": "BSD-3-Clause", "homepage": "https://pypdf2.readthedocs.io/", "scope": "runtime"},
    "python-docx": {"license": "MIT", "homepage": "https://github.com/python-openxml/python-docx", "scope": "runtime"},
    "reportlab": {"license": "BSD-3-Clause", "homepage": "https://www.reportlab.com/", "scope": "runtime"},
    "python-dotenv": {"license": "BSD-3-Clause", "homepage": "https://github.com/theskumar/python-dotenv", "scope": "runtime"},
    "beautifulsoup4": {"license": "MIT", "homepage": "https://www.crummy.com/software/BeautifulSoup/", "scope": "runtime"},
    "gunicorn": {"license": "MIT", "homepage": "https://gunicorn.org/", "scope": "runtime"},
    "psycopg2-binary": {"license": "LGPL-3.0-with-linking-exception", "homepage": "https://www.psycopg.org/", "scope": "runtime"},
    "python-dateutil": {"license": "Apache-2.0 OR BSD-3-Clause", "homepage": "https://github.com/dateutil/dateutil", "scope": "runtime"},
    "pytest": {"license": "MIT", "homepage": "https://docs.pytest.org/", "scope": "dev"},
    "pytest-cov": {"license": "MIT", "homepage": "https://github.com/pytest-dev/pytest-cov", "scope": "dev"},
    "pytest-xdist": {"license": "MIT", "homepage": "https://github.com/pytest-dev/pytest-xdist", "scope": "dev"},
    "hypothesis": {"license": "MPL-2.0", "homepage": "https://hypothesis.works/", "scope": "dev"},
    "flake8": {"license": "MIT", "homepage": "https://flake8.pycqa.org/", "scope": "dev"},
    "black": {"license": "MIT", "homepage": "https://black.readthedocs.io/", "scope": "dev"},
    "mypy": {"license": "MIT", "homepage": "https://mypy-lang.org/", "scope": "dev"},
    "pdoc": {"license": "MIT-0", "homepage": "https://pdoc.dev/", "scope": "dev"},
    "interrogate": {"license": "MIT", "homepage": "https://interrogate.readthedocs.io/", "scope": "dev"},
    "pillow": {"license": "MIT-CMU", "homepage": "https://python-pillow.org/", "scope": "dev"},
}

CDN_FRONTEND_NOTICES: Tuple[Dict[str, str], ...] = (
    {
        "name": "Bootstrap CSS",
        "version": "5.3.0",
        "license": "MIT",
        "url": "https://getbootstrap.com/",
        "attribution": "The Bootstrap Authors / Twitter, Inc. (loaded via jsDelivr CDN with SRI in templates/base.html).",
    },
    {
        "name": "Font Awesome Free",
        "version": "6.4.0",
        "license": "CC-BY-4.0 AND SIL-OFL-1.1 AND MIT",
        "url": "https://fontawesome.com/",
        "attribution": "Fonticons, Inc. (icons CC BY 4.0, fonts SIL OFL 1.1, CSS MIT).",
    },
    {
        "name": "Inter Font",
        "version": "Google Fonts",
        "license": "OFL-1.1",
        "url": "https://rsms.me/inter/",
        "attribution": "Rasmus Andersson (loaded via Google Fonts in templates/base.html).",
    },
)

LICENSE_TEXTS: Dict[str, str] = {
    "MIT": (
        "Permission is hereby granted, free of charge, to any person obtaining a copy of this software\n"
        "and associated documentation files (the \"Software\"), to deal in the Software without restriction,\n"
        "including without limitation the rights to use, copy, modify, merge, publish, distribute,\n"
        "sublicense, and/or sell copies of the Software, subject to preserving the copyright and permission notice.\n"
        "Full repository license: see LICENSE at the repository root."
    ),
    "BSD-3-Clause": (
        "Redistribution and use in source and binary forms, with or without modification, are permitted\n"
        "provided that redistributions of source code or binary form reproduce the copyright notice,\n"
        "this list of conditions, and the standard no-endorsement and AS-IS warranty disclaimer."
    ),
    "Apache-2.0": (
        "Licensed under the Apache License, Version 2.0 (the \"License\"); you may not use these files\n"
        "except in compliance with the License. Obtain a copy at https://www.apache.org/licenses/LICENSE-2.0.\n"
        "Distributed on an \"AS IS\" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND."
    ),
    "MPL-2.0": (
        "Subject to the terms of the Mozilla Public License, v. 2.0.\n"
        "Obtain a copy at https://mozilla.org/MPL/2.0/."
    ),
    "LGPL-3.0-with-linking-exception": (
        "Licensed under the GNU Lesser General Public License v3 with the psycopg linking exception;\n"
        "see https://www.gnu.org/licenses/lgpl-3.0.html and https://www.psycopg.org/docs/."
    ),
}

_REQ_PIN_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*(==|>=|<=|~=|!=|>|<)?\s*([^\s;#\\]+)?")
_EXCLUDED_DATASET_FILES = {
    "base_template_allowlist.json",
    "blueprint_audit_exceptions.json",
}


@dataclasses.dataclass(frozen=True)
class DependencyNotice:
    """Attribution record for one declared Python or JS dependency."""

    ecosystem: str  # "python", "npm", or "cdn"
    name: str
    version: str
    license: str
    scope: str
    homepage: str
    license_recognized: bool
    source_detail: str


@dataclasses.dataclass(frozen=True)
class DatasetNotice:
    """Provenance/attribution entry for a dataset file under ``data/``."""

    path: str
    source: str
    license: str
    last_reviewed: str
    attribution_status: str  # "documented", "curated_repo_default", "needs_review"


def is_recognizable_license(license_str: Optional[str]) -> bool:
    """Return True when ``license_str`` matches a recognized open-source license."""
    cleaned = " ".join((license_str or "").strip().split())
    if not cleaned:
        return False
    lowered = cleaned.lower()
    if lowered in UNRECOGNIZED_LICENSE_MARKERS:
        return False
    upper = cleaned.upper()
    return any(token in upper for token in RECOGNIZED_LICENSE_TOKENS)


def _normalize_classifier_license(classifiers: Iterable[str]) -> Optional[str]:
    """Extract readable license name from Python package Trove classifiers."""
    found: List[str] = []
    for clf in classifiers:
        if not isinstance(clf, str) or "License ::" not in clf:
            continue
        leaf = clf.split("::")[-1].strip()
        if leaf and leaf.lower() not in {"osi approved", "other/proprietary license"}:
            found.append(leaf)
        elif "other/proprietary license" in clf.lower():
            return "Proprietary (Unrecognized OSS License)"
    if not found:
        return None
    joined = " / ".join(dict.fromkeys(found))
    mapping = {
        "MIT License": "MIT",
        "BSD License": "BSD-3-Clause",
        "Apache Software License": "Apache-2.0",
        "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
        "ISC License (ISCL)": "ISC",
        "Python Software Foundation License": "PSF-2.0",
    }
    return mapping.get(joined, joined)


def _read_installed_package_metadata(pkg_name: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Query `importlib.metadata` for `(version, license_str, homepage)` if installed."""
    try:
        dist = importlib.metadata.distribution(pkg_name)
    except importlib.metadata.PackageNotFoundError:
        return None, None, None

    meta = dist.metadata
    lic_expr = (meta.get("License-Expression") or "").strip()
    raw_lic = (meta.get("License") or "").strip()
    classifiers = meta.get_all("Classifier") or []

    # Reject multi-line full license blobs in Metadata `License` field in favor of short identifier
    short_lic = lic_expr or (raw_lic if ("\n" not in raw_lic and len(raw_lic) <= 64) else "")
    if not is_recognizable_license(short_lic):
        clf_lic = _normalize_classifier_license(classifiers)
        if clf_lic:
            short_lic = clf_lic
        elif raw_lic and "MIT" in raw_lic.upper()[:120]:
            short_lic = "MIT"
        elif raw_lic and "APACHE" in raw_lic.upper()[:120]:
            short_lic = "Apache-2.0"
        elif raw_lic and "BSD" in raw_lic.upper()[:120]:
            short_lic = "BSD-3-Clause"

    homepage = (meta.get("Home-page") or "").strip()
    if not homepage:
        for proj_url in meta.get_all("Project-URL") or []:
            if "," in proj_url:
                label, url_val = proj_url.split(",", 1)
                if label.strip().lower() in {"homepage", "repository", "source"}:
                    homepage = url_val.strip()
                    break
    return dist.version, (short_lic or None), (homepage or None)


def _parse_requirements_file(path: Path) -> Dict[str, str]:
    """Parse ``pkg==ver`` / ``pkg>=ver`` entries from requirements files."""
    if not path.is_file():
        return {}
    specs: Dict[str, str] = {}
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith(("#", "-", "--")):
            continue
        if "--hash=" in line and not _REQ_PIN_RE.match(line):
            continue
        match = _REQ_PIN_RE.match(line)
        if not match:
            continue
        name, op, ver = match.group(1), match.group(2) or "", match.group(3) or ""
        specs[name] = f"{op}{ver}" if ver else "unspecified"
    return specs


def _parse_pyproject_python_deps(pyproject_path: Path) -> Dict[str, Tuple[str, str]]:
    """Parse declared dependencies & optional dev tools from ``pyproject.toml``."""
    if not pyproject_path.is_file():
        return {}
    with pyproject_path.open("rb") as fh:
        data = tomllib.load(fh)
    proj = data.get("project", {})
    found: Dict[str, Tuple[str, str]] = {}
    for scope, raw_list in (
        ("runtime", proj.get("dependencies", [])),
        ("dev", proj.get("optional-dependencies", {}).get("dev", [])),
    ):
        for entry in raw_list:
            match = _REQ_PIN_RE.match(str(entry).strip())
            if match:
                name, op, ver = match.group(1), match.group(2) or "", match.group(3) or ""
                found[name] = (f"{op}{ver}" if ver else "unspecified", scope)
    return found


def collect_python_dependency_notices(
    repo_root: Path = PROJECT_ROOT,
    *,
    metadata_lookup=None,
) -> List[DependencyNotice]:
    """Collect license notices for all declared Python dependencies cleanly and deterministically."""
    req_specs = _parse_requirements_file(repo_root / "requirements.txt")
    lock_specs = _parse_requirements_file(repo_root / "requirements-lock.txt")
    pyproj_specs = _parse_pyproject_python_deps(repo_root / "pyproject.toml")

    # Merge preserving canonical casing
    by_lower: Dict[str, Dict[str, str]] = {}
    for name, (spec, scope) in pyproj_specs.items():
        by_lower[name.lower()] = {"name": name, "version": spec, "scope": scope}
    for name, spec in req_specs.items():
        key = name.lower()
        existing = by_lower.get(key)
        scope = "dev" if key in {"pytest", "hypothesis", "flake8", "black", "mypy", "pdoc", "interrogate"} else "runtime"
        by_lower[key] = {
            "name": name,
            "version": existing["version"] if existing else spec,
            "scope": scope,
        }
    for name, spec in lock_specs.items():
        key = name.lower()
        existing = by_lower.get(key)
        pinned = spec.lstrip("=")
        scope = existing["scope"] if existing else (
            "dev" if key in {"pytest", "hypothesis", "flake8", "black"} else "runtime"
        )
        by_lower[key] = {
            "name": existing["name"] if existing else name,
            "version": pinned,
            "scope": scope,
        }

    lookup_fn = metadata_lookup or _read_installed_package_metadata
    notices: List[DependencyNotice] = []
    for key in sorted(by_lower):
        info = by_lower[key]
        name = info["name"]
        declared_ver = info["version"]
        catalog_entry = VERIFIED_PYTHON_CATALOG.get(key)

        inst_ver, inst_lic, inst_home = lookup_fn(name)
        resolved_ver = declared_ver if declared_ver and declared_ver != "unspecified" else (inst_ver or "unspecified")

        if inst_lic is not None:
            if not is_recognizable_license(inst_lic):
                lic_str = inst_lic
                src_detail = "importlib.metadata"
            elif catalog_entry is not None:
                # Keep deterministic canonical SPDX wording when both sources agree it is recognizable
                lic_str = catalog_entry["license"]
                src_detail = "verified_catalog"
            else:
                lic_str = inst_lic
                src_detail = "importlib.metadata"
        elif catalog_entry is not None:
            lic_str = catalog_entry["license"]
            src_detail = "verified_catalog"
        else:
            lic_str = "UNKNOWN"
            src_detail = "missing_metadata"

        recognized = is_recognizable_license(lic_str)
        homepage = (catalog_entry["homepage"] if catalog_entry else "") or inst_home or ""
        notices.append(
            DependencyNotice(
                ecosystem="python",
                name=name,
                version=resolved_ver,
                license=lic_str if recognized else f"{lic_str or 'UNKNOWN'} (Manual Review Required)",
                scope=info["scope"],
                homepage=homepage,
                license_recognized=recognized,
                source_detail=src_detail,
            )
        )
    return notices


def collect_npm_dependency_notices(repo_root: Path = PROJECT_ROOT) -> List[DependencyNotice]:
    """Collect declared JS/Node package notices from ``package.json`` & ``package-lock.json``."""
    pkg_json_path = repo_root / "package.json"
    if not pkg_json_path.is_file():
        return []
    pkg_data = json.loads(pkg_json_path.read_text(encoding="utf-8"))
    lock_packages: Dict[str, Any] = {}
    lock_path = repo_root / "package-lock.json"
    if lock_path.is_file():
        lock_packages = json.loads(lock_path.read_text(encoding="utf-8")).get("packages", {})

    notices: List[DependencyNotice] = []
    for scope, field in (("runtime", "dependencies"), ("dev", "devDependencies")):
        deps = pkg_data.get(field, {})
        if not isinstance(deps, dict):
            continue
        for name in sorted(deps):
            constraint = str(deps[name])
            lock_meta = lock_packages.get(f"node_modules/{name}", {})
            ver = str(lock_meta.get("version") or constraint)
            raw_lic = str(lock_meta.get("license") or "").strip() or "UNKNOWN"
            recognized = is_recognizable_license(raw_lic)
            notices.append(
                DependencyNotice(
                    ecosystem="npm",
                    name=name,
                    version=ver,
                    license=raw_lic if recognized else f"{raw_lic} (Manual Review Required)",
                    scope=scope,
                    homepage=f"https://www.npmjs.com/package/{name}",
                    license_recognized=recognized,
                    source_detail="package-lock.json" if lock_meta else "package.json",
                )
            )
    return notices


def _parse_simple_sidecar(path: Path) -> Dict[str, str]:
    """Read `key: value` fields from an optional `.meta.yml` sidecar."""
    out: Dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#") or ":" not in clean:
            continue
        k, v = clean.split(":", 1)
        val = v.strip().strip('"').strip("'")
        out[k.strip()] = val
    return out


def collect_dataset_notices(repo_root: Path = PROJECT_ROOT) -> List[DatasetNotice]:
    """Collect attribution, license, and review-date notices for ``data/`` datasets."""
    data_dir = repo_root / "data"
    if not data_dir.is_dir():
        return []
    schemas_dir = data_dir / "schemas"
    entries: List[DatasetNotice] = []

    for path in sorted(data_dir.rglob("*")):
        if not path.is_file():
            continue
        if schemas_dir in path.parents:
            continue
        if path.name.endswith((".meta.yml", ".meta.yaml")) or path.name in _EXCLUDED_DATASET_FILES:
            continue
        if path.suffix.lower() not in {".json", ".md"}:
            continue

        rel = path.relative_to(data_dir).as_posix()
        source = ""
        lic = ""
        reviewed = ""

        for sfx in (".meta.yml", ".meta.yaml"):
            sidecar = Path(f"{path}{sfx}")
            if sidecar.is_file():
                sc = _parse_simple_sidecar(sidecar)
                source = sc.get("source", "")
                lic = sc.get("license", "")
                reviewed = sc.get("last_reviewed", "")
                break

        if path.suffix.lower() == ".json":
            try:
                obj = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                obj = None
            if isinstance(obj, dict):
                meta = obj.get("_metadata") if isinstance(obj.get("_metadata"), dict) else obj
                if not source:
                    raw_src = meta.get("source")
                    if isinstance(raw_src, str) and raw_src.strip():
                        source = raw_src.strip()
                    elif isinstance(obj.get("description"), str) and obj["description"].strip():
                        desc = " ".join(obj["description"].split())[:100]
                        source = f"Repository curated dataset ({desc})"
                if not lic and isinstance(meta.get("license"), str):
                    lic = meta["license"].strip()
                if not reviewed:
                    for key in ("last_reviewed", "last_updated"):
                        val = meta.get(key)
                        if isinstance(val, str) and val.strip() and val.strip().upper() != "YYYY-MM-DD":
                            reviewed = val.strip()
                            break

        if not source:
            source = f"AI Campus Placement Agent curated dataset (data/{rel})"
        if lic:
            status = "documented"
        else:
            lic = "MIT (Repository License)"
            status = "curated_repo_default"
        if not reviewed:
            reviewed = "Maintained in repository"

        entries.append(
            DatasetNotice(
                path=rel,
                source=source,
                license=lic,
                last_reviewed=reviewed,
                attribution_status=status,
            )
        )
    return entries


def build_notices_context(
    repo_root: Path = PROJECT_ROOT,
    *,
    metadata_lookup=None,
) -> Dict[str, Any]:
    """Build complete structured notice data for file rendering and web display."""
    python_deps = collect_python_dependency_notices(repo_root, metadata_lookup=metadata_lookup)
    npm_deps = collect_npm_dependency_notices(repo_root)
    cdn_deps = [
        DependencyNotice(
            ecosystem="cdn",
            name=item["name"],
            version=item["version"],
            license=item["license"],
            scope="frontend",
            homepage=item["url"],
            license_recognized=True,
            source_detail="templates/base.html",
        )
        for item in CDN_FRONTEND_NOTICES
    ]

    all_deps = [*python_deps, *npm_deps, *cdn_deps]
    manual_review_deps = [d for d in all_deps if not d.license_recognized]
    datasets = collect_dataset_notices(repo_root)

    return {
        "project_license": "MIT",
        "python_dependencies": python_deps,
        "npm_dependencies": npm_deps,
        "cdn_dependencies": cdn_deps,
        "manual_review_dependencies": manual_review_deps,
        "datasets": datasets,
        "license_texts": LICENSE_TEXTS,
        "counts": {
            "total_dependencies": len(all_deps),
            "python": len(python_deps),
            "npm": len(npm_deps),
            "cdn": len(cdn_deps),
            "manual_review": len(manual_review_deps),
            "datasets": len(datasets),
        },
    }


def render_notices_document(context: Dict[str, Any]) -> str:
    """Render deterministic repository root ``NOTICES`` text/Markdown document."""
    counts = context["counts"]
    lines: List[str] = [
        "# THIRD-PARTY SOFTWARE AND DATA NOTICES",
        "",
        "Generated automatically by `scripts/generate_notices.py` from repository dependency",
        "manifests (`requirements.txt`, `requirements-lock.txt`, `pyproject.toml`, `package.json`,",
        "`package-lock.json`), frontend CDN inclusions (`templates/base.html`), and `data/` metadata.",
        "",
        f"- **Project License:** {context['project_license']} (see `LICENSE`)",
        f"- **Dependencies:** {counts['total_dependencies']} total "
        f"({counts['python']} Python, {counts['npm']} npm, {counts['cdn']} CDN)",
        f"- **Datasets & External Content:** {counts['datasets']} files under `data/`",
        f"- **Manual License Review Queue:** {counts['manual_review']} package(s)",
        "",
        "## Packages Requiring Manual License Review",
        "",
    ]

    review_deps: List[DependencyNotice] = context["manual_review_dependencies"]
    if review_deps:
        lines.append("| Ecosystem | Package | Version | Reported License | Metadata Source |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for dep in review_deps:
            lines.append(
                f"| `{dep.ecosystem}` | `{dep.name}` | `{dep.version}` | {dep.license} | `{dep.source_detail}` |"
            )
    else:
        lines.append("None — all declared packages have recognizable open-source licenses.")
    lines.append("")

    for section_title, dep_list in (
        ("Python Dependencies", context["python_dependencies"]),
        ("Frontend & Node Dependencies", [*context["npm_dependencies"], *context["cdn_dependencies"]]),
    ):
        lines.append(f"## {section_title}")
        lines.append("")
        lines.append("| Package | Version | Scope | License | Reference |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for dep in dep_list:
            ref = dep.homepage or "-"
            lines.append(
                f"| `{dep.name}` | `{dep.version}` | `{dep.scope}` | {dep.license} | {ref} |"
            )
        lines.append("")

    lines.append("## Curated Datasets & External Content (`data/`)")
    lines.append("")
    lines.append("| Dataset | Source / Attribution | License | Last Reviewed |")
    lines.append("| :--- | :--- | :--- | :--- |")
    for ds in context["datasets"]:
        safe_src = ds.source.replace("|", "\\|")
        lines.append(
            f"| `data/{ds.path}` | {safe_src} | {ds.license} | `{ds.last_reviewed}` |"
        )
    lines.append("")

    lines.append("## Standard Open-Source License Texts")
    lines.append("")
    for lic_name, lic_body in context["license_texts"].items():
        lines.append(f"### {lic_name}")
        lines.append("")
        lines.append("```text")
        lines.append(lic_body)
        lines.append("```")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
