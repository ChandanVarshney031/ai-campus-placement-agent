"""Unit & integration tests for Anonymized Role Score Benchmark (#2719)."""

import ast
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

import config
from db.connection import get_db_connection
from utils.role_score_benchmark_service import (
    MIN_BENCHMARK_SAMPLE_SIZE,
    get_role_benchmark_percentile,
    is_student_benchmark_opted_in,
    record_anonymized_score_contribution,
    set_student_benchmark_opt_in,
)

try:
    from app import app
    from utils.database import init_db, save_analysis

    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    app = None
    FLASK_AVAILABLE = False

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestRoleScoreBenchmark2719(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmpdir.name) / "role_benchmark_test.db")
        self._db_patch = patch.object(config, "DATABASE_PATH", self.db_path)
        self._base_patch = patch.object(config, "BASE_DIR", self._tmpdir.name)
        self._db_patch.start()
        self._base_patch.start()

    def tearDown(self):
        self._base_patch.stop()
        self._db_patch.stop()
        self._tmpdir.cleanup()

    def test_percentile_hidden_below_min_sample_size_and_shown_above_threshold(self):
        # Populate 19 contributions (below default 20)
        for idx in range(MIN_BENCHMARK_SAMPLE_SIZE - 1):
            record_anonymized_score_contribution(
                analysis_id=f"an-{idx}",
                student_id=f"stu-{idx}",
                target_role="Backend Engineer",
                score=50 + (idx % 30),
                grad_year=2026,
            )

        below = get_role_benchmark_percentile(
            target_role="Backend Engineer",
            candidate_score=78,
            grad_year=2026,
        )
        self.assertFalse(below["has_sufficient_data"])
        self.assertEqual(below["sample_size"], MIN_BENCHMARK_SAMPLE_SIZE - 1)
        self.assertIsNone(below["percentile"])
        self.assertIsNone(below["top_percent_label"])
        self.assertIn("at least 20", below["message"])

        # Add 20th contribution -> threshold met!
        record_anonymized_score_contribution(
            analysis_id="an-last",
            student_id="stu-last",
            target_role="Backend Engineer",
            score=70,
            grad_year=2026,
        )
        above = get_role_benchmark_percentile(
            target_role="Backend Engineer",
            candidate_score=85,
            grad_year=2026,
        )
        self.assertTrue(above["has_sufficient_data"])
        self.assertEqual(above["sample_size"], MIN_BENCHMARK_SAMPLE_SIZE)
        self.assertIsNotNone(above["percentile"])
        self.assertGreaterEqual(above["percentile"], 80)
        self.assertIn("percentile", above["top_percent_label"])
        self.assertIn("distribution_buckets", above)

        # Different role/year bucket stays independent
        other_year = get_role_benchmark_percentile(
            target_role="Backend Engineer",
            candidate_score=85,
            grad_year=2027,
        )
        self.assertFalse(other_year["has_sufficient_data"])
        self.assertEqual(other_year["sample_size"], 0)

    def test_only_aggregate_scores_stored_no_resume_or_pii_columns(self):
        record_anonymized_score_contribution(
            analysis_id="an-schema-1",
            student_id="alice@campus.edu",
            target_role="Data Analyst",
            score=82,
            grad_year=2026,
        )
        with get_db_connection() as conn:
            cols = {
                row["name"] if isinstance(row, (sqlite3.Row, dict)) else row[1]
                for row in conn.execute("PRAGMA table_info(role_score_entries)").fetchall()
            }
            self.assertEqual(
                cols,
                {
                    "contribution_hash",
                    "owner_hash",
                    "role_key",
                    "role_display",
                    "grad_year",
                    "score",
                    "created_at",
                },
            )
            row = conn.execute("SELECT * FROM role_score_entries").fetchone()
            row_values = " ".join(str(row[k]) for k in row.keys())
            self.assertNotIn("alice@campus.edu", row_values)
            self.assertNotIn("an-schema-1", row_values)

    def test_student_opt_out_prevents_recording_and_deletes_prior_contributions(self):
        # Record 2 scores for student A while opted in
        record_anonymized_score_contribution("an-a1", "stu_a", "SDE", 75, 2026)
        record_anonymized_score_contribution("an-a2", "stu_a", "SDE", 80, 2026)
        # Plus 1 score for student B
        record_anonymized_score_contribution("an-b1", "stu_b", "SDE", 68, 2026)

        self.assertEqual(
            get_role_benchmark_percentile("SDE", 75, 2026, min_sample_size=2)["sample_size"],
            3,
        )

        # Student A opts out -> their 2 contributions removed immediately
        opt_res = set_student_benchmark_opt_in("stu_a", False)
        self.assertFalse(opt_res["opted_in"])
        self.assertEqual(opt_res["removed_contributions"], 2)
        self.assertFalse(is_student_benchmark_opted_in("stu_a"))

        self.assertEqual(
            get_role_benchmark_percentile("SDE", 75, 2026, min_sample_size=2)["sample_size"],
            1,
        )

        # New analysis by opted-out student A is NOT recorded
        skipped = record_anonymized_score_contribution("an-a3", "stu_a", "SDE", 90, 2026)
        self.assertFalse(skipped["recorded"])
        self.assertTrue(skipped["opted_out"])
        self.assertEqual(
            get_role_benchmark_percentile("SDE", 75, 2026, min_sample_size=2)["sample_size"],
            1,
        )

    def test_privacy_notice_dashboard_and_profile_document_benchmark_and_opt_out(self):
        privacy_html = (REPO_ROOT / "templates" / "privacy.html").read_text(encoding="utf-8")
        p_soup = BeautifulSoup(privacy_html, "html.parser")
        section = p_soup.find(id="role-score-benchmark")
        self.assertIsNotNone(section)
        section_text = section.get_text(" ", strip=True)
        self.assertIn("20", section_text)
        self.assertIn("opt out", section_text.lower())
        self.assertIn("never stored", section_text.lower())

        dash_html = (REPO_ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("roleScoreBenchmarkSection", dash_html)
        self.assertIn("toggleDashboardBenchmarkOptIn", dash_html)
        self.assertIn("/privacy#role-score-benchmark", dash_html)

        prof_html = (REPO_ROOT / "templates" / "profile.html").read_text(encoding="utf-8")
        self.assertIn("profileBenchmarkPrivacyCard", prof_html)
        self.assertIn("toggleProfileBenchmarkOptIn", prof_html)
        self.assertIn("/privacy#role-score-benchmark", prof_html)

        ast.parse((REPO_ROOT / "routes" / "analysis.py").read_text(encoding="utf-8"))
        ast.parse((REPO_ROOT / "routes" / "auth.py").read_text(encoding="utf-8"))

    @unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
    def test_flask_opt_out_and_percentile_api_flow(self):
        with patch.object(config, "DATABASE_PATH", self.db_path), patch.object(config, "BASE_DIR", self._tmpdir.name):
            init_db()
            save_analysis(
                analysis_id="an_flask_bench",
                resume_filename="cv.pdf",
                company_name="Acme",
                job_description="Backend Engineer",
                results_dict={"ats_score": 82, "match_score": 80},
                student_id="default_student",
            )
            app.config["TESTING"] = True
            app.config["ENFORCE_LOGIN_IN_TESTS"] = False
            client = app.test_client()

            r_opt_out = client.post("/api/settings/benchmark-opt-in", json={"opted_in": False})
            self.assertEqual(r_opt_out.status_code, 200)
            self.assertFalse(json.loads(r_opt_out.data)["opted_in"])

            r_pct = client.get("/api/benchmark/role-percentile?role=Backend+Engineer&score=82&year=2026")
            self.assertEqual(r_pct.status_code, 200)
            pct_data = json.loads(r_pct.data)
            self.assertFalse(pct_data["has_sufficient_data"])
            self.assertIsNone(pct_data["percentile"])


if __name__ == "__main__":
    unittest.main()
