"""Route-introspection & limit clamping tests for list API endpoints (#3405)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest

from utils.list_endpoint_audit import (
    DiscoveredListRoute,
    audit_list_routes,
    discover_static_list_routes,
)
from utils.pagination_helper import (
    DEFAULT_LIST_LIMIT,
    MAX_LIST_LIMIT,
    enforce_list_response_limits,
    parse_list_limit_params,
    register_list_endpoint_pagination_guard,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
HAS_FLASK = importlib.util.find_spec("flask") is not None


class TestListEndpointLimits3405(unittest.TestCase):
    """Verify default page size, clamping responses, and route-introspection enforcement."""

    def test_default_limit_and_existing_client_compatibility(self) -> None:
        items = [{"id": i} for i in range(120)]
        payload, headers = enforce_list_response_limits(
            {"success": True, "count": len(items), "items": items},
            args={},
        )
        self.assertEqual(len(payload["items"]), DEFAULT_LIST_LIMIT)
        self.assertEqual(payload["count"], DEFAULT_LIST_LIMIT)
        self.assertEqual(payload["pagination"]["limit"], DEFAULT_LIST_LIMIT)
        self.assertEqual(payload["pagination"]["max_limit"], MAX_LIST_LIMIT)
        self.assertEqual(payload["pagination"]["total"], 120)
        self.assertTrue(payload["pagination"]["has_more"])
        self.assertFalse(payload["pagination"]["clamped"])
        self.assertNotIn("limit_notice", payload)
        self.assertEqual(headers["X-List-Limit"], str(DEFAULT_LIST_LIMIT))
        self.assertNotIn("X-List-Limit-Clamped", headers)

    def test_oversized_invalid_and_negative_limits_clamp_with_clear_response(self) -> None:
        items = [{"id": i} for i in range(150)]

        # 1. Oversized (> MAX_LIST_LIMIT)
        over_payload, over_headers = enforce_list_response_limits(
            {"success": True, "offers": items},
            {"limit": "99999"},
        )
        self.assertEqual(len(over_payload["offers"]), MAX_LIST_LIMIT)
        self.assertTrue(over_payload["pagination"]["clamped"])
        self.assertIn("exceeds maximum", over_payload["limit_notice"])
        self.assertEqual(over_headers["X-List-Limit-Clamped"], "true")

        # 2. Invalid non-numeric string
        bad_payload, bad_headers = enforce_list_response_limits(
            {"success": True, "notifications": items},
            {"limit": "not_a_number"},
        )
        self.assertEqual(len(bad_payload["notifications"]), DEFAULT_LIST_LIMIT)
        self.assertTrue(bad_payload["pagination"]["clamped"])
        self.assertIn("Invalid limit", bad_payload["limit_notice"])
        self.assertEqual(bad_headers["X-List-Limit-Clamped"], "true")

        # 3. Negative or zero limit
        neg_params = parse_list_limit_params({"limit": "-10"})
        self.assertEqual(neg_params.limit, 1)
        self.assertTrue(neg_params.was_clamped)
        self.assertIn("below minimum", neg_params.clamp_reason or "")

        # 4. Valid custom page & limit
        paged, _ = enforce_list_response_limits(
            {"success": True, "items": items},
            {"limit": "10", "page": "2"},
        )
        self.assertEqual([row["id"] for row in paged["items"]], list(range(10, 20)))
        self.assertEqual(paged["pagination"]["page"], 2)
        self.assertFalse(paged["pagination"]["clamped"])

    def test_route_introspection_fails_when_new_list_route_has_no_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "blueprints").mkdir()
            (root / "blueprints" / "unbounded_demo.py").write_text(
                'from flask import Blueprint, jsonify\n'
                'demo_bp = Blueprint("demo", __name__)\n'
                '@demo_bp.route("/api/widget-logs", methods=["GET"])\n'
                'def api_list_widget_logs():\n'
                '    return jsonify({"success": True, "logs": []}), 200\n',
                encoding="utf-8",
            )
            discovered = discover_static_list_routes(root)
            self.assertEqual(len(discovered), 1)
            report = audit_list_routes(discovered)
            self.assertFalse(report.ok)
            self.assertEqual(len(report.unbounded_routes), 1)
            self.assertEqual(report.unbounded_routes[0].path, "/api/widget-logs")
            self.assertEqual(report.unbounded_routes[0].handler_name, "api_list_widget_logs")

    def test_all_repository_list_routes_enforce_limits_or_guarded_baseline(self) -> None:
        discovered = discover_static_list_routes(REPO_ROOT)
        self.assertGreaterEqual(len(discovered), 80)
        report = audit_list_routes(discovered)
        failing = [f"{r.path} ({r.source_file}:{r.line} {r.handler_name})" for r in report.unbounded_routes]
        self.assertTrue(
            report.ok,
            f"Found {len(failing)} list routes without pagination limit: {failing}",
        )

    def test_api_reference_documents_default_limit_and_clamping(self) -> None:
        doc = (REPO_ROOT / "docs" / "API_ENDPOINTS_REFERENCE.md").read_text(encoding="utf-8")
        self.assertIn("DEFAULT_LIST_LIMIT = 50", doc)
        self.assertIn("MAX_LIST_LIMIT = 100", doc)
        self.assertIn("limit_notice", doc)

    @unittest.skipUnless(HAS_FLASK, "Flask runtime required for live middleware clamping tests")
    def test_flask_after_request_guard_clamps_unpaginated_list_endpoint(self) -> None:
        from flask import Flask, jsonify

        app = Flask(__name__)
        app.config["TESTING"] = True
        register_list_endpoint_pagination_guard(app)

        @app.route("/api/demo-entries", methods=["GET"])
        def api_list_demo_entries():
            return jsonify({"success": True, "entries": [{"id": i} for i in range(130)]}), 200

        client = app.test_client()
        default_resp = client.get("/api/demo-entries")
        self.assertEqual(default_resp.status_code, 200)
        self.assertEqual(len(default_resp.get_json()["entries"]), DEFAULT_LIST_LIMIT)

        clamped_resp = client.get("/api/demo-entries?limit=5000")
        body = clamped_resp.get_json()
        self.assertEqual(len(body["entries"]), MAX_LIST_LIMIT)
        self.assertTrue(body["pagination"]["clamped"])
        self.assertIn("limit_notice", body)
        self.assertEqual(clamped_resp.headers.get("X-List-Limit-Clamped"), "true")


if __name__ == "__main__":
    unittest.main()
