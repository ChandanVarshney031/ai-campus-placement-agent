"""
Tests for Unified JSON Error Handler & Front-End Helper (#3408).
==============================================================
Covers:
1. Canonical documented JSON error envelope (`success`, `code`, `message`, optional `field_errors`).
2. Normalization of heterogeneous blueprint error formats (`error`, `detail`, `message`, nested `error`, plain text, HTML).
3. Validation, authentication, not-found, method-not-allowed, and server error handler integration.
4. Iteration over Flask `/api/*` routes confirming error responses adhere to the unified format.
5. Front-end error helper contract and execution (when Node.js is available).
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from utils.api_error_schema import (
    STATUS_DEFAULT_CODES,
    build_json_error_payload,
    is_json_error_request,
    normalize_error_payload,
    normalize_field_errors,
    normalize_json_error_response,
    sanitize_error_message,
)
from utils.input_validator import ValidationError

REPO_ROOT = Path(__file__).resolve().parents[1]
HAS_FLASK = importlib.util.find_spec("flask") is not None
HAS_NODE = shutil.which("node") is not None


class _FakeRequest:
    def __init__(self, path="/", is_json=False, args=None, headers=None):
        self.path = path
        self.is_json = is_json
        self.args = args or {}
        self.headers = headers or {}


class _FakeResponse:
    def __init__(self, body, status_code=400, mimetype="application/json", headers=None):
        self._data = body.encode("utf-8") if isinstance(body, str) else body
        self.status_code = status_code
        self.mimetype = mimetype
        self.direct_passthrough = False
        self.headers = dict(headers or {})

    def get_data(self, as_text=False):
        if as_text:
            return self._data.decode("utf-8", errors="replace")
        return self._data

    def set_data(self, value):
        self._data = value.encode("utf-8") if isinstance(value, str) else value


class TestUnifiedJsonErrorSchema3408(unittest.TestCase):
    """Unit tests for the shared error envelope and normalizer."""

    def test_canonical_payload_contains_code_message_and_optional_field_errors(self):
        simple = build_json_error_payload(
            code="not_found",
            message="Application was not found.",
            status_code=404,
            request_id="req-404",
        )
        self.assertIs(simple["success"], False)
        self.assertEqual(simple["code"], "not_found")
        self.assertEqual(simple["message"], "Application was not found.")
        self.assertEqual(simple["request_id"], "req-404")
        self.assertNotIn("field_errors", simple)

        with_fields = build_json_error_payload(
            code="validation_error",
            message="Validation failed.",
            status_code=400,
            field_errors={"email": "Invalid email format"},
        )
        self.assertEqual(with_fields["code"], "validation_error")
        self.assertEqual(with_fields["message"], "Validation failed.")
        self.assertEqual(with_fields["field_errors"], {"email": "Invalid email format"})

    def test_validation_error_to_dict_uses_unified_format(self):
        err = ValidationError("Form inputs invalid", {"company": "Company name is required"})
        payload = err.to_dict()
        self.assertIs(payload["success"], False)
        self.assertEqual(payload["code"], "validation_error")
        self.assertEqual(payload["message"], "Form inputs invalid")
        self.assertEqual(payload["field_errors"], {"company": "Company name is required"})

        no_fields = ValidationError("Missing body")
        self.assertNotIn("field_errors", no_fields.to_dict())

    def test_normalizer_handles_varied_blueprint_error_shapes_and_plain_text(self):
        # 1. {detail: "..."}
        from_detail = normalize_error_payload({"detail": "Token expired"}, status_code=401)
        self.assertIs(from_detail["success"], False)
        self.assertEqual(from_detail["code"], "unauthorized")
        self.assertEqual(from_detail["message"], "Token expired")

        # 2. Legacy {success: False, error: "..."}
        from_error = normalize_error_payload({"success": False, "error": "Consent required"}, status_code=400)
        self.assertEqual(from_error["code"], "validation_error")
        self.assertEqual(from_error["message"], "Consent required")
        self.assertEqual(from_error["error"], "Consent required")

        # 3. {status: "not_found", message: "..."}
        from_status = normalize_error_payload(
            {"status": "not_found", "message": "Explanation not found"},
            status_code=404,
        )
        self.assertEqual(from_status["code"], "not_found")
        self.assertEqual(from_status["message"], "Explanation not found")

        # 4. Nested {ok: False, error: {code, message, details}}
        from_nested = normalize_error_payload(
            {"ok": False, "error": {"code": "validation_error", "message": "Bad page", "details": {"field": "page"}}},
            status_code=400,
        )
        self.assertEqual(from_nested["code"], "validation_error")
        self.assertEqual(from_nested["message"], "Bad page")
        self.assertEqual(from_nested["field_errors"], {"page": "Bad page"})

        # 5. FastAPI-style list details
        from_list = normalize_error_payload(
            {"detail": [{"loc": ["body", "email"], "msg": "field required"}]},
            status_code=422,
        )
        self.assertEqual(from_list["code"], "validation_error")
        self.assertIn("field required", from_list["message"])
        self.assertEqual(from_list["field_errors"], {"email": "field required"})

        # 6. Plain text & HTML error bodies never expose raw HTML
        from_text = normalize_error_payload("Plain error detail", status_code=400)
        self.assertEqual(from_text["code"], "validation_error")
        self.assertEqual(from_text["message"], "Plain error detail")

        from_html = normalize_error_payload("<!doctype html><html><title>404</title></html>", status_code=404)
        self.assertEqual(from_html["code"], "not_found")
        self.assertNotIn("<html", from_html["message"].lower())

        # 7. Server traceback leakage blocked on 500
        from_leak = normalize_error_payload(
            {"error": 'Traceback (most recent call last): File "app.py", line 1'},
            status_code=500,
        )
        self.assertEqual(from_leak["code"], "internal_error")
        self.assertNotIn("Traceback", from_leak["message"])

    def test_normalize_json_error_response_converts_plain_text_on_api_routes(self):
        api_req = _FakeRequest(path="/api/demo/check")
        plain_resp = _FakeResponse("Invalid query parameter", status_code=400, mimetype="text/plain")
        plain_resp.headers["X-Test-Preserve"] = "1"
        normalize_json_error_response(plain_resp, req=api_req, request_id="req-9")
        self.assertEqual(plain_resp.mimetype, "application/json")
        self.assertEqual(plain_resp.headers["X-Test-Preserve"], "1")
        body = json.loads(plain_resp.get_data(as_text=True))
        self.assertIs(body["success"], False)
        self.assertEqual(body["code"], "validation_error")
        self.assertEqual(body["message"], "Invalid query parameter")
        self.assertEqual(body["request_id"], "req-9")

        # Browser HTML error page outside /api/ should remain HTML
        html_req = _FakeRequest(path="/non-existent-page", headers={"Accept": "text/html"})
        html_resp = _FakeResponse("<html>Not Found</html>", status_code=404, mimetype="text/html")
        normalize_json_error_response(html_resp, req=html_req)
        self.assertEqual(html_resp.mimetype, "text/html")

    def test_documentation_and_openapi_schema_define_standard_shape(self):
        openapi = json.loads((REPO_ROOT / "docs" / "openapi.json").read_text(encoding="utf-8"))
        err_schema = openapi["components"]["schemas"]["ErrorResponse"]
        self.assertEqual(err_schema["required"], ["success", "code", "message"])
        for prop in ("success", "code", "message", "field_errors"):
            self.assertIn(prop, err_schema["properties"])

        doc_text = (REPO_ROOT / "docs" / "API_ERROR_HANDLING.md").read_text(encoding="utf-8")
        self.assertIn("field_errors", doc_text)
        self.assertIn("parseApiError", doc_text)

    def test_frontend_error_helper_present_and_passes_node_suite_when_available(self):
        helper_src = (REPO_ROOT / "static" / "js" / "api_error_helper.js").read_text(encoding="utf-8")
        for symbol in ("parseApiError", "readApiErrorResponse", "showApiError"):
            self.assertIn(symbol, helper_src)

        base_html = (REPO_ROOT / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn("js/api_error_helper.js", base_html)

        if not HAS_NODE:
            return

        res = subprocess.run(
            ["node", "--test", "tests/js/api_error_helper.test.mjs"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(res.returncode, 0, f"Node test failed:\n{res.stdout}\n{res.stderr}")


@unittest.skipUnless(HAS_FLASK, "Flask runtime is required for route iteration tests")
class TestFlaskRoutesUnifiedJsonErrors3408(unittest.TestCase):
    """Integration tests asserting shared handlers and JSON routes emit unified JSON errors."""

    @classmethod
    def setUpClass(cls):
        import config
        from routes import create_app

        cls._tmp_dir = tempfile.TemporaryDirectory()
        cls._orig_db = config.DATABASE_PATH
        cls._orig_base = config.BASE_DIR
        config.DATABASE_PATH = os.path.join(cls._tmp_dir.name, "test_unified_errors.db")
        config.BASE_DIR = cls._tmp_dir.name

        cls.app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "DATABASE_PATH": config.DATABASE_PATH,
                "SECRET_KEY": "test-secret-key-for-unified-json-errors-3408",
            }
        )

        # Register representative test routes for uncaught ValidationError and 500 server error
        @cls.app.route("/api/_test_3408/validation")
        def _test_3408_validation():
            raise ValidationError("Invalid fields submitted", {"email": "Must be a valid email"})

        @cls.app.route("/api/_test_3408/detail_shape")
        def _test_3408_detail():
            from flask import jsonify

            return jsonify({"detail": "Resource detail mismatch"}), 400

        @cls.app.route("/api/_test_3408/plain_text")
        def _test_3408_plain():
            from flask import make_response

            return make_response("Plain blueprint failure", 400)

        @cls.app.route("/api/_test_3408/server_error")
        def _test_3408_500():
            from flask import abort

            abort(500)

    @classmethod
    def tearDownClass(cls):
        import config

        config.DATABASE_PATH = cls._orig_db
        config.BASE_DIR = cls._orig_base
        cls._tmp_dir.cleanup()

    def _assert_unified_error_shape(self, resp, expected_status=None, expected_code=None):
        if expected_status is not None:
            self.assertEqual(resp.status_code, expected_status)
        self.assertGreaterEqual(resp.status_code, 400)
        self.assertIn("application/json", (resp.content_type or "").lower())
        data = resp.get_json()
        self.assertIsInstance(data, dict)
        self.assertIs(data.get("success"), False)
        self.assertIsInstance(data.get("code"), str)
        self.assertTrue(data["code"].strip())
        self.assertIsInstance(data.get("message"), str)
        self.assertTrue(data["message"].strip())
        self.assertNotIn("Traceback", data["message"])
        self.assertNotIn("<html", data["message"].lower())
        if expected_code is not None:
            self.assertEqual(data["code"], expected_code)
        if "field_errors" in data:
            self.assertIsInstance(data["field_errors"], dict)
        return data

    def test_validation_auth_not_found_and_server_errors_all_use_shared_format(self):
        client = self.app.test_client()

        # Validation error with field_errors
        val_resp = client.get("/api/_test_3408/validation")
        val_data = self._assert_unified_error_shape(val_resp, 400, "validation_error")
        self.assertEqual(val_data["field_errors"], {"email": "Must be a valid email"})

        # Malformed / different blueprint shapes normalized transparently
        det_data = self._assert_unified_error_shape(client.get("/api/_test_3408/detail_shape"), 400, "validation_error")
        self.assertEqual(det_data["message"], "Resource detail mismatch")
        plain_data = self._assert_unified_error_shape(client.get("/api/_test_3408/plain_text"), 400, "validation_error")
        self.assertEqual(plain_data["message"], "Plain blueprint failure")

        # Not-found error
        self._assert_unified_error_shape(client.get("/api/nonexistent-endpoint-3408"), 404, "not_found")

        # Authentication error (when ENFORCE_LOGIN_IN_TESTS enabled)
        self.app.config["ENFORCE_LOGIN_IN_TESTS"] = True
        try:
            auth_client = self.app.test_client()
            self._assert_unified_error_shape(auth_client.get("/api/applications"), 401, "unauthorized")
        finally:
            self.app.config["ENFORCE_LOGIN_IN_TESTS"] = False

        # Server error
        err_data = self._assert_unified_error_shape(client.get("/api/_test_3408/server_error"), 500, "internal_error")
        self.assertTrue(str(err_data.get("reference_id", "")).startswith("ERR-"))

    def test_json_routes_iteration_enforces_error_shape(self):
        client = self.app.test_client()
        with client.session_transaction() as sess:
            sess["user_id"] = "student_3408"
            sess["privacy_consent"] = True

        api_rules = sorted(
            (r for r in self.app.url_map.iter_rules() if r.rule.startswith("/api/")),
            key=lambda r: r.rule,
        )
        self.assertGreater(len(api_rules), 10)

        checked_error_responses = 0
        for rule in api_rules:
            if "<" in rule.rule and ">" in rule.rule:
                # Substitute non-existent IDs to trigger 400/404 cleanly across blueprint routes
                concrete_path = rule.rule
                for arg in rule.arguments:
                    concrete_path = concrete_path.replace(f"<int:{arg}>", "99999999")
                    concrete_path = concrete_path.replace(f"<path:{arg}>", "nonexistent-3408")
                    concrete_path = concrete_path.replace(f"<{arg}>", "nonexistent-3408")
            else:
                concrete_path = rule.rule

            methods = set(rule.methods or set()) - {"HEAD", "OPTIONS"}
            # 1. Trigger a 405 Method Not Allowed on every route using an unsupported method
            for probe_method in ("TRACE", "PATCH", "DELETE", "POST", "GET"):
                if probe_method not in methods and probe_method != "TRACE":
                    resp = getattr(client, probe_method.lower())(
                        concrete_path,
                        headers={"Accept": "application/json"},
                    )
                    if resp.status_code >= 400:
                        self._assert_unified_error_shape(resp)
                        checked_error_responses += 1
                    break

            # 2. Trigger validation/not-found errors on POST/GET/DELETE JSON routes with empty payload or bad ID
            if "POST" in methods:
                resp = client.post(
                    concrete_path,
                    json={},
                    headers={"Accept": "application/json"},
                )
                if resp.status_code >= 400:
                    self._assert_unified_error_shape(resp)
                    checked_error_responses += 1
            elif "GET" in methods and "<" in rule.rule:
                resp = client.get(concrete_path, headers={"Accept": "application/json"})
                if resp.status_code >= 400:
                    self._assert_unified_error_shape(resp)
                    checked_error_responses += 1

        self.assertGreater(checked_error_responses, 20)


if __name__ == "__main__":
    unittest.main()
