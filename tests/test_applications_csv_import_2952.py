"""Tests for Issue #2952: Application Tracker CSV Import with Preview, Mapping, Normalization & Duplicates."""

import importlib.util
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from utils.application_csv_import_service import (
    CANONICAL_STATUSES,
    build_application_import_preview,
    execute_application_import,
    find_application_duplicate,
    normalize_import_date,
    normalize_import_status,
    parse_csv_content,
    suggest_column_mapping,
    summarize_import_preview,
)

FLASK_AVAILABLE = importlib.util.find_spec("flask") is not None


class TestApplicationCsvNormalizationAndParsing(unittest.TestCase):
    def test_normalizes_supported_date_formats(self):
        self.assertEqual(normalize_import_date("2026-04-15"), ("2026-04-15", False))
        self.assertEqual(normalize_import_date("2026/04/15"), ("2026-04-15", True))
        self.assertEqual(normalize_import_date("15/04/2026"), ("2026-04-15", True))
        self.assertEqual(normalize_import_date("04-25-2026"), ("2026-04-25", True))
        self.assertEqual(normalize_import_date("15 Apr 2026"), ("2026-04-15", True))
        self.assertEqual(normalize_import_date("Apr 15, 2026"), ("2026-04-15", True))
        self.assertEqual(normalize_import_date("2026-04-15T14:30:00Z"), ("2026-04-15", True))
        self.assertEqual(normalize_import_date(""), ("", False))

    def test_rejects_invalid_dates_with_clear_error(self):
        with self.assertRaises(ValueError) as ctx:
            normalize_import_date("2026-13-45")
        self.assertIn("Invalid date", str(ctx.exception))

        with self.assertRaises(ValueError):
            normalize_import_date("someday soon")

    def test_normalizes_status_aliases_and_reports_unknown_status(self):
        self.assertEqual(normalize_import_status("Interview"), ("Interview", False))
        self.assertEqual(normalize_import_status(""), ("Applied", False))
        self.assertEqual(normalize_import_status("OA"), ("Assessment", True))
        self.assertEqual(normalize_import_status("online assessment"), ("Assessment", True))
        self.assertEqual(normalize_import_status("Offered"), ("Selected", True))
        self.assertEqual(normalize_import_status("technical round"), ("Interview", True))
        self.assertEqual(normalize_import_status("declined"), ("Rejected", True))

        with self.assertRaises(ValueError) as ctx:
            normalize_import_status("Dreaming About It")
        self.assertIn("Unknown status 'Dreaming About It'", str(ctx.exception))
        for stage in CANONICAL_STATUSES:
            self.assertIn(stage, str(ctx.exception))

    def test_parse_csv_content_rejects_empty_or_header_only(self):
        with self.assertRaises(ValueError):
            parse_csv_content("")
        with self.assertRaises(ValueError):
            parse_csv_content("Company,Role,Status,Date\n")

    def test_suggest_column_mapping_handles_spreadsheet_variants(self):
        headers = ["Employer", "Position", "Stage", "Applied On", "Job Link", "City"]
        mapping = suggest_column_mapping(headers)
        self.assertEqual(mapping["company_name"], "Employer")
        self.assertEqual(mapping["role_title"], "Position")
        self.assertEqual(mapping["status"], "Stage")
        self.assertEqual(mapping["application_date"], "Applied On")
        self.assertEqual(mapping["job_url"], "Job Link")
        self.assertEqual(mapping["location"], "City")


class TestApplicationCsvPreviewAndDuplicates(unittest.TestCase):
    def test_valid_csv_preview_normalizes_dates_and_statuses_and_imports(self):
        csv_text = (
            "Company,Position,Stage,Applied On,Job Link\n"
            "Acme Corp,Backend Intern,OA,15/04/2026,https://acme.example/jobs/1\n"
            "Beta Labs,Data Analyst,Offered,\"Apr 20, 2026\",https://beta.example/jobs/2\n"
        )
        headers, rows = parse_csv_content(csv_text)
        preview = build_application_import_preview(headers, rows, existing_apps=[])
        summary = summarize_import_preview(preview)

        self.assertEqual(summary["total_rows"], 2)
        self.assertEqual(summary["valid_rows"], 2)
        self.assertEqual(summary["invalid_rows"], 0)
        self.assertEqual(summary["duplicate_rows"], 0)
        self.assertEqual(summary["normalized_dates"], 2)
        self.assertEqual(summary["normalized_statuses"], 2)

        self.assertEqual(preview[0]["values"]["status"], "Assessment")
        self.assertEqual(preview[0]["values"]["application_date"], "2026-04-15")
        self.assertEqual(preview[1]["values"]["status"], "Selected")
        self.assertEqual(preview[1]["values"]["application_date"], "2026-04-20")

        saved = []
        result = execute_application_import(preview, save_fn=saved.append)
        self.assertEqual(result["imported"], 2)
        self.assertEqual(result["skipped_duplicates"], 0)
        self.assertEqual(result["skipped_invalid"], 0)
        self.assertEqual(len(saved), 2)

    def test_custom_column_mapping_repreview_fixes_non_standard_headers(self):
        csv_text = (
            "Org Name,Track,Outcome,Timestamp\n"
            "Stripe,SWE New Grad,Applied,2026-05-01\n"
        )
        headers, rows = parse_csv_content(csv_text)
        initial_mapping = suggest_column_mapping(headers)
        self.assertEqual(initial_mapping["company_name"], "")
        initial_preview = build_application_import_preview(headers, rows, initial_mapping, [])
        self.assertIn("Company is required", initial_preview[0]["errors"])
        self.assertIn("Role title is required", initial_preview[0]["errors"])

        custom_mapping = {
            **initial_mapping,
            "company_name": "Org Name",
            "role_title": "Track",
            "status": "Outcome",
            "application_date": "Timestamp",
        }
        remapped_preview = build_application_import_preview(headers, rows, custom_mapping, [])
        self.assertEqual(remapped_preview[0]["errors"], [])
        self.assertEqual(remapped_preview[0]["values"]["company_name"], "Stripe")
        self.assertEqual(remapped_preview[0]["values"]["role_title"], "SWE New Grad")

    def test_bad_rows_report_missing_fields_invalid_dates_and_unknown_statuses(self):
        csv_text = (
            "Company,Role,Status,Date\n"
            ",SDE,Applied,2026-04-01\n"
            "ValidCo,,Interview,2026-04-02\n"
            "BadStatusCo,SDE,Final Boss,2026-04-03\n"
            "BadDateCo,SDE,Applied,99/99/2026\n"
            "CleanCo,ML Intern,Technical Round,05/05/2026\n"
        )
        headers, rows = parse_csv_content(csv_text)
        preview = build_application_import_preview(headers, rows, existing_apps=[])
        summary = summarize_import_preview(preview)

        self.assertEqual(summary["valid_rows"], 1)
        self.assertEqual(summary["invalid_rows"], 4)
        self.assertIn("Company is required", preview[0]["errors"])
        self.assertIn("Role title is required", preview[1]["errors"])
        self.assertTrue(any("Unknown status 'Final Boss'" in err for err in preview[2]["errors"]))
        self.assertTrue(any("Invalid date" in err for err in preview[3]["errors"]))
        self.assertEqual(preview[4]["errors"], [])

        saved = []
        result = execute_application_import(preview, save_fn=saved.append)
        self.assertEqual(result["imported"], 1)
        self.assertEqual(result["skipped_invalid"], 4)
        self.assertEqual(saved[0]["company_name"], "CleanCo")
        self.assertEqual(saved[0]["status"], "Interview")

    def test_duplicate_detection_requires_matching_company_role_and_date(self):
        existing = [
            {
                "id": "app-101",
                "company_name": "Google",
                "role_title": "Software Engineer",
                "application_date": "2026-03-10",
                "job_url": "https://careers.google.com/jobs/101",
            }
        ]

        # Same company, role, AND date -> duplicate (even with different date format)
        same_date = find_application_duplicate(
            existing,
            {"company_name": " google ", "role_title": "Software  Engineer", "application_date": "10/03/2026"},
        )
        self.assertIsNotNone(same_date)
        self.assertEqual(same_date["application_id"], "app-101")
        self.assertEqual(same_date["match_type"], "company_role_date")

        # Same company & role on a DIFFERENT date -> allowed as a distinct application
        diff_date = find_application_duplicate(
            existing,
            {"company_name": "Google", "role_title": "Software Engineer", "application_date": "2026-09-15"},
        )
        self.assertIsNone(diff_date)

        # Same company & role when date is omitted -> matches cleanly for undated rows
        undated = find_application_duplicate(
            existing,
            {"company_name": "Google", "role_title": "Software Engineer", "application_date": ""},
        )
        self.assertIsNotNone(undated)

    def test_duplicates_against_existing_and_within_csv_are_flagged_and_skipped_by_default(self):
        existing = [
            {
                "id": "app-existing-1",
                "company_name": "Razorpay",
                "role_title": "Backend Engineer",
                "application_date": "2026-04-01",
                "job_url": "",
            }
        ]
        csv_text = (
            "Company,Role,Status,Date\n"
            "Razorpay,Backend Engineer,Applied,01/04/2026\n"
            "Atlassian,SDE-1,OA,2026-04-02\n"
            "Atlassian,SDE-1,Applied,02/04/2026\n"
            "Atlassian,SDE-1,Applied,2026-05-02\n"
        )
        headers, rows = parse_csv_content(csv_text)
        preview = build_application_import_preview(headers, rows, existing_apps=existing)
        summary = summarize_import_preview(preview)

        self.assertEqual(summary["duplicate_rows"], 2)
        self.assertEqual(summary["ready_to_import_rows"], 2)

        self.assertEqual(preview[0]["duplicate_source"], "existing")
        self.assertEqual(preview[0]["default_action"], "skip")
        self.assertIsNone(preview[1]["duplicate"])
        self.assertEqual(preview[2]["duplicate_source"], "csv")
        self.assertEqual(preview[2]["default_action"], "skip")
        self.assertIsNone(preview[3]["duplicate"])  # Distinct date!

        saved = []
        result = execute_application_import(preview, save_fn=saved.append)
        self.assertEqual(result["imported"], 2)
        self.assertEqual(result["skipped_duplicates"], 2)
        self.assertEqual([item["application_date"] for item in saved], ["2026-04-02", "2026-05-02"])

    def test_template_contains_remapping_controls_and_default_skip(self):
        template_path = PROJECT_ROOT / "templates" / "application_import.html"
        html = template_path.read_text(encoding="utf-8")
        self.assertIn("Update Preview with Mapping", html)
        self.assertIn('name="mapping_{{ field }}"', html)
        self.assertIn('name="duplicate_action_{{ row.row_number }}"', html)
        self.assertIn('<option value="skip" selected>Skip</option>', html)


@unittest.skipUnless(FLASK_AVAILABLE, "Flask not installed in test environment")
class TestApplicationImportApiRoutes(unittest.TestCase):
    def test_api_preview_and_confirm_routes(self):
        import app as app_module

        app_module.app.config["TESTING"] = True
        with app_module.app.test_client() as client:
            resp = client.post(
                "/api/applications/import/preview",
                json={
                    "csv_content": "Company,Role,Status,Date\nTestCo,Intern,OA,15/04/2026\n",
                },
            )
            self.assertEqual(resp.status_code, 200)
            payload = resp.get_json()
            self.assertTrue(payload["success"])
            self.assertEqual(payload["preview_rows"][0]["values"]["status"], "Assessment")
            self.assertEqual(payload["preview_rows"][0]["values"]["application_date"], "2026-04-15")


if __name__ == "__main__":
    unittest.main()
