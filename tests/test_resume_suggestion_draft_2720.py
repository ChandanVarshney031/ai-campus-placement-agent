"""Unit & integration tests for Interactive Resume Suggestion Draft (#2720)."""

import ast
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from utils.resume_suggestion_draft import build_revised_resume_draft

try:
    import config
    from app import app
    from utils.database import get_analysis_by_id, init_db, save_analysis

    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    app = None
    FLASK_AVAILABLE = False

REPO_ROOT = Path(__file__).resolve().parent.parent

SAMPLE_RESUME = (
    "ALEX SHARMA\n"
    "EXPERIENCE\n"
    "- Worked on backend APIs for student dashboard\n"
    "- Responsible for testing deployment scripts\n"
    "- Engineered Redis cache cutting p95 latency by 40%\n"
)

SAMPLE_SUGGESTIONS = [
    {
        "id": "sug-0",
        "original_bullet": "Worked on backend APIs for student dashboard",
        "suggested_rewrite": "Engineered backend REST APIs in Python powering the student dashboard for [number]+ users",
    },
    {
        "id": "sug-1",
        "original_bullet": "Responsible for testing deployment scripts",
        "suggested_rewrite": "Automated deployment verification scripts reducing release regressions by [X%]",
    },
]


class TestResumeSuggestionDraft2720(unittest.TestCase):
    def test_only_accepted_suggestions_applied_and_original_preserved(self):
        original_copy = str(SAMPLE_RESUME)
        result = build_revised_resume_draft(
            original_text=original_copy,
            suggestions=SAMPLE_SUGGESTIONS,
            decisions={"sug-0": "accepted", "sug-1": "rejected"},
        )

        self.assertFalse(result["original_overwritten"])
        self.assertEqual(result["original_text"], SAMPLE_RESUME)
        self.assertEqual(result["applied_count"], 1)
        self.assertEqual(result["rejected_count"], 1)
        self.assertEqual(result["pending_count"], 0)

        self.assertIn(
            "- Engineered backend REST APIs in Python powering the student dashboard for [number]+ users",
            result["revised_text"],
        )
        # Rejected bullet remains original
        self.assertIn("- Responsible for testing deployment scripts", result["revised_text"])

        applied_changes = [c for c in result["changes"] if c["applied"]]
        self.assertEqual(len(applied_changes), 1)
        self.assertEqual(applied_changes[0]["id"], "sug-0")
        self.assertEqual(applied_changes[0]["line_number"], 3)

    def test_reverting_suggestion_immediately_restores_original_text(self):
        # First accept both
        both = build_revised_resume_draft(
            SAMPLE_RESUME,
            SAMPLE_SUGGESTIONS,
            decisions={"sug-0": "accepted", "sug-1": "accepted"},
        )
        self.assertEqual(both["applied_count"], 2)

        # Revert sug-1 back to pending
        reverted = build_revised_resume_draft(
            SAMPLE_RESUME,
            SAMPLE_SUGGESTIONS,
            decisions={"sug-0": "accepted", "sug-1": "pending"},
        )
        self.assertEqual(reverted["applied_count"], 1)
        self.assertIn("- Responsible for testing deployment scripts", reverted["revised_text"])

    def test_dashboard_template_routes_and_js_module_wiring(self):
        dash_html = (REPO_ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
        for marker in (
            "btn-accept-rewrite",
            "btn-reject-rewrite",
            "btn-revert-rewrite",
            "revisedResumeDraftCard",
            "revisedResumeDraftPreview",
            "btnDownloadRevisedDraftTxt",
            "originalResumeDraftSource",
        ):
            self.assertIn(marker, dash_html)

        analysis_src = (REPO_ROOT / "routes" / "analysis.py").read_text(encoding="utf-8")
        ast.parse(analysis_src)
        self.assertIn("/api/resume/draft/<analysis_id>", analysis_src)
        self.assertIn("/api/resume/draft/<analysis_id>/download", analysis_src)
        self.assertIn("draft_source_payload", analysis_src)

        js_src = (REPO_ROOT / "static" / "js" / "modules" / "resume_suggestion_draft.js").read_text(encoding="utf-8")
        self.assertIn("applyAcceptedSuggestions", js_src)
        self.assertIn("renderHighlightedDraftHtml", js_src)
        self.assertIn("initResumeSuggestionDraft", js_src)

    @unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
    def test_flask_draft_preview_and_plain_text_download_preserve_original(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "draft_test.db")
            with patch.object(config, "DATABASE_PATH", db_path), patch.object(config, "BASE_DIR", tmpdir):
                init_db()
                save_analysis(
                    analysis_id="an_draft_2720",
                    resume_filename="resume.pdf",
                    company_name="Acme",
                    job_description="Backend Engineer",
                    results_dict={"match_score": 78, "extracted_resume_text": SAMPLE_RESUME},
                    resume_text=SAMPLE_RESUME,
                    student_id="default_student",
                )
                app.config["TESTING"] = True
                app.config["ENFORCE_LOGIN_IN_TESTS"] = False
                client = app.test_client()

                resp_dl = client.post(
                    "/api/resume/draft/an_draft_2720/download",
                    json={
                        "original_text": SAMPLE_RESUME,
                        "suggestions": SAMPLE_SUGGESTIONS,
                        "decisions": {"sug-0": "accepted", "sug-1": "rejected"},
                    },
                )
                self.assertEqual(resp_dl.status_code, 200)
                self.assertIn("text/plain", resp_dl.mimetype)
                self.assertIn("attachment;", resp_dl.headers.get("Content-Disposition", ""))
                body = resp_dl.get_data(as_text=True)
                self.assertIn("Engineered backend REST APIs", body)
                self.assertIn("Responsible for testing deployment scripts", body)

                # Confirm DB record's original resume_text is completely unchanged
                stored = get_analysis_by_id("an_draft_2720")
                self.assertEqual(stored["resume_text"], SAMPLE_RESUME)


if __name__ == "__main__":
    unittest.main()
