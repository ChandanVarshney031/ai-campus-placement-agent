"""Tests for EXPLAIN QUERY PLAN user-scoped query index audit and migration 027 (#3401)."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile
import unittest

from db.migrations import MIGRATIONS, _migration_027_user_scoped_query_indexes, run_migrations
from scripts import audit_query_plans as aqp

REPO_ROOT = Path(__file__).resolve().parent.parent


class UserScopedQueryPlanTests(unittest.TestCase):
    """Verify EXPLAIN QUERY PLAN catches unindexed scans and migration 027 resolves them."""

    def test_main_user_queries_all_use_indexes_on_seeded_db(self) -> None:
        report = aqp.audit_queries(num_users=10, rows_per_user=20, iterations=2)
        self.assertEqual(report.scan_count, 0, msg=str(report.unindexed_findings))
        self.assertEqual(report.indexed_count, len(aqp.MAIN_USER_QUERIES))
        self.assertEqual(report.exit_code, 0)

    def test_unindexed_table_scan_is_reported_with_query_and_table(self) -> None:
        bad_query = aqp.AuditedQuery(
            "unindexed_analyses_filename",
            "analyses",
            "SELECT * FROM analyses WHERE resume_filename = ?",
            ("cv_000001.pdf",),
        )
        report = aqp.audit_queries(
            queries=(bad_query,),
            num_users=5,
            rows_per_user=10,
            iterations=1,
        )
        self.assertEqual(report.scan_count, 1)
        self.assertEqual(report.exit_code, 1)
        finding = report.unindexed_findings[0]
        self.assertEqual(finding.table, "analyses")
        self.assertIn("analyses", finding.scanned_tables)
        self.assertIn("resume_filename", finding.sql)

    def test_migration_027_is_registered_and_idempotent(self) -> None:
        versions = [m.version for m in MIGRATIONS]
        self.assertIn("027_user_scoped_query_indexes", versions)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "mig_027.db"
            applied = run_migrations(str(db_path))
            self.assertEqual(applied, len(MIGRATIONS))
            self.assertEqual(run_migrations(str(db_path)), 0)

            conn = sqlite3.connect(str(db_path))
            try:
                cur = conn.cursor()
                # Re-running migration action directly must be idempotent.
                _migration_027_user_scoped_query_indexes(cur)
                conn.commit()
            finally:
                conn.close()

    def test_ci_runs_query_plan_audit(self) -> None:
        ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("scripts/audit_query_plans.py", ci_text)


if __name__ == "__main__":
    unittest.main()
