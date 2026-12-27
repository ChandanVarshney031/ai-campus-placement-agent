import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ADR_DIR = REPO_ROOT / "docs" / "adr"
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


class TestAdrDocs2441(unittest.TestCase):
    def test_template_and_index_exist(self):
        template = (ADR_DIR / "template.md").read_text(encoding="utf-8")
        index = (ADR_DIR / "README.md").read_text(encoding="utf-8")
        for heading in ("## Context", "## Decision", "## Consequences"):
            self.assertIn(heading, template)
        self.assertIn("template.md", index)
        self.assertIn("ADR Index", index)

    def test_at_least_five_adrs_exist_with_required_sections_and_are_indexed(self):
        index = (ADR_DIR / "README.md").read_text(encoding="utf-8")
        adr_files = sorted(
            p for p in ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md") if p.is_file()
        )
        self.assertGreaterEqual(len(adr_files), 5)

        for adr_path in adr_files:
            content = adr_path.read_text(encoding="utf-8")
            for required in ("## Context", "## Decision", "## Consequences"):
                self.assertIn(
                    required,
                    content,
                    f"{adr_path.name} missing required section {required!r}",
                )
            self.assertIn(
                adr_path.name,
                index,
                f"{adr_path.name} must be listed in docs/adr/README.md",
            )

    def test_contributing_and_readme_document_and_link_adrs(self):
        contributing = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("## Architecture Decision Records (ADRs)", contributing)
        self.assertIn("When to Add a New ADR", contributing)
        self.assertIn("docs/adr/template.md", contributing)
        self.assertIn("docs/adr/README.md", contributing)

        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("docs/adr/README.md", readme)

    def test_all_relative_links_inside_adr_docs_resolve(self):
        for md_path in sorted(ADR_DIR.glob("*.md")):
            text = md_path.read_text(encoding="utf-8")
            for raw_target in MD_LINK_RE.findall(text):
                clean = raw_target.split("#", 1)[0].strip()
                if (
                    not clean
                    or clean.startswith(("http://", "https://", "mailto:", "/"))
                    or clean.startswith("YYYY-")
                ):
                    continue
                resolved = (md_path.parent / clean).resolve()
                self.assertTrue(
                    resolved.exists(),
                    f"Broken link {raw_target!r} in {md_path.name}",
                )


if __name__ == "__main__":
    unittest.main()
