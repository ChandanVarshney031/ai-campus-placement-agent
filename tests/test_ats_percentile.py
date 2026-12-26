"""
Tests for Issue #985: Opt-In Anonymized College, Branch & Year ATS Score Percentiles.
Covers grouping, minimum group size threshold (20), opt-out contribution removal,
zero individual data exposure, and settings/dashboard wiring.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path

from utils.ats_percentile_service import (
    MIN_GROUP_SIZE,
    WHAT_IS_SHARED_EXPLANATION,
    get_anonymized_bucket_percentile,
    get_student_ats_percentile_opt_in,
    set_student_ats_percentile_opt_in,
    sync_latest_ats_contribution_if_opted_in,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_HAS_FLASK = (
    importlib.util.find_spec("flask") is not None
    and importlib.util.find_spec("dotenv") is not None
)


class TestAtsPercentile985(unittest.TestCase):
    def test_grouping_and_minimum_group_size_threshold_and_zero_individual_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "ats_pct.db")

            # Seed 19 opted-in students in College Alpha / CSE / 2026
            for i in range(19):
                set_student_ats_percentile_opt_in(
                    student_id=f"stu_alpha_{i}",
                    opted_in=True,
                    college="Alpha Institute of Tech",
                    branch="Computer Science" if i % 2 == 0 else "CSE",
                    grad_year=2026,
                    latest_ats_score=50 + (i * 2),  # 50..86
                    db_path=db_path,
                )

            # Seed students in DIFFERENT college, branch, or year buckets -> must NOT count toward Alpha/CSE/2026
            set_student_ats_percentile_opt_in(
                student_id="stu_beta_1",
                opted_in=True,
                college="Beta Engineering College",
                branch="CSE",
                grad_year=2026,
                latest_ats_score=90,
                db_path=db_path,
            )
            set_student_ats_percentile_opt_in(
                student_id="stu_alpha_mech",
                opted_in=True,
                college="Alpha Institute of Tech",
                branch="MECH",
                grad_year=2026,
                latest_ats_score=72,
                db_path=db_path,
            )
            set_student_ats_percentile_opt_in(
                student_id="stu_alpha_2027",
                opted_in=True,
                college="Alpha Institute of Tech",
                branch="CSE",
                grad_year=2027,
                latest_ats_score=74,
                db_path=db_path,
            )

            # 19 < MIN_GROUP_SIZE (20) -> percentile MUST be suppressed
            below = get_anonymized_bucket_percentile(
                ats_score=62,
                college="Alpha Institute of Tech",
                branch="CSE",
                grad_year=2026,
                db_path=db_path,
            )
            self.assertEqual(below["min_group_size"], MIN_GROUP_SIZE)
            self.assertEqual(below["group_size"], 19)
            self.assertFalse(below["eligible_to_display"])
            self.assertEqual(below["reason"], "below_minimum_group_size")
            self.assertIsNone(below["percentile"])
            self.assertIsNone(below["median_score"])
            self.assertIsNone(below["typical_range"])

            # Add the 20th opted-in student -> percentile appears
            set_student_ats_percentile_opt_in(
                student_id="stu_alpha_19",
                opted_in=True,
                college="Alpha Institute of Tech",
                branch="CSE",
                grad_year=2026,
                latest_ats_score=88,
                db_path=db_path,
            )

            at_min = get_anonymized_bucket_percentile(
                ats_score=62,
                college="Alpha Institute of Tech",
                branch="CSE",
                grad_year=2026,
                db_path=db_path,
            )
            self.assertTrue(at_min["eligible_to_display"])
            self.assertEqual(at_min["group_size"], 20)
            self.assertIsNotNone(at_min["percentile"])
            self.assertGreater(at_min["percentile"], 1)
            self.assertLess(at_min["percentile"], 99)
            self.assertIsNotNone(at_min["median_score"])
            self.assertIsNotNone(at_min["typical_range"])

            # No individual scores, names, or student IDs exposed in response
            for forbidden_key in ("scores", "individual_scores", "students", "handles", "student_ids"):
                self.assertNotIn(forbidden_key, at_min)
            self.assertNotIn("stu_alpha_0", str(at_min))

            # Inspect stored DB columns -> zero names, emails, or raw student_ids stored in contributions table
            conn = sqlite3.connect(db_path)
            cols = {row[1] for row in conn.execute("PRAGMA table_info(ats_anonymized_score_contributions)").fetchall()}
            raw_rows = conn.execute("SELECT * FROM ats_anonymized_score_contributions").fetchall()
            conn.close()
            self.assertEqual(
                cols,
                {"student_key_hash", "college_bucket", "branch_bucket", "year_bucket", "ats_score", "updated_at"},
            )
            for row in raw_rows:
                self.assertNotIn("stu_alpha_", str(row[0]))

    def test_opt_in_default_false_and_opt_out_deletes_contribution(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "ats_optout.db")

            # Opt-in defaults to False; syncing does nothing until opted in
            self.assertFalse(get_student_ats_percentile_opt_in("stu_default", db_path=db_path))
            self.assertFalse(
                sync_latest_ats_contribution_if_opted_in(
                    student_id="stu_default",
                    ats_score=62,
                    college="Alpha College",
                    branch="IT",
                    grad_year=2026,
                    db_path=db_path,
                )
            )

            # Seed 20 students in (Alpha College, IT, 2026)
            for i in range(20):
                set_student_ats_percentile_opt_in(
                    student_id=f"stu_it_{i}",
                    opted_in=True,
                    college="Alpha College",
                    branch="IT",
                    grad_year=2026,
                    latest_ats_score=60 + i,
                    db_path=db_path,
                )

            before_optout = get_anonymized_bucket_percentile(
                ats_score=70,
                college="Alpha College",
                branch="IT",
                grad_year=2026,
                db_path=db_path,
            )
            self.assertTrue(before_optout["eligible_to_display"])
            self.assertEqual(before_optout["group_size"], 20)

            # Opt out one student -> contribution is immediately deleted and group drops to 19
            out_res = set_student_ats_percentile_opt_in(
                student_id="stu_it_0",
                opted_in=False,
                db_path=db_path,
            )
            self.assertFalse(out_res["opted_in"])
            self.assertTrue(out_res["contribution_removed"])
            self.assertFalse(get_student_ats_percentile_opt_in("stu_it_0", db_path=db_path))

            after_optout = get_anonymized_bucket_percentile(
                ats_score=70,
                college="Alpha College",
                branch="IT",
                grad_year=2026,
                db_path=db_path,
            )
            self.assertEqual(after_optout["group_size"], 19)
            self.assertFalse(after_optout["eligible_to_display"])
            self.assertIsNone(after_optout["percentile"])

    def test_settings_explanation_and_dashboard_ui_wiring(self):
        self.assertTrue(WHAT_IS_SHARED_EXPLANATION["summary"])
        self.assertGreaterEqual(len(WHAT_IS_SHARED_EXPLANATION["shared_fields"]), 3)
        self.assertGreaterEqual(len(WHAT_IS_SHARED_EXPLANATION["never_shared"]), 3)

        settings_tpl = (REPO_ROOT / "templates" / "notification_settings.html").read_text(encoding="utf-8")
        self.assertIn("ats_percentile_opt_in", settings_tpl)
        self.assertIn("atsPercentileSharingExplanation", settings_tpl)

        dashboard_tpl = (REPO_ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("atsPeerPercentileCard", dashboard_tpl)
        self.assertIn("/notification-settings#atsPercentileOptInSection", dashboard_tpl)

    @unittest.skipUnless(_HAS_FLASK, "Flask app dependencies not installed")
    def test_flask_endpoints_expose_no_individual_data(self):
        import config
        from routes import create_app

        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "flask_pct.db")
            orig_db = config.Config.DATABASE_PATH
            config.Config.DATABASE_PATH = db_path
            try:
                app = create_app()
                app.config["TESTING"] = True
                app.config["WTF_CSRF_ENABLED"] = False
                with app.test_client() as client:
                    with client.session_transaction() as sess:
                        sess["user_id"] = "stu_api_1"
                    r_post = client.post(
                        "/api/settings/ats-percentile",
                        json={"opted_in": True, "college": "TestU", "branch": "CSE", "grad_year": 2026, "ats_score": 62},
                    )
                    self.assertEqual(r_post.status_code, 200)
                    r_get = client.get("/api/ats-percentile?college=TestU&branch=CSE&grad_year=2026&ats_score=62")
                    self.assertEqual(r_get.status_code, 200)
                    summary = r_get.get_json()["summary"]
                    self.assertFalse(summary["eligible_to_display"])
                    self.assertNotIn("stu_api_1", str(r_get.get_json()))
            finally:
                config.Config.DATABASE_PATH = orig_db


if __name__ == "__main__":
    unittest.main()
