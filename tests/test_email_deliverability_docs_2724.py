"""Documentation contract tests for the Email Deliverability Guide (#2724)."""

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
GUIDE_PATH = REPO_ROOT / "docs" / "EMAIL_DELIVERABILITY.md"


class TestEmailDeliverabilityDocs2724(unittest.TestCase):
    def test_guide_covers_spf_dkim_and_dmarc_with_provider_examples(self):
        self.assertTrue(GUIDE_PATH.is_file(), "docs/EMAIL_DELIVERABILITY.md must exist")
        text = GUIDE_PATH.read_text(encoding="utf-8")

        for required_record in ("v=spf1", "v=DKIM1", "_domainkey", "v=DMARC1", "p=none", "p=quarantine", "p=reject"):
            self.assertIn(required_record, text)

        for provider in ("Google Workspace", "Microsoft 365", "Amazon SES", "SendGrid", "Resend", "Mailgun", "Postmark"):
            self.assertIn(provider, text)

    def test_guide_has_free_tools_verification_checklist_and_troubleshooting(self):
        text = GUIDE_PATH.read_text(encoding="utf-8")

        # Free verification checklist items
        self.assertIn("- [ ]", text)
        for free_tool in ("dig ", "MXToolbox", "LearnDMARC", "Mail-Tester", "Google Postmaster Tools"):
            self.assertIn(free_tool, text)

        # Common troubleshooting failure scenarios
        for failure in (
            "Too many DNS lookups",
            "Multiple SPF records",
            "Alignment mismatch",
            "[SIMULATED EMAIL DISPATCH]",
            "PTR",
        ):
            self.assertIn(failure, text)

    def test_email_config_docs_link_to_deliverability_guide(self):
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("docs/EMAIL_DELIVERABILITY.md", readme)

        deploy_guide = (REPO_ROOT / "docs" / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")
        self.assertIn("EMAIL_DELIVERABILITY.md", deploy_guide)
        self.assertIn("NOTIFICATION_SENDER_EMAIL", deploy_guide)

        runbook = (REPO_ROOT / "docs" / "RUNBOOK.md").read_text(encoding="utf-8")
        self.assertIn("EMAIL_DELIVERABILITY.md", runbook)

        env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("docs/EMAIL_DELIVERABILITY.md", env_example)


if __name__ == "__main__":
    unittest.main()
