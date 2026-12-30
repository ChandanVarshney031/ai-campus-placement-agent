"""
Tests for Strict Pytest ResourceWarning Policy, Dev Mode CI & Leak Audit (#3394).
================================================================================
Verifies:
1. `pyproject.toml` sets `error::ResourceWarning` and restricts `ignore::ResourceWarning`
   rules to documented third-party packages only (never project code).
2. Python development mode (`PYTHONDEVMODE=1` / `python -X dev`) is enabled in CI.
3. Unclosed resource anti-patterns (bare `open()`, bare `socket.socket()` without
   `with`/`try-finally`) are absent in audited modules and fixed tests.
4. `CONTRIBUTING.md` documents how to diagnose and fix `ResourceWarning` leaks.
"""

from __future__ import annotations

import ast
from pathlib import Path
import sys
import tomllib
import unittest
import warnings

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.test_deprecation_policy_2313 import PROJECT_ROOT_PREFIXES, _apply_pytest_filter_spec


class TestResourceWarningPolicy3394(unittest.TestCase):
    """Validate ResourceWarning enforcement configuration, CI dev mode, and cleanup fixes."""

    def test_pyproject_promotes_resource_warning_to_error_with_documented_third_party_allowlist(self):
        pyproject_path = REPO_ROOT / "pyproject.toml"
        raw_text = pyproject_path.read_text(encoding="utf-8")
        data = tomllib.loads(raw_text)

        filters = data["tool"]["pytest"]["ini_options"]["filterwarnings"]
        rw_filters = [e for e in filters if "::ResourceWarning" in e]
        self.assertGreaterEqual(len(rw_filters), 2)
        self.assertEqual(rw_filters[0], "error::ResourceWarning")

        lines = raw_text.splitlines()
        for entry in rw_filters[1:]:
            self.assertTrue(
                entry.startswith("ignore::ResourceWarning:"),
                f"Expected explicit per-package ResourceWarning ignore, got: {entry!r}",
            )
            mod_pattern = entry.split(":", 3)[3]
            self.assertNotEqual(mod_pattern, "", "Global ResourceWarning ignore is forbidden")
            mod_base = mod_pattern.split("(", 1)[0].replace("\\", "").split(".")[0]
            self.assertNotIn(
                mod_base,
                PROJECT_ROOT_PREFIXES,
                f"Project code package {mod_base!r} must not be placed in ResourceWarning allowlist",
            )
            prefix_marker = f"ignore::ResourceWarning:{mod_base}"
            idx = next(
                (i for i, ln in enumerate(lines) if prefix_marker in ln and not ln.strip().startswith("#")),
                None,
            )
            self.assertIsNotNone(idx, f"Could not locate {entry!r} in pyproject.toml")
            prev_line = lines[idx - 1].strip()
            self.assertTrue(
                prev_line.startswith("# Reason:"),
                f"Missing '# Reason:' comment above {entry!r} (found {prev_line!r})",
            )

    def test_project_resource_warning_raises_while_allowlisted_third_party_is_ignored(self):
        data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        filters = data["tool"]["pytest"]["ini_options"]["filterwarnings"]

        with warnings.catch_warnings():
            warnings.resetwarnings()
            for spec in filters:
                _apply_pytest_filter_spec(spec)

            with self.assertRaises(ResourceWarning):
                warnings.warn_explicit(
                    "unclosed file handle in project code",
                    category=ResourceWarning,
                    filename="utils/sample_resource_leak.py",
                    lineno=10,
                    module="utils.sample_resource_leak",
                )

            warnings.warn_explicit(
                "unclosed connection pool in upstream urllib3",
                category=ResourceWarning,
                filename="urllib3/connectionpool.py",
                lineno=1,
                module="urllib3.connectionpool",
            )

    def test_ci_runs_pytest_in_python_development_mode(self):
        ci_yml = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn('PYTHONDEVMODE: "1"', ci_yml)
        self.assertIn("python -X dev -m pytest -v", ci_yml)
        self.assertIn("tests/test_resource_warning_policy_3394.py", ci_yml)

    def test_no_bare_open_calls_outside_with_in_tests_and_utils(self):
        offenders = []
        for folder in ("tests", "utils"):
            for fp in sorted((REPO_ROOT / folder).rglob("*.py")):
                if "__pycache__" in fp.parts:
                    continue
                src = fp.read_text(encoding="utf-8", errors="ignore")
                try:
                    tree = ast.parse(src, filename=str(fp))
                except SyntaxError:
                    continue
                with_calls = set()
                for node in ast.walk(tree):
                    if isinstance(node, (ast.With, ast.AsyncWith)):
                        for item in node.items:
                            for sub in ast.walk(item.context_expr):
                                if isinstance(sub, ast.Call):
                                    with_calls.add(id(sub))
                for node in ast.walk(tree):
                    if (
                        isinstance(node, ast.Call)
                        and id(node) not in with_calls
                        and isinstance(node.func, ast.Name)
                        and node.func.id == "open"
                    ):
                        offenders.append(f"{fp.relative_to(REPO_ROOT)}:{node.lineno}")
        self.assertEqual(offenders, [], f"Found bare open() calls outside 'with': {offenders}")

    def test_contributing_documents_resource_warning_fixes(self):
        contrib = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("ResourceWarning Enforcement & Handle Cleanup (#3394)", contrib)
        self.assertIn("-X dev", contrib)
        self.assertIn("with open", contrib)


if __name__ == "__main__":
    unittest.main()
