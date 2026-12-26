"""Unit & integration tests for Internship Stipend Guide & Calculator (#2713)."""

import ast
import json
import tempfile
import unittest
from pathlib import Path

from bs4 import BeautifulSoup

from utils.internship_stipend_service import (
    DATA_FILE_PATH,
    InternshipStipendDataError,
    calculate_stipend_net_balance,
    load_internship_stipend_guide,
)

try:
    from app import app

    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    app = None
    FLASK_AVAILABLE = False

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestInternshipStipendGuide2713(unittest.TestCase):
    def test_guide_data_has_last_reviewed_approximate_labels_and_college_rules(self):
        guide = load_internship_stipend_guide(DATA_FILE_PATH)
        self.assertRegex(guide["last_reviewed"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertTrue(guide["is_approximate"])
        self.assertIn("approximate", guide["approximate_label"].lower())
        self.assertIn("college", guide["college_rules_note"].lower())

        for band in guide["stipend_ranges"]:
            self.assertIn("approximate", band["monthly_range_inr"].lower())

        self.assertGreaterEqual(len(guide["reasonable_asks"]), 3)
        self.assertGreaterEqual(len(guide["message_templates"]), 1)

        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "bad_stipend.json"
            bad_data = dict(guide)
            bad_data["college_rules_note"] = ""
            bad_path.write_text(json.dumps(bad_data))
            with self.assertRaises(InternshipStipendDataError):
                load_internship_stipend_guide(bad_path)

    def test_calculator_computes_net_monthly_gain_and_loss(self):
        gain = calculate_stipend_net_balance(
            monthly_stipend=30000,
            monthly_reimbursement=2000,
            monthly_living_cost=15000,
            monthly_travel_cost=2000,
            one_time_relocation_cost=6000,
            duration_months=2,
        )
        # Inflow 32000; cost = 15000 + 2000 + 3000 = 20000 -> +12000
        self.assertEqual(gain["total_monthly_inflow"], 32000.0)
        self.assertEqual(gain["total_monthly_cost"], 20000.0)
        self.assertEqual(gain["net_monthly_balance"], 12000.0)
        self.assertEqual(gain["outcome"], "gain")
        self.assertEqual(gain["outcome_label"], "Net Monthly Gain")

        loss = calculate_stipend_net_balance(
            monthly_stipend=10000,
            monthly_living_cost=14000,
            monthly_travel_cost=2500,
            one_time_relocation_cost=5000,
            duration_months=2,
        )
        # Inflow 10000; cost = 14000 + 2500 + 2500 = 19000 -> -9000
        self.assertEqual(loss["net_monthly_balance"], -9000.0)
        self.assertEqual(loss["outcome"], "loss")
        self.assertEqual(loss["outcome_label"], "Net Monthly Loss")

    def test_template_editable_controls_and_navigation_links(self):
        html = (REPO_ROOT / "templates" / "internship_stipend.html").read_text(encoding="utf-8")
        soup = BeautifulSoup(html, "html.parser")
        self.assertIsNotNone(soup.find(id="stipendLastReviewedBadge"))
        self.assertIsNotNone(soup.find(id="collegeInternshipRulesNotice"))
        self.assertIsNotNone(soup.find(id="stipendCalculatorForm"))
        self.assertIsNotNone(soup.find(id="calcNetMonthlyValue"))
        self.assertIsNotNone(soup.find(id="editableTemplateSubject"))
        textarea = soup.find(id="editableTemplateBody")
        self.assertIsNotNone(textarea)
        self.assertIsNone(textarea.get("readonly"))
        self.assertIn("Approximate", html)

        bp_src = (REPO_ROOT / "blueprints" / "internship_stipend.py").read_text(encoding="utf-8")
        ast.parse(bp_src)
        routes_init = (REPO_ROOT / "routes" / "__init__.py").read_text(encoding="utf-8")
        self.assertIn("internship_stipend_bp", routes_init)
        self.assertIn("/internship-stipend", (REPO_ROOT / "templates" / "internships.html").read_text(encoding="utf-8"))
        self.assertIn("/internship-stipend", (REPO_ROOT / "templates" / "index.html").read_text(encoding="utf-8"))

    @unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
    def test_flask_stipend_routes_and_calculator_api(self):
        app.config["TESTING"] = True
        client = app.test_client()

        r_page = client.get("/internship-stipend")
        self.assertEqual(r_page.status_code, 200)
        body = r_page.get_data(as_text=True)
        self.assertIn("Approximate", body)
        self.assertIn("Check Your College Internship Rules", body)

        r_calc = client.post(
            "/api/internship-stipend/calculate",
            json={
                "monthly_stipend": 12000,
                "monthly_living_cost": 15000,
                "monthly_travel_cost": 2000,
                "one_time_relocation_cost": 2000,
                "duration_months": 2,
            },
        )
        self.assertEqual(r_calc.status_code, 200)
        calc = json.loads(r_calc.data)["calculation"]
        self.assertEqual(calc["net_monthly_balance"], -6000.0)
        self.assertEqual(calc["outcome_label"], "Net Monthly Loss")


if __name__ == "__main__":
    unittest.main()
