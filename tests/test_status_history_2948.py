"""Tests for Issue #2948: Status check history, retention pruning, 24h/7d uptime & unknown gaps."""

import importlib.util
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from utils.status_history_service import (
    get_service_window_summary,
    get_status_history_overview,
    prune_old_status_checks,
    record_status_checks,
    record_system_status_snapshot,
)

JINJA2_AVAILABLE = importlib.util.find_spec("jinja2") is not None


class TestStatusHistoryAndUptime2948(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmpdir.name) / "test_status_history.db")
        self.now_ts = 1_780_000_000.0  # Fixed UTC reference clock

    def tearDown(self):
        self._tmpdir.cleanup()

    def test_stores_checks_with_timestamps_and_prunes_beyond_retention(self):
        # Record old snapshot 20 days ago and recent snapshot 2 hours ago
        old_ts = self.now_ts - (20 * 86400)
        recent_ts = self.now_ts - (2 * 3600)

        record_system_status_snapshot(
            {
                "status": "operational",
                "response_time_ms": 12.5,
                "services": {
                    "application": {"status": "operational"},
                    "database": {"status": "operational", "latency_ms": 1.2},
                    "ai_integration": {"status": "operational"},
                },
            },
            checked_at=old_ts,
            retention_days=14,
            db_path=self.db_path,
        )
        record_status_checks(
            [{"service_key": "overall", "status": "unavailable"}],
            checked_at=recent_ts,
            prune=False,
            db_path=self.db_path,
        )

        # Old check exists before explicit pruning if recorded earlier; verify explicit prune removes >14d rows
        pruned = prune_old_status_checks(
            retention_days=14,
            now_ts=self.now_ts,
            db_path=self.db_path,
        )
        self.assertEqual(pruned, 4)

        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT service_key, status, checked_at, checked_at_ts FROM service_status_checks"
            ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "overall")
        self.assertEqual(rows[0][1], "unavailable")
        self.assertTrue(rows[0][2].endswith("+00:00"))
        self.assertAlmostEqual(rows[0][3], recent_ts)

        # Recording a newer check with prune=True prunes stale entries automatically
        record_status_checks(
            [{"service_key": "database", "status": "operational"}],
            checked_at=recent_ts - (16 * 86400),
            prune=False,
            db_path=self.db_path,
        )
        record_status_checks(
            [{"service_key": "database", "status": "operational"}],
            checked_at=self.now_ts,
            retention_days=14,
            prune=True,
            db_path=self.db_path,
        )
        with sqlite3.connect(self.db_path) as conn:
            db_rows = conn.execute(
                "SELECT checked_at_ts FROM service_status_checks WHERE service_key = 'database'"
            ).fetchall()
        self.assertEqual(len(db_rows), 1)
        self.assertAlmostEqual(db_rows[0][0], self.now_ts)

    def test_empty_gaps_are_shown_as_unknown_never_healthy(self):
        summary_24h = get_service_window_summary(
            "database",
            window_hours=24,
            bucket_hours=1,
            now_ts=self.now_ts,
            db_path=self.db_path,
        )
        self.assertFalse(summary_24h["has_data"])
        self.assertIsNone(summary_24h["uptime_pct"])
        self.assertEqual(summary_24h["total_checks"], 0)
        self.assertEqual(summary_24h["healthy_checks"], 0)
        self.assertEqual(summary_24h["unknown_buckets"], 24)
        self.assertEqual(summary_24h["known_buckets"], 0)
        self.assertEqual(summary_24h["total_buckets"], 24)
        self.assertTrue(all(slot["status"] == "unknown" for slot in summary_24h["timeline"]))

    def test_uptime_calculation_with_failures_degraded_and_gaps(self):
        # Populate checks in only 4 of the 24 hourly buckets (leaving 20 gap hours as unknown):
        # - 2 checks operational (at -21.5h and -10.5h)
        # - 1 check degraded (at -5.5h)
        # - 1 check unavailable (at -1.5h)
        # Plus checks on day -3 and day -5 in the 7d window (all operational)
        checks_by_offset_hours = [
            (21.5, "operational"),
            (10.5, "operational"),
            (5.5, "degraded"),
            (1.5, "unavailable"),
            (72.5, "operational"),   # 3 days ago
            (120.5, "operational"),  # 5 days ago
        ]
        for offset_h, st in checks_by_offset_hours:
            record_status_checks(
                [{"service_key": "overall", "status": st}],
                checked_at=self.now_ts - (offset_h * 3600.0),
                prune=False,
                db_path=self.db_path,
            )

        overview = get_status_history_overview(
            service_keys=("overall",),
            now_ts=self.now_ts,
            db_path=self.db_path,
        )

        # 24h window: 2 healthy out of 4 recorded checks = 50.0%, 20 unknown gap buckets
        w24 = overview["overall"]["24h"]
        self.assertTrue(w24["has_data"])
        self.assertEqual(w24["total_checks"], 4)
        self.assertEqual(w24["healthy_checks"], 2)
        self.assertEqual(w24["degraded_checks"], 1)
        self.assertEqual(w24["failed_checks"], 1)
        self.assertEqual(w24["known_buckets"], 4)
        self.assertEqual(w24["unknown_buckets"], 20)
        self.assertEqual(w24["uptime_pct"], 50.0)
        statuses_24h = [s["status"] for s in w24["timeline"]]
        self.assertEqual(statuses_24h.count("operational"), 2)
        self.assertEqual(statuses_24h.count("degraded"), 1)
        self.assertEqual(statuses_24h.count("unavailable"), 1)
        self.assertEqual(statuses_24h.count("unknown"), 20)

        # 7d window: 4 healthy out of 6 recorded checks = 66.67%, 3 known daily buckets & 4 gap days
        w7d = overview["overall"]["7d"]
        self.assertEqual(w7d["total_checks"], 6)
        self.assertEqual(w7d["healthy_checks"], 4)
        self.assertEqual(w7d["uptime_pct"], 66.67)
        self.assertEqual(w7d["total_buckets"], 7)
        self.assertEqual(w7d["known_buckets"], 3)
        self.assertEqual(w7d["unknown_buckets"], 4)
        # Day containing the last 24h has operational, degraded, unavailable -> worst-case unavailable
        self.assertEqual(w7d["timeline"][-1]["status"], "unavailable")

    def test_status_template_renders_24h_7d_timelines_and_unknown_gaps(self):
        html_src = (PROJECT_ROOT / "templates" / "status.html").read_text(encoding="utf-8")
        self.assertIn('id="uptimeHistoryCard"', html_src)
        self.assertIn('id="overallUptime24h"', html_src)
        self.assertIn('id="overallUptime7d"', html_src)
        self.assertIn('id="timelineTrack24h"', html_src)
        self.assertIn('id="timelineTrack7d"', html_src)
        self.assertIn("Unknown (no checks)", html_src)

        if JINJA2_AVAILABLE:
            from jinja2 import Environment

            # Render just the #uptimeHistoryCard section directly
            start = html_src.index("<!-- Reliability & Uptime History Card (#2948) -->")
            end = html_src.index("<!-- Services Grid Header -->")
            snippet = html_src[start:end]

            record_status_checks(
                [
                    {"service_key": "overall", "status": "operational"},
                    {"service_key": "application", "status": "operational"},
                    {"service_key": "database", "status": "operational"},
                    {"service_key": "ai_integration", "status": "degraded"},
                ],
                checked_at=self.now_ts - 1800,
                db_path=self.db_path,
            )
            record_status_checks(
                [
                    {"service_key": "overall", "status": "unavailable"},
                    {"service_key": "database", "status": "unavailable"},
                ],
                checked_at=self.now_ts - 7200,
                db_path=self.db_path,
            )
            history = get_status_history_overview(now_ts=self.now_ts, db_path=self.db_path)

            env = Environment(autoescape=True)
            rendered = env.from_string(snippet).render(status_data={"history": history})
            self.assertIn("50.00% uptime", rendered)
            self.assertIn("slot-unavailable", rendered)
            self.assertIn("slot-unknown", rendered)
            self.assertIn("2 check(s)", rendered)


if __name__ == "__main__":
    unittest.main()
