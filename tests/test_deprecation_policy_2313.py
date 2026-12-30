"""
Tests for Issue #2313: Strict Pytest DeprecationWarning Enforcement,
Documented Third-Party Ignore List, and Clean Project Deprecation Audit.
"""

import ast
import datetime as dt
import re
import sys
import tomllib
import types
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

if "dotenv" not in sys.modules:
    try:
        import dotenv  # noqa: F401
    except ImportError:
        _mod = types.ModuleType("dotenv")
        _mod.load_dotenv = lambda *a, **k: False
        sys.modules["dotenv"] = _mod

PROJECT_ROOT_PREFIXES = (
    "app",
    "config",
    "prompts",
    "agents",
    "analyzers",
    "blueprints",
    "db",
    "routes",
    "scripts",
    "services",
    "tests",
    "utils",
)

DEPRECATED_CALLS = frozenset(
    {
        "utcnow",
        "utcfromtimestamp",
        "find_loader",
        "get_loader",
        "assertEquals",
        "assertNotEquals",
        "assertRaisesRegexp",
        "failUnless",
        "get_event_loop",
    }
)

DEPRECATED_MODULES = frozenset(
    {
        "cgi",
        "cgitb",
        "imghdr",
        "sndhdr",
        "uu",
        "pipes",
        "crypt",
        "telnetlib",
        "pkg_resources",
        "distutils",
    }
)


def _apply_pytest_filter_spec(spec: str) -> None:
    """Apply a pytest filterwarnings string using stdlib warnings.filterwarnings."""
    parts = spec.split(":")
    action = parts[0] if len(parts) > 0 and parts[0] else "default"
    msg = parts[1] if len(parts) > 1 else ""
    cat_name = parts[2] if len(parts) > 2 and parts[2] else "Warning"
    mod = parts[3] if len(parts) > 3 else ""
    lineno = int(parts[4]) if len(parts) > 4 and parts[4] else 0
    if cat_name == "DeprecationWarning":
        category = DeprecationWarning
    elif cat_name == "ResourceWarning":
        category = ResourceWarning
    else:
        category = Warning
    warnings.filterwarnings(action, message=msg, category=category, module=mod, lineno=lineno)


class TestDeprecationWarningPolicy2313(unittest.TestCase):
    def test_pyproject_configures_error_default_and_documented_third_party_ignores(self) -> None:
        pyproject_path = REPO_ROOT / "pyproject.toml"
        raw_text = pyproject_path.read_text(encoding="utf-8")
        data = tomllib.loads(raw_text)

        filters = data["tool"]["pytest"]["ini_options"]["filterwarnings"]
        dep_filters = [e for e in filters if "::DeprecationWarning" in e]
        self.assertGreaterEqual(len(dep_filters), 5)
        self.assertEqual(dep_filters[0], "error::DeprecationWarning")

        lines = raw_text.splitlines()
        for entry in dep_filters[1:]:
            self.assertTrue(
                entry.startswith("ignore::DeprecationWarning:"),
                f"Expected explicit per-package DeprecationWarning ignore, got: {entry!r}",
            )
            mod_pattern = entry.split(":", 3)[3]
            self.assertNotEqual(mod_pattern, "", "Global DeprecationWarning ignore is forbidden")
            mod_base = mod_pattern.split("(", 1)[0].replace("\\", "").split(".")[0]
            self.assertNotIn(
                mod_base,
                PROJECT_ROOT_PREFIXES,
                f"Project code package {mod_base!r} must not be placed in ignore list",
            )

            # Verify each ignore line has a preceding `# Reason:` comment
            prefix_marker = f"ignore::DeprecationWarning:{mod_base}"
            matching_idx = [
                i
                for i, line in enumerate(lines)
                if prefix_marker in line and not line.strip().startswith("#")
            ]
            self.assertTrue(matching_idx, f"Could not locate {entry!r} in pyproject.toml")
            prev_line = lines[matching_idx[0] - 1].strip()
            self.assertTrue(
                prev_line.startswith("# Reason:"),
                f"Missing '# Reason:' comment above {entry!r} (found: {prev_line!r})",
            )

    def test_project_deprecation_errors_while_third_party_ignores_apply(self) -> None:
        data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        filters = data["tool"]["pytest"]["ini_options"]["filterwarnings"]

        with warnings.catch_warnings():
            warnings.resetwarnings()
            for spec in filters:
                _apply_pytest_filter_spec(spec)

            # Any project module warning must raise DeprecationWarning (error in pytest/CI)
            with self.assertRaises(DeprecationWarning):
                warnings.warn_explicit(
                    "new deprecated API in project code",
                    category=DeprecationWarning,
                    filename="utils/sample_project_module.py",
                    lineno=12,
                    module="utils.sample_project_module",
                )

            # Listed third-party package warning is ignored per filterwarnings
            warnings.warn_explicit(
                "PyPDF2 upstream deprecation notice",
                category=DeprecationWarning,
                filename="PyPDF2/__init__.py",
                lineno=1,
                module="PyPDF2",
            )

    def test_repository_contains_no_deprecated_calls_or_modules(self) -> None:
        hits = []
        scan_roots = (
            "app.py",
            "config.py",
            "routes",
            "utils",
            "agents",
            "blueprints",
            "services",
            "analyzers",
            "scripts",
            "tests",
        )
        for root_entry in scan_roots:
            p = REPO_ROOT / root_entry
            files = [p] if p.is_file() else sorted(p.rglob("*.py"))
            for fp in files:
                if "__pycache__" in fp.parts or fp.name == "test_deprecation_policy_2313.py":
                    continue
                src = fp.read_text(encoding="utf-8", errors="ignore")
                try:
                    tree = ast.parse(src, filename=str(fp))
                except SyntaxError:
                    continue
                for node in ast.walk(tree):
                    if isinstance(node, ast.Call):
                        func = node.func
                        attr = (
                            func.attr
                            if isinstance(func, ast.Attribute)
                            else (func.id if isinstance(func, ast.Name) else "")
                        )
                        if attr in DEPRECATED_CALLS:
                            hits.append(f"{fp.relative_to(REPO_ROOT)}:{node.lineno}: {attr}()")
                    elif isinstance(node, ast.ImportFrom) and node.module in DEPRECATED_MODULES:
                        hits.append(f"{fp.relative_to(REPO_ROOT)}:{node.lineno}: from {node.module}")
                    elif isinstance(node, ast.Import):
                        for alias in node.names:
                            if alias.name.split(".")[0] in DEPRECATED_MODULES:
                                hits.append(f"{fp.relative_to(REPO_ROOT)}:{node.lineno}: import {alias.name}")

        self.assertEqual(hits, [], f"Deprecated calls/imports detected: {hits}")

    def test_fixed_modules_contain_timezone_aware_utc_and_zero_deprecation_warnings(self) -> None:
        fixed_files = (
            "routes/tracker.py",
            "utils/error_reference_service.py",
            "utils/interview_session_service.py",
            "utils/notification_preferences_manager.py",
            "utils/analysis_feedback_service.py",
        )
        for rel_path in fixed_files:
            content = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
            self.assertNotIn("utcnow(", content, f"{rel_path} still calls deprecated utcnow()")
            self.assertIn("timezone.utc", content, f"{rel_path} should use timezone-aware UTC now()")

        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            self.assertRegex(stamp, r"^\d{8}T\d{6}Z$")
            import utils.logger_config  # noqa: F401
            import utils.response_optimizer  # noqa: F401
            import utils.backup_restoration  # noqa: F401
            import utils.backup_retention  # noqa: F401

    def test_ci_workflow_runs_pytest_and_deprecation_policy_gate(self) -> None:
        ci_yml = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("pytest -v", ci_yml)
        self.assertIn("tests/test_deprecation_policy_2313.py", ci_yml)


if __name__ == "__main__":
    unittest.main()
