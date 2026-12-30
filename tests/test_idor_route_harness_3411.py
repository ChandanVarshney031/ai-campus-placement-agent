"""Tests for the automated cross-user IDOR parameterized route harness (#3411)."""

from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import unittest
import uuid

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from utils.idor_route_harness import (  # noqa: E402
    PUBLIC_PARAMETERIZED_ROUTES,
    discover_parameterized_routes_from_ast,
    evaluate_idor_result,
    get_allowlist_reason,
    normalize_parameterized_rule,
    run_idor_route_sweep,
    substitute_route_arguments,
    validate_allowlist,
)

try:
    import flask  # noqa: F401
    HAS_FLASK = True
except ImportError:
    HAS_FLASK = False


class _MockRule:
    def __init__(self, rule: str, endpoint: str, methods: list[str], arguments: list[str]):
        self.rule = rule
        self.endpoint = endpoint
        self.methods = set(methods)
        self.arguments = set(arguments)


class _MockUrlMap:
    def __init__(self, rules: list[_MockRule]):
        self._rules = rules

    def iter_rules(self):
        return iter(self._rules)


class _MockResponse:
    def __init__(self, status_code: int):
        self.status_code = status_code


class _MockClient:
    def __init__(self, app: "_MockApp"):
        self._app = app

    def open(self, path: str, method: str = "GET", **kwargs):
        return _MockResponse(self._app.dispatch(path, method))


class _MockApp:
    def __init__(self, rules: list[_MockRule], handler):
        self.url_map = _MockUrlMap(rules)
        self._handler = handler

    def dispatch(self, path: str, method: str) -> int:
        return self._handler(path, method)


class TestIdorRouteHarnessUnit(unittest.TestCase):
    """Stdlib tests validating route discovery, allowlist integrity, and sweep failure reporting."""

    def test_ast_discovery_finds_parameterized_routes_and_validates_allowlist(self):
        routes = discover_parameterized_routes_from_ast(REPO_ROOT)
        self.assertGreater(len(routes), 150)
        self.assertGreater(len(PUBLIC_PARAMETERIZED_ROUTES), 0)

        known_rules = [r.rule for r in routes]
        allowlist_errors = validate_allowlist(
            allowlist=PUBLIC_PARAMETERIZED_ROUTES,
            known_rules=known_rules,
        )
        self.assertEqual(allowlist_errors, [])

    def test_allowlist_requires_reasons_and_rejects_stale_rules(self):
        bad_allowlist = {
            "/roles/<role_id>": "",
            "/nonexistent/stale/<fake_id>": "Should be flagged as stale.",
        }
        errors = validate_allowlist(allowlist=bad_allowlist, known_rules=["/roles/<role_id>"])
        self.assertEqual(len(errors), 2)
        self.assertTrue(any("missing" in e or "non-empty" in e for e in errors))
        self.assertTrue(any("does not match" in e for e in errors))

    def test_new_blueprint_parameterized_routes_discovered_automatically(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bp_dir = pathlib.Path(tmpdir) / "blueprints"
            bp_dir.mkdir(parents=True)
            (bp_dir / "widget_showcase.py").write_text(
                'from flask import Blueprint\n'
                'bp = Blueprint("widget_showcase", __name__)\n'
                '@bp.route("/api/widgets/<widget_id>", methods=["GET", "DELETE"])\n'
                'def api_widget_detail(widget_id):\n'
                '    return {}, 200\n',
                encoding="utf-8",
            )
            discovered = discover_parameterized_routes_from_ast(tmpdir, folders=("blueprints",))
            self.assertEqual(len(discovered), 1)
            self.assertEqual(discovered[0].rule, "/api/widgets/<widget_id>")
            self.assertEqual(discovered[0].methods, ("DELETE", "GET"))
            self.assertEqual(discovered[0].arguments, ("widget_id",))

    def test_api_v1_mirror_inherits_allowlist_reason(self):
        self.assertEqual(
            normalize_parameterized_rule("/api/v1/roles/<role_id>"),
            "/api/roles/<role_id>",
        )
        self.assertIsNotNone(get_allowlist_reason("/api/v1/role-explainers/<role_id>"))
        self.assertIsNone(get_allowlist_reason("/api/v1/notes/<note_id>"))

    def test_substitute_route_arguments_respects_converters(self):
        path = substitute_route_arguments(
            "/api/goals/<int:gid>/items/<item_id>",
            {"gid": 42, "item_id": "item-abc"},
        )
        self.assertEqual(path, "/api/goals/42/items/item-abc")

        fallback = substitute_route_arguments("/api/notifications/<int:nid>/read", {})
        self.assertEqual(fallback, "/api/notifications/900001/read")

    def test_evaluate_idor_result_allows_only_403_404_or_public_allowlist(self):
        self.assertIsNone(
            evaluate_idor_result(rule="/api/notes/<note_id>", method="GET", endpoint="notes", status_code=403)
        )
        self.assertIsNone(
            evaluate_idor_result(rule="/api/notes/<note_id>", method="GET", endpoint="notes", status_code=404)
        )
        self.assertIsNone(
            evaluate_idor_result(rule="/roles/<role_id>", method="GET", endpoint="role_detail", status_code=200)
        )

        failure_200 = evaluate_idor_result(
            rule="/api/notes/<note_id>",
            method="GET",
            endpoint="interview.api_note_operations",
            status_code=200,
        )
        self.assertIsNotNone(failure_200)
        self.assertIn("GET /api/notes/<note_id>", failure_200)
        self.assertIn("interview.api_note_operations", failure_200)
        self.assertIn("200", failure_200)

        failure_302 = evaluate_idor_result(
            rule="/dashboard/<analysis_id>",
            method="GET",
            endpoint="analysis.dashboard",
            status_code=302,
        )
        self.assertIsNotNone(failure_302)
        self.assertIn("/dashboard/<analysis_id>", failure_302)
        self.assertIn("302", failure_302)

    def test_sweep_passes_when_owned_routes_reject_and_fails_naming_leaking_route(self):
        rules = [
            _MockRule("/roles/<role_id>", "role_explainers.detail", ["GET"], ["role_id"]),
            _MockRule("/api/notes/<note_id>", "interview.api_note_operations", ["GET", "DELETE"], ["note_id"]),
            _MockRule("/api/applications/<app_id>", "tracker.app_detail", ["GET"], ["app_id"]),
        ]
        app_ok = _MockApp(
            rules,
            lambda path, method: 200 if path.startswith("/roles/") else (403 if method == "DELETE" else 404),
        )
        mock_allowlist = {"/roles/<role_id>": "Public role explainer catalog page."}
        summary = run_idor_route_sweep(
            app_ok,
            _MockClient(app_ok),
            id_map={"note_id": "note-owner-1", "app_id": "app-owner-1"},
            allowlist=mock_allowlist,
        )
        self.assertEqual(summary["total_parameterized_rules"], 3)
        self.assertEqual(len(summary["allowlisted_routes"]), 1)
        self.assertEqual(len(summary["checked_requests"]), 3)

        app_leaking = _MockApp(
            rules,
            lambda path, method: 200 if path.startswith("/api/applications/") else 404,
        )
        with self.assertRaises(AssertionError) as ctx:
            run_idor_route_sweep(
                app_leaking,
                _MockClient(app_leaking),
                id_map={"note_id": "note-owner-1", "app_id": "app-owner-1"},
                allowlist=mock_allowlist,
            )
        self.assertIn("GET /api/applications/<app_id>", str(ctx.exception))
        self.assertIn("tracker.app_detail", str(ctx.exception))

    def test_contributing_md_documents_harness_and_automatic_blueprint_coverage(self):
        doc_text = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("utils/idor_route_harness.py", doc_text)
        self.assertIn("PUBLIC_PARAMETERIZED_ROUTES", doc_text)
        self.assertIn("discover_parameterized_routes", doc_text)
        self.assertIn("403", doc_text)
        self.assertIn("404", doc_text)


@unittest.skipUnless(HAS_FLASK, "Flask runtime is required for live two-user IDOR route sweep")
class TestLiveFlaskIdorRouteSweep(unittest.TestCase):
    """Full end-to-end two-user IDOR harness against the live Flask application (#3411)."""

    def test_all_non_allowlisted_parameterized_routes_enforce_403_or_404_across_users(self):
        import config

        env_keys = ("STORAGE_DIR", "UPLOAD_FOLDER", "REPORT_FOLDER", "BACKUP_DIR", "DATABASE_PATH")
        prev_env = {k: os.environ.get(k) for k in env_keys}
        prev_cfg = (config.DATABASE_PATH, config.UPLOAD_FOLDER, config.REPORT_FOLDER, config.BACKUP_DIR)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = pathlib.Path(tmpdir)
            db_path = tmp_path / "idor_harness.db"
            upload_dir = tmp_path / "uploads"
            report_dir = tmp_path / "reports"
            backup_dir = tmp_path / "backups"
            for d in (upload_dir, report_dir, backup_dir):
                d.mkdir(parents=True, exist_ok=True)

            os.environ["STORAGE_DIR"] = str(tmp_path)
            os.environ["UPLOAD_FOLDER"] = str(upload_dir)
            os.environ["REPORT_FOLDER"] = str(report_dir)
            os.environ["BACKUP_DIR"] = str(backup_dir)
            os.environ["DATABASE_PATH"] = str(db_path)

            config.DATABASE_PATH = str(db_path)
            config.UPLOAD_FOLDER = str(upload_dir)
            config.REPORT_FOLDER = str(report_dir)
            config.BACKUP_DIR = str(backup_dir)

            try:
                from db.migrations import init_db
                init_db(str(db_path))

                from app import app
                from db.users import create_user
                from utils.database import (
                    create_preparation_note,
                    save_analysis,
                    save_job_application,
                )

                app.config["TESTING"] = True
                app.config["ENFORCE_LOGIN_IN_TESTS"] = True
                app.config["ENFORCE_STUDENT_ISOLATION"] = True
                app.config["WTF_CSRF_ENABLED"] = False
                app.config["DATABASE_PATH"] = str(db_path)

                owner_id = f"idor-owner-{uuid.uuid4().hex[:8]}"
                other_id = f"idor-other-{uuid.uuid4().hex[:8]}"
                create_user(
                    user_id=owner_id,
                    name="Owner Student",
                    email=f"{owner_id}@example.test",
                    password_hash="pbkdf2:sha256:600000$test$test",
                )
                create_user(
                    user_id=other_id,
                    name="Other Student",
                    email=f"{other_id}@example.test",
                    password_hash="pbkdf2:sha256:600000$test$test",
                )

                analysis_id = f"ana-{uuid.uuid4().hex[:8]}"
                save_analysis(
                    analysis_id=analysis_id,
                    resume_filename="owner_resume.pdf",
                    company_name="Acme Corp",
                    job_description="Backend Engineer Python Flask SQLite",
                    results_dict={
                        "ats_score": 84,
                        "resume_analysis": {"ats_score": 84},
                        "job_match": {"match_percentage": 80, "matched_skills": ["Python"]},
                    },
                    student_id=owner_id,
                )
                app_id = f"app-{uuid.uuid4().hex[:8]}"
                save_job_application(
                    app_id=app_id,
                    student_id=owner_id,
                    company_name="Acme Corp",
                    role_title="Backend Engineer",
                    status="Applied",
                )
                note_rec = create_preparation_note(
                    student_id=owner_id,
                    title="Owner Private Prep Note",
                    description="Private system design revision note",
                    category="Technical",
                )
                note_id = note_rec["id"] if isinstance(note_rec, dict) else str(note_rec)

                id_map = {
                    "analysis_id": analysis_id,
                    "aid": analysis_id,
                    "id_a": analysis_id,
                    "id_b": analysis_id,
                    "app_id": app_id,
                    "note_id": note_id,
                    "student_id": owner_id,
                }

                with app.test_client() as client:
                    with client.session_transaction() as sess:
                        sess["user_id"] = other_id
                        sess["student_id"] = other_id
                        sess["user_name"] = "Other Student"
                        sess["role"] = "student"

                    summary = run_idor_route_sweep(app, client, id_map=id_map)
                    self.assertGreater(summary["total_parameterized_rules"], 0)
                    self.assertGreater(len(summary["checked_requests"]), 0)
            finally:
                for k, v in prev_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
                config.DATABASE_PATH, config.UPLOAD_FOLDER, config.REPORT_FOLDER, config.BACKUP_DIR = prev_cfg


if __name__ == "__main__":
    unittest.main()
