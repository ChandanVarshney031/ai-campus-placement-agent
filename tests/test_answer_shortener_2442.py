import unittest
from pathlib import Path
from unittest.mock import patch

from utils.answer_shortener_service import (
    PRESET_CHAR_LIMITS,
    AnswerShortenerError,
    shorten_portal_answer,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

try:
    from routes import create_app  # type: ignore

    _HAS_FLASK_APP = True
except Exception:
    create_app = None
    _HAS_FLASK_APP = False

try:
    import jinja2  # type: ignore

    _HAS_JINJA2 = True
except Exception:
    jinja2 = None
    _HAS_JINJA2 = False


LONG_PORTAL_ANSWER = (
    "To be completely honest, throughout my academic journey I worked hard on backend systems and web tooling. "
    "I engineered a placement analytics REST API using Python, Flask, and PostgreSQL that served "
    "650 students daily and cut manual reporting effort by 45%. "
    "I also automated regression tests in GitHub Actions to keep CI reliability above 99%, "
    "and built a Redis caching layer reducing p95 dashboard latency from 420ms to 95ms. "
    "I am an immediate joiner with a 0-day notice period and open to relocating anywhere in India. "
    "Thank you for your time and consideration."
)


class TestAnswerShortener2442(unittest.TestCase):
    def test_never_exceeds_preset_char_limits_and_preserves_original_text(self):
        self.assertEqual(PRESET_CHAR_LIMITS, (100, 250, 500))
        original_snapshot = str(LONG_PORTAL_ANSWER)

        for limit in PRESET_CHAR_LIMITS:
            res = shorten_portal_answer(
                LONG_PORTAL_ANSWER,
                limit_type="chars",
                limit_value=limit,
                use_ai=False,
            )
            self.assertEqual(res["original_text"], original_snapshot)
            self.assertTrue(res["fits_limit"])
            self.assertLessEqual(len(res["shortened_text"]), limit)
            self.assertEqual(res["method_used"], "rule_based")

    def test_word_limit_never_exceeded_and_reports_removed_points(self):
        for word_limit in (15, 25, 40):
            res = shorten_portal_answer(
                LONG_PORTAL_ANSWER,
                limit_type="words",
                limit_value=word_limit,
                use_ai=False,
            )
            self.assertTrue(res["fits_limit"])
            self.assertLessEqual(len(res["shortened_text"].split()), word_limit)
            self.assertEqual(res["original_text"], LONG_PORTAL_ANSWER)
            self.assertTrue(len(res["removed_points"]) >= 1)

    def test_already_fitting_text_returns_unchanged_without_warnings(self):
        short_answer = "Built a Python Flask API cutting latency by 30%."
        res = shorten_portal_answer(short_answer, limit_type="chars", limit_value=250)
        self.assertTrue(res["already_fits"])
        self.assertEqual(res["shortened_text"], short_answer)
        self.assertEqual(res["removed_points"], [])
        self.assertEqual(res["warnings"], [])

    def test_warns_when_tight_limit_drops_important_facts_or_metrics(self):
        res = shorten_portal_answer(
            LONG_PORTAL_ANSWER,
            limit_type="chars",
            limit_value=100,
            use_ai=False,
        )
        self.assertLessEqual(len(res["shortened_text"]), 100)
        self.assertTrue(len(res["removed_points"]) >= 1)
        self.assertTrue(
            len(res["warnings"]) >= 1,
            "Tight 100-char limit dropping metrics/availability must emit warning",
        )
        combined_warn = " ".join(res["warnings"]).lower()
        self.assertTrue(
            "metric" in combined_warn or "skill" in combined_warn or "availability" in combined_warn
        )

    def test_rule_based_fallback_handles_ai_error_or_oversized_ai_response(self):
        # Case 1: AI raises/unavailable -> falls back to rule-based without failing
        with patch("utils.answer_shortener_service._try_ai_shorten", return_value=None):
            res_err = shorten_portal_answer(
                LONG_PORTAL_ANSWER,
                limit_type="chars",
                limit_value=250,
                use_ai=True,
            )
        self.assertEqual(res_err["method_used"], "rule_based")
        self.assertLessEqual(len(res_err["shortened_text"]), 250)

        # Case 2: AI returns overly long response -> enforced strictly <= limit
        with patch(
            "utils.answer_shortener_service._try_ai_shorten",
            return_value="Word " * 120,
        ):
            res_clamp = shorten_portal_answer(
                LONG_PORTAL_ANSWER,
                limit_type="chars",
                limit_value=100,
                use_ai=True,
            )
        self.assertLessEqual(len(res_clamp["shortened_text"]), 100)
        self.assertTrue(res_clamp["fits_limit"])

    def test_validation_rejects_empty_text_and_out_of_range_limits(self):
        with self.assertRaises(AnswerShortenerError):
            shorten_portal_answer("   ", limit_type="chars", limit_value=100)
        with self.assertRaises(AnswerShortenerError):
            shorten_portal_answer("Valid text here", limit_type="chars", limit_value=5)
        with self.assertRaises(AnswerShortenerError):
            shorten_portal_answer("Valid text here", limit_type="words", limit_value=0)
        with self.assertRaises(AnswerShortenerError):
            shorten_portal_answer("Valid text here", limit_type="paragraphs", limit_value=2)

    def test_template_and_nav_wiring(self):
        tpl = (REPO_ROOT / "templates" / "answer_shortener.html").read_text(encoding="utf-8")
        for marker in (
            "originalAnswerInput",
            "shortenedAnswerOutput",
            "removedPointsList",
            "shortenerWarningsBox",
            "btnCopyShortened",
            "/api/answer-shortener/shorten",
            "100",
            "250",
            "500",
        ):
            self.assertIn(marker, tpl)

        base_tpl = (REPO_ROOT / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('href="/answer-shortener"', base_tpl)

        if _HAS_JINJA2:
            env = jinja2.Environment()
            env.parse(tpl, filename="templates/answer_shortener.html")


@unittest.skipUnless(_HAS_FLASK_APP, "Flask app dependencies not installed")
class TestAnswerShortenerRoutes2442(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
        self.client = self.app.test_client()

    def test_page_and_api_endpoint(self):
        page = self.client.get("/answer-shortener")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Portal Short-Answer Length Shortener", page.data)

        resp = self.client.post(
            "/api/answer-shortener/shorten",
            json={
                "original_text": LONG_PORTAL_ANSWER,
                "limit_type": "chars",
                "limit_value": 250,
                "use_ai": False,
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["fits_limit"])
        self.assertLessEqual(len(data["shortened_text"]), 250)
        self.assertEqual(data["original_text"], LONG_PORTAL_ANSWER)


if __name__ == "__main__":
    unittest.main()
