import json
import pathlib
import tempfile
import unittest

from scripts.run_mutation_testing import main as run_mutation_cli
from utils.mutation_runner import (
    format_mutation_report_markdown,
    generate_mutants_for_source,
    load_mutation_config,
    run_mutation_suite,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


class TestMutationTesting2440(unittest.TestCase):
    def test_generates_single_site_syntax_valid_mutants(self):
        sample_src = """
def score_threshold(val: int, floor: int) -> bool:
    if val >= floor and val <= 100:
        total = val + 5
        return total > 10
    return False
"""
        mutants = generate_mutants_for_source(
            sample_src,
            "utils/sample_scorer.py",
            category="scoring",
            tests=["tests/test_sample_scorer.py"],
            max_mutants=20,
        )
        self.assertGreaterEqual(len(mutants), 4)
        ops = {m.operator for m in mutants}
        self.assertTrue("cmp_gte_to_gt" in ops or "cmp_lte_to_lt" in ops)
        self.assertIn("bool_and_to_or", ops)
        self.assertIn("arith_add_to_sub", ops)
        for m in mutants:
            self.assertEqual(m.file, "utils/sample_scorer.py")
            self.assertGreater(m.line, 0)
            compile(m.mutated_source, m.file, "exec")

    def test_runner_kills_caught_mutants_and_lists_survivors_with_file_and_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "utils").mkdir()
            (root / "tests").mkdir()
            (root / "utils" / "__init__.py").write_text("", encoding="utf-8")
            (root / "utils" / "toy_scorer.py").write_text(
                "\n".join(
                    [
                        "def compute_score(x: int, extra: int = 0) -> int:",
                        "    if x < 0:",
                        "        return 0",
                        "    return x + 10",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            # Test checks `x < 0` on negative and `x + 10` on positive,
            # but does NOT test exact `x == 0`, so `cmp_lt_to_lte` (`x <= 0`) survives!
            (root / "tests" / "test_toy_scorer.py").write_text(
                "\n".join(
                    [
                        "import unittest",
                        "from utils.toy_scorer import compute_score",
                        "class TestToy(unittest.TestCase):",
                        "    def test_basic(self):",
                        "        self.assertEqual(compute_score(-5), 0)",
                        "        self.assertEqual(compute_score(5), 15)",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            report = run_mutation_suite(
                repo_root=root,
                targets=[
                    {
                        "module": "utils/toy_scorer.py",
                        "tests": ["tests/test_toy_scorer.py"],
                        "category": "scoring",
                    }
                ],
                max_mutants_per_module=20,
                per_mutant_timeout_seconds=5.0,
                max_total_seconds=30.0,
                baseline_score_pct=50.0,
            )
            self.assertGreater(report["total_mutants"], 0)
            self.assertGreater(report["killed"], 0)
            self.assertGreater(report["survived"], 0)
            survivor = report["surviving_mutants"][0]
            self.assertEqual(survivor["file"], "utils/toy_scorer.py")
            self.assertIsInstance(survivor["line"], int)
            md = format_mutation_report_markdown(report)
            self.assertIn("utils/toy_scorer.py", md)
            self.assertIn(f"L{survivor['line']}", md)

    def test_pyproject_baseline_ci_and_docs_configured(self):
        cfg = load_mutation_config(REPO_ROOT / "pyproject.toml")
        self.assertGreater(cfg["baseline_score_pct"], 0.0)
        self.assertLessEqual(cfg["max_total_seconds"], 180.0)
        modules = {t["module"] for t in cfg["targets"]}
        self.assertIn("utils/score_consistency.py", modules)
        self.assertIn("utils/resume_section_parser.py", modules)

        ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("mutation-testing:", ci_text)
        self.assertIn("continue-on-error: true", ci_text)
        self.assertIn("timeout-minutes: 5", ci_text)
        self.assertIn("scripts/run_mutation_testing.py", ci_text)

        doc_text = (REPO_ROOT / "docs" / "MUTATION_TESTING.md").read_text(encoding="utf-8")
        self.assertIn("31.9%", doc_text)
        self.assertIn("How to Treat Surviving Mutants", doc_text)
        self.assertIn("python scripts/run_mutation_testing.py", doc_text)

        contrib_text = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("scripts/run_mutation_testing.py", contrib_text)
        self.assertIn("docs/MUTATION_TESTING.md", contrib_text)

    def test_cli_runs_within_budget_and_emits_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            rep_json = pathlib.Path(tmp) / "mut.json"
            rep_md = pathlib.Path(tmp) / "mut.md"
            rc = run_mutation_cli(
                [
                    "--max-mutants-per-module",
                    "2",
                    "--max-seconds",
                    "20",
                    "--report",
                    str(rep_json),
                    "--markdown",
                    str(rep_md),
                ]
            )
            self.assertEqual(rc, 0)
            payload = json.loads(rep_json.read_text(encoding="utf-8"))
            self.assertIn("mutation_score_pct", payload)
            self.assertIn("surviving_mutants", payload)
            self.assertEqual(payload["baseline_score_pct"], 31.9)
            self.assertTrue(rep_md.exists())


if __name__ == "__main__":
    unittest.main()
