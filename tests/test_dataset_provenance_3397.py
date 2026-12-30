"""Tests for dataset provenance metadata validation and backfill (#3397)."""

from __future__ import annotations

from datetime import date
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import validate_dataset_provenance as prov

REPO_ROOT = Path(__file__).resolve().parent.parent


class DatasetProvenanceValidatorTests(unittest.TestCase):
    """Verify provenance extraction, validation, staleness rules, and repo backfill."""

    def test_missing_metadata_fails_and_schemas_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            schemas_dir = data_dir / "schemas"
            schemas_dir.mkdir(parents=True)
            (schemas_dir / "sample.schema.json").write_text("{}", encoding="utf-8")
            (data_dir / "items.json").write_text('{"items": [1, 2]}', encoding="utf-8")
            (data_dir / "notes.md").write_text("# Notes\nBody\n", encoding="utf-8")

            report = prov.validate_all_datasets(
                data_dir,
                max_age_days=180,
                reference_date=date(2026, 12, 30),
            )
            self.assertEqual(report.total_files, 2)
            self.assertEqual(report.error_count, 2)
            self.assertEqual(report.exit_code, 1)
            self.assertTrue(all(not item.ok for item in report.results))

    def test_sidecar_and_inline_and_frontmatter_all_supported(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            sub = data_dir / "formula_sheets"
            sub.mkdir(parents=True)

            # 1. List-root JSON with .meta.yml sidecar
            list_json = data_dir / "list_items.json"
            list_json.write_text('[{"id": 1}]', encoding="utf-8")
            Path(f"{list_json}.meta.yml").write_text(
                'source: "Curated list (https://example.org/docs)"\n'
                'license: "CC-BY-4.0"\n'
                'last_reviewed: "2026-12-20"\n',
                encoding="utf-8",
            )

            # 2. Inline _metadata JSON
            inline_json = data_dir / "inline_meta.json"
            inline_json.write_text(
                json.dumps(
                    {
                        "_metadata": {
                            "source": "Internal curation",
                            "license": "MIT",
                            "last_reviewed": "2026-12-01",
                        },
                        "entries": [],
                    }
                ),
                encoding="utf-8",
            )

            # 3. Markdown with YAML frontmatter
            md_doc = sub / "topic.md"
            md_doc.write_text(
                "---\n"
                "title: Topic\n"
                'source: "Original curriculum notes"\n'
                "license: MIT\n"
                "last_reviewed: 2026-12-10\n"
                "---\n\n# Topic\n",
                encoding="utf-8",
            )

            report = prov.validate_all_datasets(
                data_dir,
                max_age_days=180,
                fail_on_stale=True,
                reference_date=date(2026, 12, 30),
            )
            self.assertEqual(report.total_files, 3)
            self.assertEqual(report.error_count, 0)
            self.assertEqual(report.stale_count, 0)
            self.assertEqual(report.exit_code, 0)

    def test_placeholder_bad_date_and_future_date_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            data_dir.mkdir(parents=True)

            bad_placeholder = data_dir / "placeholder.json"
            bad_placeholder.write_text(
                json.dumps(
                    {
                        "_metadata": {
                            "source": "TODO",
                            "license": "MIT",
                            "last_reviewed": "YYYY-MM-DD",
                        }
                    }
                ),
                encoding="utf-8",
            )

            future_doc = data_dir / "future.json"
            future_doc.write_text(
                json.dumps(
                    {
                        "_metadata": {
                            "source": "Verified source",
                            "license": "MIT",
                            "last_reviewed": "2027-01-15",
                        }
                    }
                ),
                encoding="utf-8",
            )

            report = prov.validate_all_datasets(
                data_dir,
                max_age_days=180,
                reference_date=date(2026, 12, 30),
            )
            self.assertEqual(report.error_count, 2)
            self.assertEqual(report.exit_code, 1)

    def test_staleness_warning_first_vs_fail_on_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            data_dir.mkdir(parents=True)
            stale_file = data_dir / "old_dataset.json"
            stale_file.write_text("[]", encoding="utf-8")
            Path(f"{stale_file}.meta.yml").write_text(
                'source: "Curated archive"\n'
                'license: "MIT"\n'
                'last_reviewed: "2026-01-01"\n',
                encoding="utf-8",
            )

            warn_report = prov.validate_all_datasets(
                data_dir,
                max_age_days=180,
                fail_on_stale=False,
                reference_date=date(2026, 12, 30),
            )
            self.assertEqual(warn_report.stale_count, 1)
            self.assertEqual(warn_report.error_count, 0)
            self.assertEqual(warn_report.exit_code, 0)
            self.assertTrue(warn_report.results[0].warnings)

            strict_report = prov.validate_all_datasets(
                data_dir,
                max_age_days=180,
                fail_on_stale=True,
                reference_date=date(2026, 12, 30),
            )
            self.assertEqual(strict_report.stale_count, 1)
            self.assertEqual(strict_report.error_count, 1)
            self.assertEqual(strict_report.exit_code, 1)
            summary = prov.render_markdown_summary(warn_report)
            self.assertIn("Stale Dataset Warnings", summary)
            self.assertIn("old_dataset.json", summary)

    def test_configurable_max_age_days_from_pyproject_and_env(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DATASET_MAX_AGE_DAYS", None)
            self.assertGreaterEqual(
                prov.get_configured_max_age_days(REPO_ROOT / "pyproject.toml"), 1
            )

        with patch.dict(os.environ, {"DATASET_MAX_AGE_DAYS": "90"}, clear=False):
            self.assertEqual(
                prov.get_configured_max_age_days(REPO_ROOT / "pyproject.toml"), 90
            )

    def test_cli_summary_file_and_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            data_dir = root / "data"
            data_dir.mkdir()
            summary = root / "summary.md"
            target = data_dir / "sample.json"
            target.write_text('{"a": 1}', encoding="utf-8")
            Path(f"{target}.meta.yml").write_text(
                'source: "Curated test"\nlicense: "MIT"\nlast_reviewed: "2026-01-01"\n',
                encoding="utf-8",
            )

            warn_exit = prov.main(
                [
                    "--data-dir",
                    str(data_dir),
                    "--max-age-days",
                    "90",
                    "--reference-date",
                    "2026-12-30",
                    "--summary-file",
                    str(summary),
                ]
            )
            self.assertEqual(warn_exit, 0)
            self.assertIn("sample.json", summary.read_text(encoding="utf-8"))

            strict_exit = prov.main(
                [
                    "--data-dir",
                    str(data_dir),
                    "--max-age-days",
                    "90",
                    "--reference-date",
                    "2026-12-30",
                    "--fail-on-stale",
                ]
            )
            self.assertEqual(strict_exit, 1)

    def test_repository_datasets_all_have_valid_fresh_provenance(self) -> None:
        report = prov.validate_all_datasets(
            REPO_ROOT / "data",
            fail_on_stale=True,
        )
        self.assertGreaterEqual(report.total_files, 140)
        self.assertEqual(report.error_count, 0, msg=prov.render_markdown_summary(report))
        self.assertEqual(report.stale_count, 0)

    def test_ci_workflow_and_contributing_docs_configured(self) -> None:
        ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("validate_dataset_provenance.py", ci_text)

        contributing = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("Dataset Provenance & Review Metadata", contributing)
        self.assertIn("last_reviewed", contributing)
        self.assertIn(".meta.yml", contributing)


if __name__ == "__main__":
    unittest.main()
