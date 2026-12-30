"""Tests for NOTICES generation, CI staleness check, manual review flags, and /notices page (#3398)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from scripts.generate_notices import generate_or_check_notices
from utils import notices_service as ns

REPO_ROOT = Path(__file__).resolve().parents[1]
HAS_FLASK = importlib.util.find_spec("flask") is not None


class TestNoticesGenerationAndPage3398(unittest.TestCase):
    """Verify NOTICES generation, freshness checks, manual-review reporting, and public page."""

    def test_repository_notices_file_is_present_and_up_to_date(self) -> None:
        notices_file = REPO_ROOT / "NOTICES"
        self.assertTrue(notices_file.is_file(), "Repository root NOTICES file must exist")

        exit_code, diff_preview, context = generate_or_check_notices(
            repo_root=REPO_ROOT,
            output_path=notices_file,
            check=True,
        )
        self.assertEqual(exit_code, 0, msg=f"NOTICES out of date:\n{diff_preview}")
        self.assertGreaterEqual(context["counts"]["python"], 10)
        self.assertGreaterEqual(context["counts"]["npm"], 1)
        self.assertGreaterEqual(context["counts"]["datasets"], 100)

    def test_check_mode_fails_when_notices_missing_or_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            (tmp_root / "requirements.txt").write_text("Flask>=3.0.0\n", encoding="utf-8")
            (tmp_root / "data").mkdir()
            (tmp_root / "data" / "sample.json").write_text(
                json.dumps({"source": "Test Portal", "license": "MIT", "last_reviewed": "2026-12-30"}),
                encoding="utf-8",
            )
            out_path = tmp_root / "NOTICES"

            # Missing NOTICES fails --check
            miss_code, miss_msg, _ = generate_or_check_notices(
                repo_root=tmp_root,
                output_path=out_path,
                check=True,
            )
            self.assertEqual(miss_code, 1)
            self.assertIn("Missing notices file", miss_msg)

            # Generate -> --check passes
            gen_code, _, _ = generate_or_check_notices(repo_root=tmp_root, output_path=out_path, check=False)
            self.assertEqual(gen_code, 0)
            ok_code, _, _ = generate_or_check_notices(repo_root=tmp_root, output_path=out_path, check=True)
            self.assertEqual(ok_code, 0)

            # Out-of-date NOTICES fails --check
            out_path.write_text("# Stale notices\n", encoding="utf-8")
            stale_code, stale_diff, _ = generate_or_check_notices(
                repo_root=tmp_root,
                output_path=out_path,
                check=True,
            )
            self.assertEqual(stale_code, 1)
            self.assertIn("Stale notices", stale_diff)

    def test_unrecognized_package_licenses_are_listed_for_manual_review(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            (tmp_root / "requirements.txt").write_text(
                "Flask>=3.0.0\nmystery_unlicensed_pkg==0.9.1\n",
                encoding="utf-8",
            )
            (tmp_root / "data").mkdir()

            def _fake_meta(name: str):
                if name == "mystery_unlicensed_pkg":
                    return ("0.9.1", "UNKNOWN", "")
                return ("3.1.3", "BSD-3-Clause", "https://palletsprojects.com/p/flask/")

            out_path = tmp_root / "NOTICES"
            exit_code, _, context = generate_or_check_notices(
                repo_root=tmp_root,
                output_path=out_path,
                check=False,
                fail_on_unrecognized=True,
                metadata_lookup=_fake_meta,
            )
            self.assertEqual(exit_code, 1)
            review_names = [d.name for d in context["manual_review_dependencies"]]
            self.assertEqual(review_names, ["mystery_unlicensed_pkg"])
            doc_text = out_path.read_text(encoding="utf-8")
            self.assertIn("## Packages Requiring Manual License Review", doc_text)
            self.assertIn("mystery_unlicensed_pkg", doc_text)

    def test_public_notices_template_footer_and_ci_wiring(self) -> None:
        tpl_text = (REPO_ROOT / "templates" / "notices.html").read_text(encoding="utf-8")
        self.assertIn('{% extends "base.html" %}', tpl_text)
        self.assertIn("Open-Source Software &amp; Data Notices", tpl_text)
        self.assertIn("manual_review_dependencies", tpl_text)

        base_text = (REPO_ROOT / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn("url_for('notices_page')", base_text)

        ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("scripts/generate_notices.py --check", ci_text)

    @unittest.skipUnless(HAS_FLASK, "Flask runtime required for live /notices HTTP route tests")
    def test_public_notices_routes_render_notices(self) -> None:
        from flask import Flask
        from routes.analysis import analysis_bp

        test_app = Flask(__name__, template_folder=str(REPO_ROOT / "templates"))
        test_app.config["TESTING"] = True
        test_app.secret_key = "test-notices-secret"
        test_app.register_blueprint(analysis_bp)

        client = test_app.test_client()
        resp = client.get("/notices")
        self.assertEqual(resp.status_code, 200)
        html_body = resp.get_data(as_text=True)
        self.assertIn("Open-Source Software", html_body)

        api_resp = client.get("/api/notices")
        self.assertEqual(api_resp.status_code, 200)
        self.assertTrue(api_resp.get_json()["success"])


if __name__ == "__main__":
    unittest.main()
