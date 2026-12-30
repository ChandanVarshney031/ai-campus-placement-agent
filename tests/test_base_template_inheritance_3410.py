"""Tests enforcing base.html inheritance and allowlist tracking (#3410)."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

from jinja2 import Environment, FileSystemLoader

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from utils.base_template_audit import (  # noqa: E402
    DEFAULT_BASE_TEMPLATE_ALLOWLIST_PATH,
    DEFAULT_TEMPLATES_DIR,
    audit_base_template_inheritance,
    load_base_template_allowlist,
)


def _render_env() -> Environment:
    env = Environment(loader=FileSystemLoader(str(DEFAULT_TEMPLATES_DIR)))
    env.filters["safe_notes"] = lambda v: v or ""
    env.globals["url_for"] = lambda ep, **kw: ("/static/" + kw["filename"]) if ep == "static" else f"/{ep}"
    env.globals["csrf_token"] = lambda: "test-csrf-token"
    env.globals["get_flashed_messages"] = lambda **kw: []
    env.globals["build_report_problem_url"] = lambda **kw: "https://github.com/example/issues/new"
    env.globals["feature_flags"] = {"aptitude": True, "gd_practice": True}
    env.globals["session"] = {}
    env.globals["request"] = type("Req", (), {"path": "/"})()
    env.globals["branding"] = {
        "product_name": "AI Campus Placement Agent",
        "short_name": "AI Campus",
        "primary_color": "#2563eb",
        "footer_text": "© 2026 AI Campus",
    }
    return env


class TestBaseTemplateInheritanceEnforcement(unittest.TestCase):
    """Repository-wide base template inheritance and migration guarantees (#3410)."""

    def test_all_templates_extend_base_or_have_tracked_allowlist_entry(self):
        report = audit_base_template_inheritance()
        self.assertGreater(report.total_templates, 200)
        self.assertGreaterEqual(len(report.extending_templates), 130)
        self.assertTrue(report.ok, msg=report.format_failures())

    def test_allowlist_summary_matches_repository_state(self):
        raw = json.loads(DEFAULT_BASE_TEMPLATE_ALLOWLIST_PATH.read_text(encoding="utf-8"))
        exceptions = load_base_template_allowlist()
        report = audit_base_template_inheritance()
        self.assertEqual(raw["summary"]["total_templates"], report.total_templates)
        self.assertEqual(raw["summary"]["extending_base_template"], len(report.extending_templates))
        self.assertEqual(raw["summary"]["non_extending_tracked"], len(exceptions))
        self.assertEqual(set(exceptions.keys()), set(report.non_extending_templates))

    def test_base_template_provides_shared_head_csrf_skip_link_and_nav(self):
        base_src = (DEFAULT_TEMPLATES_DIR / "base.html").read_text(encoding="utf-8")
        self.assertIn('_theme_head.html', base_src)
        self.assertIn('name="csrf-token"', base_src)
        self.assertIn('href="#main-content"', base_src)
        self.assertIn('class="skip-link"', base_src)
        self.assertIn('id="main-content"', base_src)
        self.assertIn('aria-label="Main navigation"', base_src)

    def test_new_template_bypassing_base_without_allowlist_fails_audit(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = pathlib.Path(tmpdir)
            tpl_dir = root / "templates"
            tpl_dir.mkdir(parents=True)
            (tpl_dir / "base.html").write_text("<html><body>{% block content %}{% endblock %}</body></html>", encoding="utf-8")
            (tpl_dir / "ok_child.html").write_text('{% extends "base.html" %}{% block content %}<p>ok</p>{% endblock %}', encoding="utf-8")
            (tpl_dir / "rogue_page.html").write_text("<!DOCTYPE html><html><head></head><body>Bypass</body></html>", encoding="utf-8")

            allowlist = root / "allowlist.json"
            allowlist.write_text(
                json.dumps(
                    {
                        "exceptions": {
                            "base.html": {
                                "category": "base_template",
                                "reason": "Root base template inherited by child views.",
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            report = audit_base_template_inheritance(templates_dir=tpl_dir, allowlist_path=allowlist)
            self.assertFalse(report.ok)
            self.assertEqual(report.unallowlisted_templates, ["rogue_page.html"])
            self.assertIn("rogue_page.html", report.format_failures())

    def test_stale_allowlist_entry_after_migration_fails_audit(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = pathlib.Path(tmpdir)
            tpl_dir = root / "templates"
            tpl_dir.mkdir(parents=True)
            (tpl_dir / "base.html").write_text("<html><body>{% block content %}{% endblock %}</body></html>", encoding="utf-8")
            (tpl_dir / "migrated.html").write_text('{% extends "base.html" %}{% block content %}Hi{% endblock %}', encoding="utf-8")

            allowlist = root / "allowlist.json"
            allowlist.write_text(
                json.dumps(
                    {
                        "exceptions": {
                            "base.html": {
                                "category": "base_template",
                                "reason": "Root base template inherited by child views.",
                            },
                            "migrated.html": {
                                "category": "legacy_standalone_exception",
                                "reason": "Should have been removed from allowlist after migration.",
                            },
                        }
                    }
                ),
                encoding="utf-8",
            )

            report = audit_base_template_inheritance(templates_dir=tpl_dir, allowlist_path=allowlist)
            self.assertFalse(report.ok)
            self.assertEqual(report.stale_allowlist_entries, ["migrated.html"])

    def test_migrated_templates_render_with_shared_base_features(self):
        env = _render_env()
        cases = [
            ("contributors.html", {"contributors": [{"name": "Alice", "username": "alice", "profile": "https://github.com/alice", "role": "Maintainer"}], "total": 1}),
            ("limitations.html", {"report_problem_url": "https://github.com/example/issues/new"}),
            ("privacy.html", {"feature_usage_counters": [], "feature_usage_enabled": False}),
            ("terms.html", {"terms_version": "1.0", "contact_email": "support@example.edu"}),
            ("security_policy.html", {"policy": {"primary_email": "sec@example.edu", "security_txt_url": "/.well-known/security.txt", "preferred_languages": ["en"], "pgp_fingerprint": None, "response_sla_days": 5}}),
            ("feedback.html", {"metrics": {"avg_rating": 4.8, "total_feedback": 3, "five_star_count": 2, "category_breakdown": []}, "feedback_list": []}),
            ("elevator_pitch.html", {}),
            ("jd_gap_analyzer.html", {}),
            ("regex_sandbox.html", {"max_input_chars": 2000, "presets": []}),
            ("founder_path.html", {"guide": {"title": "Founder Path", "last_reviewed": "2026-12-01", "outcomes_disclaimer": "Outcomes vary.", "overview_sections": [], "decision_checklist": [], "campus_resources": []}, "checklist_state": {"checked_ids": [], "preferred_path": "undecided", "completion_pct": 0, "checked_count": 0, "total_count": 0}}),
            ("internship_stipend.html", {"guide": {"title": "Internship Stipend Guide", "approximate_label": "Approximate", "last_reviewed": "2026-12-01", "stipend_ranges": [], "reasonable_asks": [], "college_rules_note": "Check college rules.", "message_templates": [{"id": "reloc", "label": "Relocation Support", "subject": "Request for travel support", "body": "Hello"}]}, "initial_calc": {"net_monthly_balance": 5000, "outcome_label": "Net Savings", "total_monthly_inflow": 25000, "total_monthly_cost": 20000, "total_duration_net": 10000}}),
            ("linkedin_visual_guide.html", {"guide": {"title": "LinkedIn Visual Guide", "privacy_note": "No upload", "last_reviewed": "2026-12-01", "photo_rules": [], "banner_rules": [], "checklist_items": []}, "checklist_state": {"checked_ids": [], "checked_count": 0, "total_count": 0, "completion_pct": 0}}),
            ("question_detail.html", {"question": {"id": "q1", "question": "What is REST?", "category": "technical", "difficulty": "Medium"}, "history": [], "is_admin": False}),
            ("typing_test.html", {"passages": [{"id": "p1", "title": "Sample", "length_category": "short", "text": "hello world"}], "progress": {"attempts": [], "best_wpm": 0, "avg_accuracy": 0, "total_attempts": 0, "wpm_improvement": 0}}),
            ("admin_company_versions.html", {"company_id": "acme", "company_name": "Acme", "versions": [], "audit_logs": [], "review_enabled": False, "companies": []}),
            ("admin_csp_violations.html", {"data": {"total_hits": 0, "unique_rules": 0, "directives": [], "summary": []}}),
        ]
        for tpl_name, ctx in cases:
            with self.subTest(template=tpl_name):
                html = env.get_template(tpl_name).render(**ctx)
                self.assertIn('name="csrf-token"', html)
                self.assertIn('class="skip-link"', html)
                self.assertIn("prefers-color-scheme: dark", html)
                self.assertEqual(html.count("<main "), 1)
                self.assertEqual(html.count('aria-label="Main navigation"'), 1)

    def test_contributing_md_documents_base_template_allowlist(self):
        text = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("data/base_template_allowlist.json", text)
        self.assertIn("utils/base_template_audit.py", text)
        self.assertIn("audit_base_template_inheritance", text)


if __name__ == "__main__":
    unittest.main()
