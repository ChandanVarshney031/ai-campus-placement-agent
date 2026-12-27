import ast
from datetime import datetime, timedelta, timezone
import os
import sys
import tempfile
import unittest

from bs4 import BeautifulSoup

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

try:
    import flask  # noqa: F401
    from app import create_app  # noqa: F401

    FLASK_AVAILABLE = True
except Exception:
    FLASK_AVAILABLE = False

from utils.careers_page_watch_service import (
    CareersWatchError,
    add_careers_watch,
    delete_careers_watch,
    get_student_watches_state,
    mark_watch_notifications_read,
    run_due_careers_watch_checks,
    set_careers_watch_status,
)


class CareersPageWatcherServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "careers_watcher_test.db")

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_validates_ssrf_urls_and_enforces_max_watched_pages(self):
        for bad_url in (
            "",
            "ftp://careers.example.com/jobs",
            "http://localhost:8000/jobs",
            "http://127.0.0.1/jobs",
            "http://169.254.169.254/latest/meta-data",
        ):
            with self.assertRaises(CareersWatchError):
                add_careers_watch(
                    "stu_1",
                    company_name="Bad Corp",
                    careers_url=bad_url,
                    db_path=self.db_path,
                )

        add_careers_watch(
            "stu_1",
            company_name="Alpha",
            careers_url="https://careers.alpha.example/jobs",
            max_watches=2,
            db_path=self.db_path,
        )
        add_careers_watch(
            "stu_1",
            company_name="Beta",
            careers_url="https://careers.beta.example/jobs",
            max_watches=2,
            db_path=self.db_path,
        )
        with self.assertRaises(CareersWatchError) as cap_err:
            add_careers_watch(
                "stu_1",
                company_name="Gamma",
                careers_url="https://careers.gamma.example/jobs",
                max_watches=2,
                db_path=self.db_path,
            )
        self.assertIn("Maximum limit", cap_err.exception.message)

    def test_detects_new_job_title_triggers_one_notification_and_enforces_hourly_host_rate_limit(self):
        add_careers_watch(
            "stu_1",
            company_name="Acme Cloud",
            careers_url="https://careers.acme.example/university",
            db_path=self.db_path,
        )
        t0 = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)
        fetch_calls = []

        pages_v1 = {
            "https://careers.acme.example/robots.txt": {"status_code": 200, "body": "User-agent: *\nAllow: /\n"},
            "https://careers.acme.example/university": {
                "status_code": 200,
                "body": "<html><body><nav>Home</nav><h2>Campus Roles</h2><ul><li>Product Designer</li></ul><p>Updated 2 minutes ago</p></body></html>",
            },
        }

        def fetcher_v1(url: str):
            fetch_calls.append(url)
            return pages_v1[url]

        # Run 1: baseline snapshot (no notification)
        run1 = run_due_careers_watch_checks(now_utc=t0, fetcher=fetcher_v1, db_path=self.db_path)
        self.assertEqual(run1["checked_count"], 1)
        self.assertEqual(run1["notifications_created"], 0)
        self.assertEqual(run1["results"][0]["status"], "baseline_recorded")

        # Run 2 only 20 minutes later -> SAME HOST blocked by 1-per-hour rate limit!
        calls_before = len(fetch_calls)
        run_limited = run_due_careers_watch_checks(
            now_utc=t0 + timedelta(minutes=20),
            fetcher=fetcher_v1,
            db_path=self.db_path,
        )
        self.assertEqual(run_limited["results"][0]["status"], "rate_limited")
        self.assertEqual(len(fetch_calls), calls_before, "Host must not be fetched twice within 1 hour")

        # Run 3 after 65 minutes with noisy spacing + timestamp change ONLY -> zero new notifications
        pages_noise = {
            **pages_v1,
            "https://careers.acme.example/university": {
                "status_code": 200,
                "body": "<html><body><script>var x=1;</script><h2>  Campus   Roles </h2><li>Product  Designer</li><p>Updated 9 minutes ago</p></body></html>",
            },
        }
        run_noise = run_due_careers_watch_checks(
            now_utc=t0 + timedelta(minutes=65),
            fetcher=lambda u: pages_noise[u],
            db_path=self.db_path,
        )
        self.assertEqual(run_noise["notifications_created"], 0)
        self.assertEqual(run_noise["results"][0]["status"], "no_changes")

        # Run 4 after another 65 minutes with new role added -> exactly ONE notification with link
        pages_v2 = {
            **pages_v1,
            "https://careers.acme.example/university": {
                "status_code": 200,
                "body": "<html><body><ul><li>Product Designer</li><li>Associate Software Engineer - New Grad</li></ul></body></html>",
            },
        }
        run_new = run_due_careers_watch_checks(
            now_utc=t0 + timedelta(minutes=130),
            fetcher=lambda u: pages_v2[u],
            db_path=self.db_path,
        )
        self.assertEqual(run_new["notifications_created"], 1)
        self.assertEqual(run_new["results"][0]["status"], "new_openings")
        self.assertEqual(
            run_new["results"][0]["new_titles"],
            ["Associate Software Engineer - New Grad"],
        )

        state = get_student_watches_state("stu_1", db_path=self.db_path)
        self.assertEqual(len(state["notifications"]), 1)
        notif = state["notifications"][0]
        self.assertEqual(notif["careers_url"], "https://careers.acme.example/university")
        self.assertIn("Associate Software Engineer - New Grad", notif["message"])

        mark_watch_notifications_read("stu_1", db_path=self.db_path)
        self.assertEqual(get_student_watches_state("stu_1", db_path=self.db_path)["unread_count"], 0)

    def test_robots_disallow_bot_block_and_timeout_reported_without_breaking_other_watches(self):
        add_careers_watch("s1", company_name="RobotsDenied", careers_url="https://robots.example/jobs", db_path=self.db_path)
        add_careers_watch("s1", company_name="BotBlocked", careers_url="https://bot.example/jobs", db_path=self.db_path)
        add_careers_watch("s1", company_name="TimedOut", careers_url="https://slow.example/jobs", db_path=self.db_path)
        add_careers_watch("s1", company_name="HealthyCo", careers_url="https://ok.example/jobs", db_path=self.db_path)

        responses = {
            "https://robots.example/robots.txt": {"status_code": 200, "body": "User-agent: *\nDisallow: /jobs\n"},
            "https://bot.example/robots.txt": {"status_code": 404, "body": ""},
            "https://bot.example/jobs": {"status_code": 403, "body": "Access Denied by Cloudflare"},
            "https://slow.example/robots.txt": {"status_code": 404, "body": ""},
            "https://slow.example/jobs": {"status_code": 0, "kind": "timeout", "error": "timed out after 8s"},
            "https://ok.example/robots.txt": {"status_code": 404, "body": ""},
            "https://ok.example/jobs": {"status_code": 200, "body": "<li>Graduate SDE</li>"},
        }

        summary = run_due_careers_watch_checks(
            now_utc=datetime(2026, 6, 2, 12, 0, tzinfo=timezone.utc),
            fetcher=lambda u: responses[u],
            db_path=self.db_path,
        )
        by_company = {r["company_name"]: r["status"] for r in summary["results"]}
        self.assertEqual(by_company["RobotsDenied"], "blocked_by_robots")
        self.assertEqual(by_company["BotBlocked"], "bot_blocked")
        self.assertEqual(by_company["TimedOut"], "timeout")
        self.assertEqual(by_company["HealthyCo"], "baseline_recorded")

    def test_pause_resume_and_delete_watches_with_student_isolation(self):
        st = add_careers_watch(
            "stu_owner",
            company_name="PausedCo",
            careers_url="https://paused.example/jobs",
            db_path=self.db_path,
        )
        watch_id = st["watches"][0]["id"]

        # Cross-student cannot pause or delete
        with self.assertRaises(CareersWatchError) as e_pause:
            set_careers_watch_status("other_stu", watch_id, "paused", db_path=self.db_path)
        self.assertEqual(e_pause.exception.status_code, 404)

        paused = set_careers_watch_status("stu_owner", watch_id, "paused", db_path=self.db_path)
        self.assertEqual(paused["watches"][0]["status"], "paused")

        # Paused watches are skipped by scheduler
        summary = run_due_careers_watch_checks(
            student_id="stu_owner",
            fetcher=lambda u: {"status_code": 200, "body": "<li>Role</li>"},
            db_path=self.db_path,
        )
        self.assertEqual(summary["checked_count"], 0)

        after_del = delete_careers_watch("stu_owner", watch_id, db_path=self.db_path)
        self.assertEqual(after_del["watches"], [])


class CareersWatcherWiringAndTemplateTests(unittest.TestCase):
    def test_blueprint_env_example_template_and_links(self):
        routes_init = os.path.join(ROOT, "routes", "__init__.py")
        with open(routes_init, "r", encoding="utf-8") as fh:
            src = fh.read()
        tree = ast.parse(src, filename=routes_init)
        imported = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        }
        self.assertIn("blueprints.careers_watcher", imported)
        self.assertIn("app.register_blueprint(careers_watcher_bp)", src)

        with open(os.path.join(ROOT, ".env.example"), "r", encoding="utf-8") as fh:
            self.assertIn("CAREERS_WATCH_MAX_PAGES", fh.read())

        tpl_path = os.path.join(ROOT, "templates", "careers_watcher.html")
        with open(tpl_path, "r", encoding="utf-8") as fh:
            soup = BeautifulSoup(fh.read(), "html.parser")
        self.assertIsNone(soup.find("main"), "base.html already provides main landmark")
        for el_id in (
            "careersWatchForm",
            "cwWatchesList",
            "cwNotificationsList",
            "btnRunCareersCheckNow",
        ):
            self.assertIsNotNone(soup.find(id=el_id), msg=f"Missing #{el_id}")

        for rel_path in (
            os.path.join("templates", "index.html"),
            os.path.join("templates", "applications.html"),
            os.path.join("templates", "watchlist.html"),
        ):
            with open(os.path.join(ROOT, rel_path), "r", encoding="utf-8") as fh:
                self.assertIn('href="/careers-watcher"', fh.read(), msg=f"Missing link in {rel_path}")


@unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
class CareersWatcherRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.client = self.app.test_client()

    def test_careers_watcher_crud_routes(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = "stu_route_2704"

        page = self.client.get("/careers-watcher")
        self.assertEqual(page.status_code, 200)
        self.assertIn("robots.txt", page.get_data(as_text=True))

        add_res = self.client.post(
            "/api/careers-watcher/watches",
            json={"company_name": "Acme", "careers_url": "https://careers.acme.example/roles"},
        )
        self.assertEqual(add_res.status_code, 201)
        watch_id = add_res.get_json()["watches"][0]["id"]

        pause_res = self.client.patch(
            f"/api/careers-watcher/watches/{watch_id}",
            json={"status": "paused"},
        )
        self.assertEqual(pause_res.status_code, 200)
        self.assertEqual(pause_res.get_json()["watches"][0]["status"], "paused")

        del_res = self.client.delete(f"/api/careers-watcher/watches/{watch_id}")
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(del_res.get_json()["watches"], [])


if __name__ == "__main__":
    unittest.main()
