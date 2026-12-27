"""
Tests for Test Storage Path Isolation & Project Data Folder Guard (#2940).
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from utils.test_storage_guard import (
    GUARDED_FOLDERS,
    ProjectStorageLeakError,
    apply_temp_storage_paths,
    assert_no_directory_mutations,
    build_isolated_paths,
    capture_directory_snapshot,
    find_directory_mutations,
    seed_session_temp_env,
)


def _dummy_config_module(base: Path) -> types.ModuleType:
    mod = types.ModuleType("dummy_config")
    mod.STORAGE_DIR = base
    mod.UPLOAD_FOLDER = base / "uploads"
    mod.REPORT_FOLDER = base / "reports"
    mod.BACKUP_DIR = base / "backups"
    mod.DATABASE_PATH = base / "placement_agent.db"
    mod.DEV_DATABASE_PATH = base / "placement_agent_dev.db"

    class DummyConfig:
        STORAGE_DIR = str(base)
        UPLOAD_FOLDER = str(base / "uploads")
        REPORT_FOLDER = str(base / "reports")
        BACKUP_FOLDER = str(base / "backups")
        DATABASE_PATH = str(base / "placement_agent.db")
        DEV_DATABASE_PATH = str(base / "placement_agent_dev.db")

    mod.Config = DummyConfig
    return mod


class TestStorageIsolationGuardUnit(unittest.TestCase):
    def test_build_isolated_paths_creates_subdirs_under_temp_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = build_isolated_paths(tmp)
            root = Path(tmp)
            self.assertEqual(paths.root, root)
            self.assertTrue(paths.storage_dir.is_dir())
            self.assertTrue(paths.upload_dir.is_dir())
            self.assertTrue(paths.report_dir.is_dir())
            self.assertTrue(paths.backup_dir.is_dir())
            self.assertTrue(paths.data_dir.is_dir())
            self.assertEqual(paths.db_path.parent, root)
            self.assertIn("db_path", paths.as_dict())

    def test_seed_session_temp_env_preserves_explicit_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"UPLOAD_FOLDER": "/custom/existing/uploads", "DATABASE_PATH": "  "}
            paths = seed_session_temp_env(tmp, environ=env)
            self.assertEqual(env["UPLOAD_FOLDER"], "/custom/existing/uploads")
            self.assertEqual(env["DATABASE_PATH"], str(paths.db_path))
            self.assertEqual(env["REPORT_FOLDER"], str(paths.report_dir))
            self.assertEqual(env["BACKUP_DIR"], str(paths.backup_dir))

    def test_apply_temp_storage_paths_overrides_and_restores_all_targets(self):
        with tempfile.TemporaryDirectory() as prod_tmp, tempfile.TemporaryDirectory() as test_tmp:
            prod_root = Path(prod_tmp)
            cfg = _dummy_config_module(prod_root)
            fake_app = types.SimpleNamespace(
                config={
                    "UPLOAD_FOLDER": str(prod_root / "uploads"),
                    "REPORT_FOLDER": str(prod_root / "reports"),
                    "DATABASE_PATH": str(prod_root / "placement_agent.db"),
                }
            )
            env: dict[str, str] = {"UPLOAD_FOLDER": str(prod_root / "uploads")}

            counters_mod = types.ModuleType("utils.anonymous_usage_counters")
            original_counters = prod_root / "data" / "usage_counters.json"
            counters_mod.DEFAULT_COUNTERS_PATH = original_counters
            prev_mod = sys.modules.get("utils.anonymous_usage_counters")
            sys.modules["utils.anonymous_usage_counters"] = counters_mod
            try:
                with apply_temp_storage_paths(
                    test_tmp,
                    config_module=cfg,
                    app=fake_app,
                    environ=env,
                ) as isolated:
                    self.assertEqual(cfg.UPLOAD_FOLDER, isolated.upload_dir)
                    self.assertEqual(cfg.REPORT_FOLDER, isolated.report_dir)
                    self.assertEqual(cfg.BACKUP_DIR, isolated.backup_dir)
                    self.assertEqual(cfg.STORAGE_DIR, isolated.storage_dir)
                    self.assertEqual(cfg.DATABASE_PATH, str(isolated.db_path))
                    self.assertEqual(cfg.DEV_DATABASE_PATH, str(isolated.dev_db_path))
                    self.assertEqual(cfg.Config.UPLOAD_FOLDER, str(isolated.upload_dir))
                    self.assertEqual(cfg.Config.REPORT_FOLDER, str(isolated.report_dir))
                    self.assertEqual(cfg.Config.BACKUP_FOLDER, str(isolated.backup_dir))
                    self.assertEqual(cfg.Config.DATABASE_PATH, str(isolated.db_path))
                    self.assertEqual(fake_app.config["UPLOAD_FOLDER"], str(isolated.upload_dir))
                    self.assertEqual(fake_app.config["REPORT_FOLDER"], str(isolated.report_dir))
                    self.assertEqual(fake_app.config["DATABASE_PATH"], str(isolated.db_path))
                    self.assertEqual(env["UPLOAD_FOLDER"], str(isolated.upload_dir))
                    self.assertEqual(
                        counters_mod.DEFAULT_COUNTERS_PATH,
                        isolated.data_dir / "usage_counters.json",
                    )

                # All attributes and app/env entries restored on exit
                self.assertEqual(cfg.UPLOAD_FOLDER, prod_root / "uploads")
                self.assertEqual(cfg.Config.BACKUP_FOLDER, str(prod_root / "backups"))
                self.assertEqual(fake_app.config["UPLOAD_FOLDER"], str(prod_root / "uploads"))
                self.assertEqual(env["UPLOAD_FOLDER"], str(prod_root / "uploads"))
                self.assertNotIn("BACKUP_DIR", env)
                self.assertEqual(counters_mod.DEFAULT_COUNTERS_PATH, original_counters)
            finally:
                if prev_mod is None:
                    sys.modules.pop("utils.anonymous_usage_counters", None)
                else:
                    sys.modules["utils.anonymous_usage_counters"] = prev_mod

    def test_snapshot_guard_allows_unchanged_and_preexisting_files(self):
        with tempfile.TemporaryDirectory() as proj_tmp:
            root = Path(proj_tmp)
            for folder in GUARDED_FOLDERS:
                (root / folder).mkdir(parents=True, exist_ok=True)
            preexisting = root / "data" / "companies.json"
            preexisting.write_text('{"companies": []}', encoding="utf-8")

            before = capture_directory_snapshot(root)
            # Read-only access should leave snapshot clean
            _ = preexisting.read_text(encoding="utf-8")
            assert_no_directory_mutations(root, before)

    def test_snapshot_guard_fails_on_added_file_in_each_guarded_folder(self):
        for folder in GUARDED_FOLDERS:
            with self.subTest(folder=folder):
                with tempfile.TemporaryDirectory() as proj_tmp:
                    root = Path(proj_tmp)
                    before = capture_directory_snapshot(root)

                    leaked = root / folder / "leaked_artifact.txt"
                    leaked.parent.mkdir(parents=True, exist_ok=True)
                    leaked.write_text("leaked test output", encoding="utf-8")

                    mutations = find_directory_mutations(root, before)
                    self.assertEqual(mutations["added"], [f"{folder}/leaked_artifact.txt"])
                    self.assertEqual(mutations["modified"], [])

                    with self.assertRaises(ProjectStorageLeakError) as ctx:
                        assert_no_directory_mutations(root, before)
                    self.assertIn(f"{folder}/leaked_artifact.txt", str(ctx.exception))

    def test_snapshot_guard_fails_on_modified_existing_file(self):
        with tempfile.TemporaryDirectory() as proj_tmp:
            root = Path(proj_tmp)
            data_dir = root / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            tracked = data_dir / "usage_counters.json"
            tracked.write_text('{"count": 1}', encoding="utf-8")

            before = capture_directory_snapshot(root)
            tracked.write_text('{"count": 99}', encoding="utf-8")
            # Bump mtime explicitly so fast filesystems still register mutation
            prev_size, prev_mtime_ns = before["data/usage_counters.json"]
            os.utime(tracked, ns=(prev_mtime_ns + 1_000_000, prev_mtime_ns + 1_000_000))

            mutations = find_directory_mutations(root, before)
            self.assertEqual(mutations["added"], [])
            self.assertEqual(mutations["modified"], ["data/usage_counters.json"])
            with self.assertRaises(ProjectStorageLeakError):
                assert_no_directory_mutations(root, before)

    def test_real_config_module_isolation_does_not_mutate_repo_folders(self):
        import config

        before = capture_directory_snapshot(PROJECT_ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            with apply_temp_storage_paths(tmp, config_module=config) as paths:
                self.assertEqual(Path(config.UPLOAD_FOLDER), paths.upload_dir)
                self.assertEqual(Path(config.REPORT_FOLDER), paths.report_dir)
                self.assertEqual(Path(config.BACKUP_DIR), paths.backup_dir)
                self.assertEqual(Path(config.DATABASE_PATH), paths.db_path)
                (Path(config.UPLOAD_FOLDER) / "resume.pdf").write_bytes(b"%PDF-1.4")
                (Path(config.REPORT_FOLDER) / "report.txt").write_text("ok", encoding="utf-8")
        assert_no_directory_mutations(PROJECT_ROOT, before)


class TestConftestAndMigratedTestsContract(unittest.TestCase):
    def test_conftest_declares_autouse_storage_and_session_guard_fixtures(self):
        conftest_path = PROJECT_ROOT / "tests" / "conftest.py"
        source = conftest_path.read_text(encoding="utf-8")
        tree = ast.parse(source)

        func_names = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        self.assertIn("isolated_storage_paths", func_names)
        self.assertIn("guard_project_data_folders", func_names)
        self.assertIn("seed_session_temp_env", source)
        self.assertIn("assert_no_directory_mutations", source)
        self.assertIn("pytest.fail", source)

    def test_migrated_tests_use_isolated_storage_paths_fixture(self):
        migrated = (
            "tests/test_recently_viewed_jobs.py",
            "tests/test_allowed_email_domains.py",
            "tests/test_interview_draft_autosave.py",
            "tests/test_next_action_rules.py",
            "tests/test_saved_interview_questions.py",
            "tests/test_tailored_cover_letter.py",
            "tests/test_privacy_protection.py",
        )
        for rel_path in migrated:
            with self.subTest(file=rel_path):
                src = (PROJECT_ROOT / rel_path).read_text(encoding="utf-8")
                self.assertIn("isolated_storage_paths", src)
                self.assertNotIn('patch.object(config, "DATABASE_PATH"', src)
                self.assertNotIn('monkeypatch.setattr(config, "DATABASE_PATH"', src)

    def test_contributing_md_documents_storage_isolation_and_guard(self):
        doc = (PROJECT_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("isolated_storage_paths", doc)
        self.assertIn("guard_project_data_folders", doc)
        self.assertIn("utils/test_storage_guard.py", doc)
        self.assertIn("data/", doc)
        self.assertIn("uploads/", doc)
        self.assertIn("reports/", doc)


if __name__ == "__main__":
    unittest.main()
