"""Tests for staged analysis progress, screen-reader announcements, failed stage messaging, and noscript fallback (#2944)."""

import importlib.util
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Minimal stubs when running under system Python without Flask/python-dotenv installed.
if "dotenv" not in sys.modules and importlib.util.find_spec("dotenv") is None:
    dotenv_stub = types.ModuleType("dotenv")
    dotenv_stub.load_dotenv = lambda *args, **kwargs: False
    sys.modules["dotenv"] = dotenv_stub

if "flask" not in sys.modules and importlib.util.find_spec("flask") is None:
    flask_stub = types.ModuleType("flask")
    flask_stub.request = types.SimpleNamespace(remote_addr="127.0.0.1", path="/")
    flask_stub.jsonify = lambda *a, **kw: (a, kw)
    flask_stub.flash = lambda *a, **kw: None
    flask_stub.redirect = lambda *a, **kw: None
    flask_stub.url_for = lambda *a, **kw: "/"
    flask_stub.make_response = lambda *a, **kw: None
    flask_stub.render_template = lambda *a, **kw: ""
    flask_stub.session = {}
    flask_stub.current_app = types.SimpleNamespace(config={})
    sys.modules["flask"] = flask_stub

from utils.a11y_progress import (  # noqa: E402
    STAGE_ORDER,
    build_aria_announcement,
    format_stage_failure_message,
)
from utils.async_pipeline import (  # noqa: E402
    ORDERED_STAGE_KEYS,
    ORDERED_STAGE_LABELS,
    _run_analysis_pipeline,
    create_analysis_task,
    resolve_ordered_stage,
)


class TestStagedAnalysisProgress2944(unittest.TestCase):
    """Verifies ordered progress stages, ARIA announcements, failed stage naming, and no-JS fallback."""

    def test_ordered_stages_appear_in_exact_order_in_pipeline_and_template(self):
        expected_labels = [
            "Reading file",
            "Checking structure",
            "Analysing with AI",
            "Building report",
        ]
        self.assertEqual(list(STAGE_ORDER), expected_labels)
        self.assertEqual(
            [ORDERED_STAGE_LABELS[k] for k in ORDERED_STAGE_KEYS],
            expected_labels,
        )

        self.assertEqual(resolve_ordered_stage("step1"), "reading_file")
        self.assertEqual(resolve_ordered_stage("step2"), "checking_structure")
        self.assertEqual(resolve_ordered_stage("step3"), "analysing_ai")
        self.assertEqual(resolve_ordered_stage("step4"), "analysing_ai")
        self.assertEqual(resolve_ordered_stage("step5"), "building_report")
        self.assertEqual(resolve_ordered_stage("step6"), "building_report")

        partial_html = (REPO_ROOT / "templates" / "_staged_progress.html").read_text(encoding="utf-8")
        positions = [partial_html.index(label) for label in expected_labels]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('data-stage-pill="extracting"', partial_html)
        self.assertIn('data-stage-pill="analysing"', partial_html)
        self.assertIn('data-stage-pill="building report"', partial_html)
        self.assertIn('aria-current="step"', partial_html)

        index_html = (REPO_ROOT / "templates" / "index.html").read_text(encoding="utf-8")
        index_positions = [index_html.index(label) for label in expected_labels]
        self.assertEqual(index_positions, sorted(index_positions))
        self.assertIn('data-stage-pill="extracting"', index_html)
        self.assertIn('data-stage-pill="analysing"', index_html)
        self.assertIn('data-stage-pill="building report"', index_html)
        self.assertIn('id="progressLiveAnnouncer"', index_html)
        self.assertIn('aria-live="polite"', index_html)
        self.assertIn("staged_progress.js", index_html)

    def test_screen_reader_announcements_and_failed_stage_messages(self):
        # Stage change during in_progress announces politely
        s1 = build_aria_announcement(
            status="in_progress",
            previous_status="started",
            stage="Checking structure",
            previous_stage="Reading file",
        )
        self.assertTrue(s1["should_announce"])
        self.assertEqual(s1["aria_live"], "polite")
        self.assertEqual(s1["role"], "status")
        self.assertIn("Checking structure", s1["message"])

        # Repeating same stage does not spam screen readers
        same = build_aria_announcement(
            status="in_progress",
            previous_status="in_progress",
            stage="Checking structure",
            previous_stage="Checking structure",
        )
        self.assertFalse(same["should_announce"])

        # Failure announces assertively with exact failed stage name
        fail = build_aria_announcement(
            status="failed",
            previous_status="in_progress",
            failed_stage="Analysing with AI",
            error_message="Model request timed out.",
        )
        self.assertTrue(fail["should_announce"])
        self.assertEqual(fail["aria_live"], "assertive")
        self.assertEqual(fail["role"], "alert")
        self.assertIn("Analysing with AI", fail["message"])
        self.assertIn("Model request timed out.", fail["message"])

        formatted = format_stage_failure_message(
            stage_label="Building report",
            step_label="Building roadmap",
            detail="Could not serialize sections",
        )
        self.assertIn("Building report", formatted)
        self.assertIn("Building roadmap", formatted)
        self.assertIn("Could not serialize sections", formatted)

    def test_pipeline_error_records_which_stage_failed(self):
        task = create_analysis_task("Acme", "resume.pdf", student_id="stu_2944")
        coordinator = MagicMock()
        coordinator.analyze.side_effect = RuntimeError("Gemini gateway timeout")

        with patch("utils.gemini.format_ai_error_for_user", return_value="Service temporarily busy."), patch(
            "utils.gemini.scrub_api_key", side_effect=lambda x: x
        ), patch("utils.gemini.create_safe_fallback_analysis_payload", return_value={}):
            _run_analysis_pipeline(
                task=task,
                coordinator_agent=coordinator,
                save_analysis_func=lambda **kw: None,
                resume_text="Experienced software developer",
                job_description="Backend Developer",
                company_name="Acme",
                resume_filename="resume.pdf",
                analysis_id="aid-2944-fail",
                student_id="stu_2944",
            )

        state = task.to_dict()
        self.assertEqual(state["status"], "error")
        self.assertEqual(state["stage"], "failed")
        self.assertEqual(state["failed_stage"], "Checking structure")
        self.assertEqual(state["failed_stage_key"], "checking_structure")
        self.assertIn("Checking structure", state["error_message"])
        self.assertIn("Checking format", state["error_message"])

        # Step 4 failure specifically blames "Analysing with AI"
        task_ai = create_analysis_task("Acme", "resume.pdf", student_id="stu_2944")
        task_ai.emit(step="step4", agent="SkillGapAgent", message="Finding skill gaps...", progress=65)
        task_ai.emit(step="step4", agent="SkillGapAgent", message="AI quota exceeded", progress=65, status="error")
        ai_state = task_ai.to_dict()
        self.assertEqual(ai_state["failed_stage"], "Analysing with AI")
        self.assertEqual(ai_state["failed_stage_key"], "analysing_ai")

    def test_no_javascript_static_note_present_with_ordered_stages(self):
        for rel in (("templates", "index.html"), ("templates", "_staged_progress.html")):
            html = (REPO_ROOT / Path(*rel)).read_text(encoding="utf-8")
            self.assertIn("<noscript>", html)
            self.assertIn("</noscript>", html)
            noscript_section = html.split("<noscript>", 1)[1].split("</noscript>", 1)[0]
            self.assertIn("JavaScript is", noscript_section)
            self.assertIn("10 to 30 seconds", noscript_section)
            for label in ("Reading file", "Checking structure", "Analysing with AI", "Building report"):
                self.assertIn(f"<li>{label}</li>", noscript_section)

    @unittest.skipUnless(shutil.which("node") is not None, "Node.js not installed")
    def test_js_staged_progress_controller_behavior(self):
        js_path = REPO_ROOT / "static" / "js" / "staged_progress.js"
        script = f"""
        const assert = require("assert");
        require({str(js_path)!r});
        const sp = globalThis.StagedProgress;
        assert.deepStrictEqual(sp.STAGE_ORDER, ["reading_file", "checking_structure", "analysing_ai", "building_report"]);
        assert.strictEqual(sp.resolveStageKey("step1", "in_progress"), "reading_file");
        assert.strictEqual(sp.resolveStageKey("step2", "in_progress"), "checking_structure");
        assert.strictEqual(sp.resolveStageKey("step3", "in_progress"), "analysing_ai");
        assert.strictEqual(sp.resolveStageKey("step5", "in_progress"), "building_report");
        const failMsg = sp.formatFailureMessage("Analysing with AI", "Matching job description", "Timed out");
        assert(failMsg.includes("Analysing with AI"), failMsg);
        assert(failMsg.includes("Timed out"), failMsg);

        const attrs = {{}};
        const fakeEl = {{
          textContent: "",
          setAttribute(k, v) {{ attrs[k] = v; }},
        }};
        const k1 = sp.announceStatus(fakeEl, {{ status: "in_progress", stageKey: "reading_file", stepName: "Reading resume", lastAnnouncementKey: "" }});
        assert.strictEqual(attrs["aria-live"], "polite");
        assert(fakeEl.textContent.includes("Reading file"));
        const k2 = sp.announceStatus(fakeEl, {{ status: "error", stageKey: "analysing_ai", failedStageLabel: "Analysing with AI", stepName: "Finding skill gaps", message: "Upstream error", lastAnnouncementKey: k1 }});
        assert.strictEqual(attrs["aria-live"], "assertive");
        assert.strictEqual(attrs["role"], "alert");
        assert(fakeEl.textContent.includes("Analysing with AI"));
        assert(k2.startsWith("error:"));
        """
        res = subprocess.run(
            ["node", "-e", script],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr or res.stdout)


if __name__ == "__main__":
    unittest.main()
