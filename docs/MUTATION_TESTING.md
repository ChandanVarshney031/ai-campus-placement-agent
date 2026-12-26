# Mutation Testing for Scoring & Resume Parsing (#2440)

High line coverage confirms that code executed during tests, but does **not** verify that assertions actually catch logic bugs (such as off-by-one boundaries, inverted booleans, or dropped arithmetic terms). To measure assertion strength on our critical ATS scoring and resume parsing modules, the repository runs bounded AST-based mutation testing via [`scripts/run_mutation_testing.py`](../scripts/run_mutation_testing.py) and [`utils/mutation_runner.py`](../utils/mutation_runner.py).

---

## Targeted Modules & Recorded Baseline

Target mappings and the recorded baseline live under `[tool.mutation]` in [`pyproject.toml`](../pyproject.toml):

| Module | Category | Mapped Fast Test Suite | Recorded Baseline Score |
| :--- | :--- | :--- | :---: |
| `utils/score_consistency.py` | Scoring | `tests/test_score_consistency.py` | `66.7%` (6 / 9) |
| `utils/ai_score_range_validator.py` | Scoring | `tests/test_ai_score_range_validator.py` | `71.4%` (10 / 14) |
| `utils/resume_heading_normalizer.py` | Parsing | `tests/test_resume_heading_normalization_2073.py` | `32.5%` (13 / 40) |
| `utils/resume_section_parser.py` | Parsing | `tests/test_resume_heading_normalization_2073.py`, `tests/test_resume_fixtures_1991.py` | `20.7%` (6 / 29) |
| `utils/resume_section_completeness.py` | Parsing | `tests/test_resume_fixtures_1991.py` | `4.8%` (1 / 21) |
| **Overall Baseline** | **Scoring & Parsing** | **4 suites (113 mutants in ~24.1s)** | **`31.9%` (36 / 113)** |

### Agreed CI Runtime Limit

- **Runner budget (`pyproject.toml`):** `max_total_seconds = 120.0`, `per_mutant_timeout_seconds = 8.0`, `max_mutants_per_module = 40`.
- **GitHub Actions Job (`mutation-testing` in `.github/workflows/ci.yml`):** `timeout-minutes: 5` and `continue-on-error: true` (informational check posting the report to `$GITHUB_STEP_SUMMARY` and uploading `mutation-report.json` + `mutation-report.md`).

---

## Running Mutation Testing Locally

Using the exact same command as CI (uses only Python's standard library `ast` + `unittest`, requiring no extra packages):

```bash
python scripts/run_mutation_testing.py
```

Write JSON and Markdown reports explicitly (for inspecting every surviving mutant with `file` and `line`):

```bash
python scripts/run_mutation_testing.py \
  --report mutation-report.json \
  --markdown mutation-report.md
```

Adjust mutant cap or time limit for quick local iteration:

```bash
python scripts/run_mutation_testing.py --max-mutants-per-module 20 --max-seconds 60
```

---

## How to Treat Surviving Mutants

Each surviving mutant in the report includes the **file path**, **line number** (`L...`), **mutation operator** (e.g., `cmp_lt_to_lte`, `bool_and_to_or`, `arith_add_to_sub`), and **source line**. Inspect survivors in this priority order:

1. **Missing Edge-Case or Boundary Assertion (Kill with a Test):**
   - When `val < low` mutates to `val <= low` and survives, tests never checked exact boundary values (`0` or `100`).
   - When arithmetic (`+` -> `-`) or a branch boolean (`and` -> `or`) survives, add an assertion checking the exact computed numeric result or failing half of the condition.
2. **Equivalent Mutant (Accept / Leave Unchanged):**
   - Some mutations produce identical behavior across all valid inputs (for example, `if value is None or value == ""` where `""` would immediately trigger `ValueError` in `float(value)` and return `default`).
   - Do **not** obfuscate or twist clean production code just to eliminate an equivalent mutant.
3. **Defensive Redundancy Guard:**
   - Keep explicit safety guards (for example, `len(text) > 120` caps or defensive `isinstance` checks); only expand tests when realistic edge inputs should exercise that path.
4. **Updating the Baseline:**
   - After adding stronger tests that permanently raise the mutation score, update `baseline_score_pct` in `[tool.mutation]` inside `pyproject.toml` and update the table in this document in the same PR.
