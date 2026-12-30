"""Tests for scripts/new_blueprint.py scaffold generator and generated tests (#3403)."""

from __future__ import annotations

import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts import new_blueprint as nb

REPO_ROOT = Path(__file__).resolve().parents[1]
HAS_NODE = shutil.which("node") is not None


class TestNewBlueprintScaffold3403(unittest.TestCase):
    """Verify scaffolding files, safe defaults, registration, and immediate test pass."""

    def _make_temp_repo(self, tmpdir: str) -> Path:
        root = Path(tmpdir)
        (root / "routes").mkdir()
        (root / "utils").mkdir()
        (root / "templates").mkdir()
        shutil.copy2(REPO_ROOT / "routes" / "__init__.py", root / "routes" / "__init__.py")
        shutil.copy2(REPO_ROOT / "utils" / "tools_registry.py", root / "utils" / "tools_registry.py")
        shutil.copy2(REPO_ROOT / "templates" / "base.html", root / "templates" / "base.html")
        return root

    def test_slug_validation_and_collision_protection(self) -> None:
        with self.assertRaises(nb.ScaffoldError):
            nb.validate_slug("BadSlug")
        with self.assertRaises(nb.ScaffoldError):
            nb.validate_slug("class")

        with tempfile.TemporaryDirectory() as tmpdir:
            root = self._make_temp_repo(tmpdir)
            (root / "blueprints").mkdir()
            (root / "blueprints" / "demo_notes.py").write_text("# existing\n", encoding="utf-8")
            spec = nb.build_spec("demo_notes")
            with self.assertRaises(nb.ScaffoldError) as ctx:
                nb.scaffold_blueprint(spec, root_dir=root)
            self.assertIn("already exist", str(ctx.exception))

    def test_scaffold_creates_all_artifacts_with_safe_defaults_and_passing_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = self._make_temp_repo(tmpdir)
            exit_code = nb.main(
                [
                    "study_sprint_log",
                    "--title",
                    "Study Sprint Log",
                    "--category",
                    "Planning & Habits",
                    "--root",
                    str(root),
                ]
            )
            self.assertEqual(exit_code, 0)

            bp_file = root / "blueprints" / "study_sprint_log.py"
            tpl_file = root / "templates" / "study_sprint_log.html"
            js_file = root / "static" / "js" / "study_sprint_log.js"
            test_file = root / "tests" / "test_study_sprint_log.py"

            for path in (bp_file, tpl_file, js_file, test_file):
                self.assertTrue(path.is_file(), f"Missing generated file: {path}")

            py_compile.compile(str(bp_file), doraise=True)
            py_compile.compile(str(test_file), doraise=True)

            bp_src = bp_file.read_text(encoding="utf-8")
            self.assertIn("_resolve_student_id", bp_src)
            self.assertIn('study_sprint_log_bp = Blueprint("study_sprint_log", __name__)', bp_src)

            tpl_src = tpl_file.read_text(encoding="utf-8")
            self.assertIn('{% extends "base.html" %}', tpl_src)
            self.assertIn('for="study_sprint_logTitleInput"', tpl_src)
            self.assertIn('aria-describedby="study_sprint_logTitleHelp"', tpl_src)
            self.assertNotIn("<script>", tpl_src)

            js_src = js_file.read_text(encoding="utf-8")
            self.assertIn("getCsrfToken", js_src)
            self.assertIn("X-CSRFToken", js_src)
            self.assertIn("escapeHtml", js_src)
            self.assertIn("aria-busy", js_src)

            init_src = (root / "routes" / "__init__.py").read_text(encoding="utf-8")
            self.assertIn("from blueprints.study_sprint_log import study_sprint_log_bp", init_src)
            self.assertIn("app.register_blueprint(study_sprint_log_bp)", init_src)

            reg_src = (root / "utils" / "tools_registry.py").read_text(encoding="utf-8")
            self.assertIn('blueprint="study_sprint_log"', reg_src)

            if HAS_NODE:
                node_check = subprocess.run(
                    ["node", "--check", str(js_file)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(node_check.returncode, 0, node_check.stderr)

            # Run the generated test file immediately in the temp repo context!
            env = dict(os.environ)
            env["PYTHONPATH"] = str(root)
            proc = subprocess.run(
                [sys.executable, "-m", "unittest", "tests.test_study_sprint_log", "-v"],
                cwd=str(root),
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Generated test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )

    def test_contributing_documents_new_blueprint_command(self) -> None:
        doc = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("scripts/new_blueprint.py", doc)
        self.assertIn("python scripts/new_blueprint.py", doc)


if __name__ == "__main__":
    unittest.main()
