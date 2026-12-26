"""
Tests for Issue #2431: Day-in-the-Life Role Explainers.
"""

from __future__ import annotations

import importlib.util
import unittest
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from scripts.audit_blueprint_wiring import inspect_template_wiring
from utils.role_explainers_service import (
    DATA_FILE_PATH,
    REQUIRED_ROLE_FIELDS,
    RoleExplainersError,
    filter_role_explainers,
    get_role_explainer,
    load_role_explainers,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_HAS_FLASK = (
    importlib.util.find_spec("flask") is not None
    and importlib.util.find_spec("dotenv") is not None
)


class TestRoleExplainers2431(unittest.TestCase):
    def test_at_least_eight_roles_with_uniform_structure_and_last_reviewed_date(self):
        self.assertTrue(DATA_FILE_PATH.is_file())
        data = load_role_explainers()
        date.fromisoformat(data["last_reviewed"])

        roles = data["roles"]
        self.assertGreaterEqual(len(roles), 8)

        expected_keys = set(REQUIRED_ROLE_FIELDS)
        ids = set()
        for role in roles:
            self.assertEqual(set(role.keys()), expected_keys)
            ids.add(role["id"])
            self.assertGreaterEqual(len(role["typical_tasks"]), 3)
            self.assertGreaterEqual(len(role["tools"]), 4)
            self.assertGreaterEqual(len(role["skills"]), 4)
            self.assertGreaterEqual(len(role["growth_path"]), 3)
            self.assertGreaterEqual(len(role["misconceptions"]), 2)
            self.assertTrue(role["roadmap_url"].startswith("/study-planner"))
            self.assertTrue(role["skill_gap_url"].startswith("/"))

        for required_role in (
            "software_engineer",
            "data_analyst",
            "qa_engineer",
            "devops_engineer",
            "support_engineer",
        ):
            self.assertIn(required_role, ids)

    def test_roles_can_be_searched_and_filtered_by_category(self):
        all_res = filter_role_explainers()
        self.assertGreaterEqual(all_res["filtered_count"], 8)
        self.assertEqual(all_res["filtered_count"], all_res["total_count"])

        # Search by tool across descriptions/tools
        k8s = filter_role_explainers(query="Kubernetes")
        self.assertTrue(any(r["id"] == "devops_engineer" for r in k8s["roles"]))

        # Search by title
        qa = filter_role_explainers(query="QA")
        self.assertEqual([r["id"] for r in qa["roles"]], ["qa_engineer"])

        # Category filter
        cloud = filter_role_explainers(category="Cloud & Infrastructure")
        self.assertEqual({r["id"] for r in cloud["roles"]}, {"devops_engineer", "cloud_engineer"})

        # Combined category + search
        combo = filter_role_explainers(query="Terraform", category="Cloud & Infrastructure")
        self.assertEqual({r["id"] for r in combo["roles"]}, {"devops_engineer", "cloud_engineer"})

        # Lookup single role and 404 for unknown role
        single = get_role_explainer("support_engineer")
        self.assertEqual(single["title"], "Technical Support Engineer")
        with self.assertRaises(RoleExplainersError) as ctx:
            get_role_explainer("unknown_role_xyz")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_template_renders_search_filter_roadmap_links_and_passes_wiring_audit(self):
        wiring = inspect_template_wiring(
            REPO_ROOT,
            REPO_ROOT / "templates" / "role_explainers.html",
        )
        self.assertEqual(wiring["missing_scripts"], [])
        self.assertEqual(wiring["unlabeled_controls"], [])

        payload = filter_role_explainers()
        env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "templates")), autoescape=True)
        env.globals["url_for"] = lambda endpoint, **kw: f"/static/{kw.get('filename', '')}"
        env.globals["csrf_token"] = lambda: "test-csrf"
        rendered = env.get_template("role_explainers.html").render(
            data=payload,
            selected_role=None,
            request=type("Req", (), {"path": "/roles"})(),
            session={},
        )
        self.assertIn("Last reviewed: " + payload["last_reviewed"], rendered)
        self.assertIn('id="roleSearchInput"', rendered)
        self.assertIn('id="roleCategorySelect"', rendered)
        self.assertIn("Open Roadmap", rendered)
        self.assertIn("View Skill Gap", rendered)
        self.assertEqual(rendered.count("role-roadmap-link"), payload["total_count"])

    @unittest.skipUnless(_HAS_FLASK, "Flask app dependencies not installed")
    def test_flask_endpoints_work_when_flask_installed(self):
        from routes import create_app

        app = create_app()
        app.config["TESTING"] = True
        with app.test_client() as client:
            r_page = client.get("/roles?q=SQL")
            self.assertEqual(r_page.status_code, 200)
            r_api = client.get("/api/role-explainers?category=Engineering")
            self.assertEqual(r_api.status_code, 200)
            self.assertGreaterEqual(r_api.get_json()["filtered_count"], 3)
            self.assertEqual(client.get("/api/role-explainers/nope").status_code, 404)


if __name__ == "__main__":
    unittest.main()
