"""Tests for Issue #2950: Extract PDF URI annotations with display text and reuse in link checks."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from utils.contact_audit_service import audit_contact_details
from utils.header_contact_checker import check_header_contacts
from utils.pdf_link_inspector import (
    audit_pdf_resume_links,
    extract_pdf_uri_annotations,
)
from utils.pdf_reader import (
    extract_pdf_text_and_annotations,
    extract_text_from_pdf,
)
from utils.resume_link_service import analyze_resume_links

FIXTURE_PDF = PROJECT_ROOT / "tests" / "fixtures" / "resumes" / "hidden_hyperlinks_resume.pdf"


class TestPdfHiddenHyperlinks2950(unittest.TestCase):
    def setUp(self):
        self.assertTrue(FIXTURE_PDF.exists(), f"Missing PDF fixture: {FIXTURE_PDF}")

    def test_extracts_uri_annotations_paired_with_display_text_from_fixture(self):
        annotations = extract_pdf_uri_annotations(str(FIXTURE_PDF))
        by_uri = {item["uri"]: item for item in annotations}

        self.assertIn("https://github.com/priyanair", by_uri)
        self.assertIn("https://linkedin.com/in/priyanair", by_uri)
        self.assertIn("https://priyanair.dev", by_uri)

        self.assertEqual(by_uri["https://github.com/priyanair"]["display_text"], "GitHub")
        self.assertEqual(by_uri["https://linkedin.com/in/priyanair"]["display_text"], "LinkedIn")
        self.assertEqual(by_uri["https://priyanair.dev"]["display_text"], "Portfolio")
        self.assertEqual(by_uri["https://github.com/priyanair"]["page"], 1)

    def test_extracted_text_includes_hidden_uris_with_display_labels_and_passes_link_checks(self):
        extracted_bundle = extract_pdf_text_and_annotations(str(FIXTURE_PDF))
        extracted_text = extracted_bundle["text"]

        self.assertIn("https://github.com/priyanair", extracted_text)
        self.assertIn("https://linkedin.com/in/priyanair", extracted_text)
        self.assertIn("https://priyanair.dev", extracted_text)
        self.assertGreaterEqual(len(extracted_bundle["uri_annotations"]), 3)

        # 1. Contact audit must detect valid GitHub & LinkedIn links without missing warnings
        contact_res = audit_contact_details(extracted_text)
        self.assertTrue(contact_res["checks"]["github"]["valid"])
        self.assertTrue(contact_res["checks"]["linkedin"]["valid"])
        self.assertFalse(contact_res["has_warnings"], contact_res["warnings"])

        # 2. Header contact checker must find hidden GitHub & LinkedIn links in header lines
        header_res = check_header_contacts(extracted_text)
        self.assertTrue(header_res["checks"]["github"]["valid"], header_res)
        self.assertTrue(header_res["checks"]["linkedin"]["valid"], header_res)

        # 3. Offline profile link service must detect all hidden profile URLs
        links_res = analyze_resume_links(extracted_text, check_reachability=False)
        detected_urls = {item["url"] for item in links_res["links"]}
        self.assertIn("https://github.com/priyanair", detected_urls)
        self.assertIn("https://linkedin.com/in/priyanair", detected_urls)
        self.assertIn("https://priyanair.dev", detected_urls)

        # 4. PDF link inspector audit must report clickable links with display text and no missing profiles
        pdf_audit = audit_pdf_resume_links(str(FIXTURE_PDF), target_role="Software Engineer")
        self.assertFalse(pdf_audit["has_issues"], pdf_audit)
        self.assertTrue(pdf_audit["has_github"])
        self.assertTrue(pdf_audit["has_linkedin"])
        self.assertEqual(pdf_audit["missing_profiles"], [])
        clickable_by_url = {item["url"]: item for item in pdf_audit["clickable_links"]}
        self.assertEqual(clickable_by_url["https://github.com/priyanair"]["display_text"], "GitHub")
        self.assertEqual(clickable_by_url["https://linkedin.com/in/priyanair"]["display_text"], "LinkedIn")

    def test_annotation_parsing_failure_never_blocks_text_extraction_or_audit(self):
        with patch(
            "utils.pdf_reader.extract_pdf_uri_annotations",
            side_effect=RuntimeError("Simulated /Annots parser crash"),
        ):
            text = extract_text_from_pdf(str(FIXTURE_PDF))
        self.assertIn("Priya Nair", text)
        self.assertIn("NIT Surathkal", text)

        with patch(
            "utils.pdf_link_inspector.extract_pdf_uri_annotations",
            side_effect=RuntimeError("Simulated annotation failure"),
        ):
            audit = audit_pdf_resume_links(str(FIXTURE_PDF), extracted_text=text, target_role="Backend Engineer")
        self.assertIn("summary", audit)

    def test_corrupt_annot_objects_in_pdf_bytes_are_safely_ignored(self):
        corrupt_pdf = (
            b"%PDF-1.3\n"
            b"1 0 obj\n<< /Type /Page /Annots [ 99 0 R ] >>\nendobj\n"
            b"2 0 obj\n<< /Subtype /Link /Rect [ bad rect ] /A << /URI <ZZZZ> >> >>\nendobj\n"
        )
        annotations = extract_pdf_uri_annotations(corrupt_pdf)
        self.assertEqual(annotations, [])


if __name__ == "__main__":
    unittest.main()
