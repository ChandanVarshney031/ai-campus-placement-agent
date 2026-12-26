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

try:
    from utils.analysis_cache import compute_analysis_hash  # noqa: F401
except Exception:
    compute_analysis_hash = None

try:
    from agents.coordinator import CoordinatorAgent  # noqa: F401

    COORDINATOR_AVAILABLE = True
except Exception:
    COORDINATOR_AVAILABLE = False

from utils.i18n import (
    AI_LANGUAGE_NAMES,
    OUTPUT_LANGUAGE_FRAGMENT_PATH,
    SUPPORTED_LOCALES,
    get_ai_language_instruction,
    load_output_language_fragment,
)
from utils.output_language_settings import (
    apply_output_language_instruction,
    get_preferred_output_language,
    get_supported_output_languages,
    normalize_output_language,
    resolve_request_output_language,
    set_preferred_output_language,
)


class OutputLanguagePromptFragmentTests(unittest.TestCase):
    def test_single_reviewed_prompt_fragment_covers_every_supported_language(self):
        self.assertTrue(
            OUTPUT_LANGUAGE_FRAGMENT_PATH.is_file(),
            f"Missing reviewed prompt fragment: {OUTPUT_LANGUAGE_FRAGMENT_PATH}",
        )
        raw_fragment = load_output_language_fragment()
        self.assertIn("LANGUAGE REQUIREMENT:", raw_fragment)
        self.assertIn("numeric scores", raw_fragment.lower())
        self.assertIn("technical terms", raw_fragment.lower())
        self.assertIn("in English", raw_fragment)

        supported = get_supported_output_languages()
        self.assertIn("en", supported)
        for expected in ("hi", "te", "ta", "kn", "ml", "mr", "bn", "gu", "pa", "or", "es"):
            self.assertIn(expected, supported)
            self.assertIn(expected, SUPPORTED_LOCALES)

        # English keeps base system prompt unchanged
        base_prompt = "You are a placement advisor.\nScore strictly from 0-100."
        self.assertEqual(get_ai_language_instruction("en"), "")
        self.assertEqual(apply_output_language_instruction(base_prompt, "en"), base_prompt)

        # Every supported non-English language renders the single reviewed fragment accurately
        for code in SUPPORTED_LOCALES:
            if code == "en":
                continue
            expected_lang_name = AI_LANGUAGE_NAMES.get(code, code)
            constructed = apply_output_language_instruction(base_prompt, code)
            self.assertIn(base_prompt, constructed)
            self.assertIn(f"{expected_lang_name} ({code})", constructed)
            self.assertIn("numeric scores", constructed.lower())
            self.assertIn("technical terms", constructed.lower())
            self.assertIn("in English", constructed)
            # Idempotent: applying again does not duplicate the fragment
            self.assertEqual(
                apply_output_language_instruction(constructed, code).count("LANGUAGE REQUIREMENT:"),
                1,
            )

    def test_prompt_loader_renders_analysis_template_with_language_fragment_for_all_languages(self):
        from utils.prompt_loader import render_prompt

        rendered = render_prompt(
            "analysis",
            company_name="Acme Corp",
            company_details="Target Role: Backend Engineer",
            job_description="Build Python and SQL APIs",
            resume_text="Experienced with Docker and FastAPI",
        )
        for code in SUPPORTED_LOCALES:
            sys_prompt = apply_output_language_instruction(rendered.system_instruction, code)
            if code == "en":
                self.assertNotIn("LANGUAGE REQUIREMENT:", sys_prompt)
            else:
                expected_lang_name = AI_LANGUAGE_NAMES.get(code, code)
                self.assertIn(f"{expected_lang_name} ({code})", sys_prompt)
                self.assertIn("numeric scores", sys_prompt.lower())
                self.assertIn("technical terms", sys_prompt.lower())
            self.assertIn("Backend Engineer", rendered.user_prompt)

    @unittest.skipUnless(COORDINATOR_AVAILABLE, "CoordinatorAgent optional dependencies not installed")
    def test_coordinator_build_analysis_prompts_includes_language_fragment(self):
        agent = CoordinatorAgent.__new__(CoordinatorAgent)
        for code in SUPPORTED_LOCALES:
            sys_inst, user_prompt = agent.build_analysis_prompts(
                resume_text="Built REST APIs in Python",
                company_name="Acme",
                job_description="Need Python and SQL",
                response_language=code,
            )
            self.assertIn("Python", user_prompt)
            if code == "en":
                self.assertNotIn("LANGUAGE REQUIREMENT:", sys_inst)
            else:
                self.assertIn(f"({code})", sys_inst)


class OutputLanguagePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "output_lang_2953.db")

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_language_remembered_in_session_and_db_and_changeable_per_run(self):
        sess = {}
        # Defaults to English
        self.assertEqual(
            get_preferred_output_language(student_id="stu_1", session_store=sess, db_path=self.db_path),
            "en",
        )

        # Explicitly set Hindi -> remembered across session & fresh DB lookup
        set_preferred_output_language(
            "hi", student_id="stu_1", session_store=sess, db_path=self.db_path
        )
        self.assertEqual(sess["preferred_output_language"], "hi")
        self.assertEqual(
            get_preferred_output_language(student_id="stu_1", session_store=None, db_path=self.db_path),
            "hi",
        )

        # Run without explicit value uses remembered 'hi'
        self.assertEqual(
            resolve_request_output_language(
                student_id="stu_1", session_store=sess, explicit_value=None, db_path=self.db_path
            ),
            "hi",
        )

        # Override per run to Tamil ('ta') -> applied & remembered for subsequent runs
        self.assertEqual(
            resolve_request_output_language(
                student_id="stu_1", session_store=sess, explicit_value="ta", db_path=self.db_path
            ),
            "ta",
        )
        self.assertEqual(
            get_preferred_output_language(student_id="stu_1", session_store=None, db_path=self.db_path),
            "ta",
        )

        # Normalization rejects unsupported locales cleanly
        self.assertEqual(normalize_output_language("zz-INVALID"), "en")
        self.assertEqual(normalize_output_language("hi_IN"), "hi")

    @unittest.skipUnless(compute_analysis_hash is not None, "analysis_cache requires Config")
    def test_analysis_cache_hash_distinguishes_output_languages(self):
        h_en = compute_analysis_hash("resume", "jd", "Acme", response_language="en")
        h_hi = compute_analysis_hash("resume", "jd", "Acme", response_language="hi")
        h_ta = compute_analysis_hash("resume", "jd", "Acme", response_language="ta")
        self.assertNotEqual(h_en, h_hi)
        self.assertNotEqual(h_hi, h_ta)


class OutputLanguageSelectorTemplateTests(unittest.TestCase):
    def test_index_template_has_output_language_selector_inside_analysis_form(self):
        tpl_path = os.path.join(ROOT, "templates", "index.html")
        with open(tpl_path, "r", encoding="utf-8") as fh:
            soup = BeautifulSoup(fh.read(), "html.parser")

        form = soup.find("form", {"id": "analysisForm"})
        self.assertIsNotNone(form)
        sel = form.find("select", {"id": "outputLanguageSelect"})
        self.assertIsNotNone(sel)
        self.assertEqual(sel.get("name"), "output_language")


@unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
class OutputLanguageRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.client = self.app.test_client()

    def test_preference_endpoint_and_index_selector_state(self):
        resp = self.client.post(
            "/api/preferences/output-language",
            json={"output_language": "hi"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["output_language"], "hi")

        get_res = self.client.get("/api/preferences/output-language")
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.get_json()["output_language"], "hi")


if __name__ == "__main__":
    unittest.main()
