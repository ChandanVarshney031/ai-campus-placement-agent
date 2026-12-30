"""Tests for migration ordering, duplicates, gaps, and idempotency checks (#3400)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from db.migrations import Migration
from scripts import check_migrations as cm

REPO_ROOT = Path(__file__).resolve().parent.parent


class MigrationOrderingAndIdempotencyTests(unittest.TestCase):
    """Verify migration sequence audit, next free suggestion, and idempotency execution."""

    def test_duplicate_number_names_conflicts_and_suggests_next_free(self) -> None:
        items = [
            cm.MigrationItem("001_init", "001_init.sql", 1, "sql"),
            cm.MigrationItem("002_alpha", "002_alpha.sql", 2, "sql"),
            cm.MigrationItem("002_beta", "002_beta.sql", 2, "sql"),
        ]
        errors, _, next_free = cm.audit_migration_sequence(items, allow_legacy_duplicates=False)
        self.assertEqual(next_free, "003")
        joined = "\n".join(errors)
        self.assertIn("002_alpha.sql", joined)
        self.assertIn("002_beta.sql", joined)
        self.assertIn("003", joined)

    def test_adding_another_legacy_duplicate_fails_immediately(self) -> None:
        base_items = cm.collect_registry_migrations()
        hijacked = list(base_items) + [
            cm.MigrationItem("023_new_parallel_pr", "db/migrations.py:023_new_parallel_pr", 23, "registry")
        ]
        errors, _, next_free = cm.audit_migration_sequence(hijacked, allow_legacy_duplicates=True)
        joined = "\n".join(errors)
        self.assertTrue(errors)
        self.assertIn("023_new_parallel_pr", joined)
        self.assertIn("023_student_courses", joined)
        self.assertIn(next_free, joined)

    def test_gap_detection_names_neighbors_and_next_free_number(self) -> None:
        items = [
            cm.MigrationItem("001_init", "001_init.sql", 1, "sql"),
            cm.MigrationItem("003_jump", "003_jump.sql", 3, "sql"),
        ]
        errors, _, next_free = cm.audit_migration_sequence(items, allow_legacy_duplicates=False)
        self.assertEqual(next_free, "004")
        joined = "\n".join(errors)
        self.assertIn("002", joined)
        self.assertIn("001_init.sql", joined)
        self.assertIn("003_jump.sql", joined)
        self.assertIn("004", joined)

    def test_out_of_order_detection_in_registry_and_sql_dir(self) -> None:
        reg_items = [
            cm.MigrationItem("001_first", "db/migrations.py:001_first", 1, "registry"),
            cm.MigrationItem("003_third", "db/migrations.py:003_third", 3, "registry"),
            cm.MigrationItem("002_second", "db/migrations.py:002_second", 2, "registry"),
        ]
        errors, _, next_free = cm.audit_migration_sequence(reg_items, allow_legacy_duplicates=False)
        self.assertEqual(next_free, "004")
        joined = "\n".join(errors)
        self.assertIn("Out-of-order", joined)
        self.assertIn("002_second", joined)
        self.assertIn("003_third", joined)

    def test_non_idempotent_sql_migration_fails_execution_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            mig_dir = Path(tmpdir) / "migrations"
            mig_dir.mkdir()
            # Not idempotent: lacks IF NOT EXISTS
            (mig_dir / "001_non_idempotent.sql").write_text(
                "CREATE TABLE unsafe_tbl (id INTEGER PRIMARY KEY);",
                encoding="utf-8",
            )
            report = cm.check_migrations(
                migrations_dir=mig_dir,
                allow_legacy_duplicates=False,
                verify_execution=True,
            )
            self.assertFalse(report.ok)
            self.assertEqual(report.exit_code, 1)
            self.assertIn("not idempotent", "\n".join(report.errors).lower())

    def test_idempotent_sql_directory_passes_empty_and_previous_version_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            mig_dir = root / "migrations"
            mig_dir.mkdir()
            summary = root / "summary.md"

            (mig_dir / "001_users.sql").write_text(
                "CREATE TABLE IF NOT EXISTS users_demo (id INTEGER PRIMARY KEY, email TEXT);",
                encoding="utf-8",
            )
            (mig_dir / "002_seed_role.sql").write_text(
                "CREATE TABLE IF NOT EXISTS roles_demo (name TEXT PRIMARY KEY);\n"
                "INSERT OR IGNORE INTO roles_demo (name) VALUES ('student');",
                encoding="utf-8",
            )
            (mig_dir / "003_audit.sql").write_text(
                "CREATE TABLE IF NOT EXISTS audit_demo (id INTEGER PRIMARY KEY, action TEXT);",
                encoding="utf-8",
            )

            exit_code = cm.main(
                [
                    "--migrations-dir",
                    str(mig_dir),
                    "--summary-file",
                    str(summary),
                ]
            )
            self.assertEqual(exit_code, 0)
            summary_text = summary.read_text(encoding="utf-8")
            self.assertIn("001_users.sql", " ".join(cm.check_migrations(migrations_dir=mig_dir).listed_migrations))
            self.assertIn("`004`", summary_text)
            self.assertIn("Empty DB idempotency:** passed", summary_text)
            self.assertIn("prefix:001_users.sql", summary_text)

    def test_registry_idempotency_fails_on_unsafe_migration_action(self) -> None:
        def _bad_action(cur):
            cur.execute("CREATE TABLE unsafe_reg_tbl (id INT)")

        errs, empty_ok, _ = cm.verify_registry_idempotency(
            [Migration("001_unsafe", "Unsafe DDL", _bad_action)],
            snapshots_dir=None,
        )
        self.assertFalse(empty_ok)
        self.assertTrue(errs)
        self.assertIn("001_unsafe", errs[0])

    def test_repository_migrations_pass_order_and_empty_plus_snapshot_idempotency(self) -> None:
        report = cm.check_migrations(allow_legacy_duplicates=True, verify_execution=True)
        self.assertTrue(report.ok, msg="\n".join(report.errors))
        self.assertTrue(report.empty_db_verified)
        self.assertGreaterEqual(len(report.previous_db_snapshots_checked), 3)
        self.assertGreaterEqual(len(report.listed_migrations), 38)
        self.assertEqual(report.next_free_number, "027")

    def test_ci_and_contributing_document_migration_convention(self) -> None:
        ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("scripts/check_migrations.py", ci_text)

        contributing = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("Migration Numbering, Ordering & Idempotency Convention", contributing)
        self.assertIn("--next-number", contributing)
        self.assertIn("scripts/check_migrations.py", contributing)


if __name__ == "__main__":
    unittest.main()
