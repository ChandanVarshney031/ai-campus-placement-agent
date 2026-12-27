"""Tests for threshold suppression, granularity rounding, and admin-only raw counters (#2942)."""

import importlib.util
import os
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Lightweight fallback stubs when running core unit tests without optional runtime deps installed.
if "dotenv" not in sys.modules and importlib.util.find_spec("dotenv") is None:
    dotenv_stub = types.ModuleType("dotenv")
    dotenv_stub.load_dotenv = lambda *args, **kwargs: False
    sys.modules["dotenv"] = dotenv_stub

HAS_FLASK = (
    importlib.util.find_spec("flask") is not None
    and importlib.util.find_spec("dotenv") is not None
)

from utils.batch_analytics_service import (  # noqa: E402
    BatchAnalyticsService,
    init_batch_analytics_table,
)
from utils.ctc_benchmarks_service import (  # noqa: E402
    list_aggregated_ctc_benchmarks,
    submit_anonymous_ctc_report,
)
from utils.feature_usage_service import (  # noqa: E402
    get_privacy_safe_feature_counters,
    record_feature_usage,
)
from utils.privacy_counter_service import (  # noqa: E402
    anonymize_group_counters,
    format_privacy_counter,
    get_counter_granularity,
    get_counter_threshold,
    get_privacy_counter_policy,
)


class TestPrivacyCountersService2942(unittest.TestCase):
    """Covers below-threshold, exact boundary, rounded values, config overrides, and admin visibility."""

    def test_below_threshold_boundary_and_rounded_values(self):
        # Below threshold (threshold=5, granularity=5)
        for val in (0, 1, 2, 4):
            res = format_privacy_counter(val, threshold=5, granularity=5, is_admin=False)
            self.assertEqual(res["display"], "fewer than 5")
            self.assertIsNone(res["value"])
            self.assertTrue(res["is_suppressed"])
            self.assertNotIn("raw_value", res)

        # Boundary (count == threshold == 5)
        boundary = format_privacy_counter(5, threshold=5, granularity=5, is_admin=False)
        self.assertEqual(boundary["display"], "5")
        self.assertEqual(boundary["value"], 5)
        self.assertFalse(boundary["is_suppressed"])
        self.assertNotIn("raw_value", boundary)

        # Rounded values with granularity=5
        expected_g5 = {
            6: 5,
            7: 5,
            8: 10,
            12: 10,
            13: 15,
            27: 25,
            28: 30,
        }
        for exact, expected_rounded in expected_g5.items():
            res = format_privacy_counter(exact, threshold=5, granularity=5, is_admin=False)
            self.assertEqual(res["value"], expected_rounded, msg=f"exact={exact}")
            self.assertEqual(res["display"], str(expected_rounded))
            self.assertFalse(res["is_suppressed"])
            self.assertNotIn("raw_value", res)

        # Larger threshold + granularity=10 (e.g., threshold=10, granularity=10)
        self.assertEqual(
            format_privacy_counter(9, threshold=10, granularity=10, is_admin=False)["display"],
            "fewer than 10",
        )
        self.assertEqual(
            format_privacy_counter(10, threshold=10, granularity=10, is_admin=False)["value"],
            10,
        )
        self.assertEqual(
            format_privacy_counter(14, threshold=10, granularity=10, is_admin=False)["value"],
            10,
        )
        self.assertEqual(
            format_privacy_counter(15, threshold=10, granularity=10, is_admin=False)["value"],
            20,
        )
        self.assertEqual(
            format_privacy_counter(23, threshold=10, granularity=10, is_admin=False)["value"],
            20,
        )

    def test_raw_values_available_only_to_admins(self):
        small_non_admin = format_privacy_counter(2, threshold=5, granularity=5, is_admin=False)
        small_admin = format_privacy_counter(2, threshold=5, granularity=5, is_admin=True)
        self.assertNotIn("raw_value", small_non_admin)
        self.assertIsNone(small_non_admin["value"])
        self.assertEqual(small_admin["raw_value"], 2)
        self.assertEqual(small_admin["value"], 2)
        self.assertEqual(small_admin["display"], "2")
        self.assertEqual(small_admin["public_display"], "fewer than 5")

        large_non_admin = format_privacy_counter(13, threshold=5, granularity=5, is_admin=False)
        large_admin = format_privacy_counter(13, threshold=5, granularity=5, is_admin=True)
        self.assertEqual(large_non_admin["value"], 15)
        self.assertNotIn("raw_value", large_non_admin)
        self.assertEqual(large_admin["raw_value"], 13)
        self.assertEqual(large_admin["rounded_value"], 15)
        self.assertEqual(large_admin["public_display"], "15")

        group = anonymize_group_counters(
            {"CollegeA": 2, "CollegeB": 5, "CollegeC": 13},
            threshold=5,
            granularity=5,
            is_admin=False,
        )
        self.assertEqual(group["CollegeA"]["display"], "fewer than 5")
        self.assertEqual(group["CollegeB"]["value"], 5)
        self.assertEqual(group["CollegeC"]["value"], 15)

    def test_configurable_threshold_granularity_and_policy(self):
        with patch.dict(
            os.environ,
            {"PRIVACY_COUNTER_THRESHOLD": "10", "PRIVACY_COUNTER_GRANULARITY": "10"},
        ):
            self.assertEqual(get_counter_threshold(), 10)
            self.assertEqual(get_counter_granularity(), 10)
            policy = get_privacy_counter_policy()
            self.assertEqual(policy["threshold"], 10)
            self.assertEqual(policy["granularity"], 10)
            self.assertEqual(policy["below_threshold_label"], "fewer than 10")
            self.assertTrue(policy["admin_only_raw"])

        with self.assertRaises(ValueError):
            get_counter_threshold(0)
        with self.assertRaises(ValueError):
            get_counter_granularity(-2)

    def test_ctc_benchmarks_and_feature_and_batch_integration(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # 1. CTC Benchmarks company group counters
            ctc_db = str(Path(tmpdir) / "ctc_2942.db")
            # Small company (<3 reports AND <5 counter threshold)
            submit_anonymous_ctc_report(
                {"company": "TinyStartup", "role": "SDE-1", "year": 2026, "fixed_lpa": 12.0, "variable_lpa": 1.0},
                db_path=ctc_db,
            )
            submit_anonymous_ctc_report(
                {"company": "TinyStartup", "role": "SDE-1", "year": 2026, "fixed_lpa": 13.0, "variable_lpa": 1.0},
                db_path=ctc_db,
            )
            # Larger company (12 approved reports -> rounded to 10 with granularity=5)
            for i in range(12):
                submit_anonymous_ctc_report(
                    {
                        "company": "LargeCorp",
                        "role": "SWE",
                        "year": 2026,
                        "fixed_lpa": 15.0 + (i % 3),
                        "variable_lpa": 1.0,
                    },
                    db_path=ctc_db,
                )

            pub_summary = list_aggregated_ctc_benchmarks(
                is_admin=False,
                apply_privacy_counters=True,
                counter_threshold=5,
                counter_granularity=5,
                db_path=ctc_db,
            )
            self.assertEqual(pub_summary["pending_buckets"][0]["report_count_display"], "fewer than 5")
            self.assertIsNone(pub_summary["pending_buckets"][0]["report_count"])
            self.assertIsNone(pub_summary["pending_buckets"][0]["reports_needed"])
            self.assertEqual(pub_summary["benchmarks"][0]["report_count"], 10)
            self.assertEqual(pub_summary["benchmarks"][0]["report_count_display"], "10")
            self.assertNotIn("report_count_raw", pub_summary["benchmarks"][0])

            adm_summary = list_aggregated_ctc_benchmarks(
                is_admin=True,
                apply_privacy_counters=True,
                counter_threshold=5,
                counter_granularity=5,
                db_path=ctc_db,
            )
            self.assertEqual(adm_summary["pending_buckets"][0]["report_count_raw"], 2)
            self.assertEqual(adm_summary["benchmarks"][0]["report_count_raw"], 12)

            # 2. Daily feature usage counters
            usage_db = str(Path(tmpdir) / "usage_2942.db")
            for _ in range(3):
                record_feature_usage("analysis_run", usage_date="2026-12-10", db_path=usage_db)
            for _ in range(13):
                record_feature_usage("aptitude_started", usage_date="2026-12-10", db_path=usage_db)

            non_admin_usage = get_privacy_safe_feature_counters(
                days=30,
                end_date="2026-12-10",
                threshold=5,
                granularity=5,
                is_admin=False,
                db_path=usage_db,
            )
            self.assertEqual(non_admin_usage["features"]["analysis_run"]["display"], "fewer than 5")
            self.assertEqual(non_admin_usage["features"]["aptitude_started"]["value"], 15)
            self.assertEqual(non_admin_usage["total_events"]["value"], 15)  # 3 + 13 = 16 -> rounds to 15

            admin_usage = get_privacy_safe_feature_counters(
                days=30,
                end_date="2026-12-10",
                threshold=5,
                granularity=5,
                is_admin=True,
                db_path=usage_db,
            )
            self.assertEqual(admin_usage["features"]["analysis_run"]["raw_value"], 3)
            self.assertEqual(admin_usage["features"]["aptitude_started"]["raw_value"], 13)
            self.assertEqual(admin_usage["total_events"]["raw_value"], 16)

            # 3. Batch analytics small-group suppression vs admin raw metrics
            batch_db = str(Path(tmpdir) / "batch_2942.db")

            def _open_batch_conn():
                c = sqlite3.connect(batch_db)
                c.row_factory = sqlite3.Row
                return c

            with patch("utils.batch_analytics_service._get_db_connection", side_effect=_open_batch_conn):
                init_batch_analytics_table()
                for idx in range(3):
                    BatchAnalyticsService.enroll_student_profile(
                        f"s_{idx}", 2026, "ECE", 8.1, "placed"
                    )
                pub_batch = BatchAnalyticsService.get_batch_metrics(
                    graduation_year=2026,
                    department="ECE",
                    is_admin=False,
                    counter_threshold=5,
                    counter_granularity=5,
                )
                adm_batch = BatchAnalyticsService.get_batch_metrics(
                    graduation_year=2026,
                    department="ECE",
                    is_admin=True,
                    counter_threshold=5,
                    counter_granularity=5,
                )
            self.assertEqual(pub_batch["total_students"], "fewer than 5")
            self.assertEqual(pub_batch["department_breakdown"]["ECE"], "fewer than 5")
            self.assertEqual(adm_batch["total_students"], 3)
            self.assertEqual(adm_batch["department_breakdown"]["ECE"], 3)

    @unittest.skipUnless(HAS_FLASK, "Flask not installed in current Python environment")
    def test_group_counters_endpoint_enforces_admin_only_raw_access(self):
        import config
        from app import create_app

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "api_2942.db")
            app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False, "DATABASE_PATH": db_path})
            admin_key = getattr(config, "ADMIN_SECRET_KEY", "admin-default-secret-key-2026")

            with app.test_client() as client:
                pub_res = client.get("/api/analytics/group-counters")
                self.assertEqual(pub_res.status_code, 200)
                pub_data = pub_res.get_json()
                self.assertFalse(pub_data["is_admin"])
                self.assertNotIn("raw_value", pub_data["total_feature_events"])

                adm_res = client.get(
                    "/api/analytics/group-counters",
                    headers={"X-Admin-Key": admin_key},
                )
                self.assertEqual(adm_res.status_code, 200)
                adm_data = adm_res.get_json()
                self.assertTrue(adm_data["is_admin"])
                self.assertIn("raw_value", adm_data["total_feature_events"])


if __name__ == "__main__":
    unittest.main()
