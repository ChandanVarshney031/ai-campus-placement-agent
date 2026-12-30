# Test Coverage & Threshold Guide

CI measures test coverage on `agents/` and `utils/` using `pytest-cov` and enforces a minimum line coverage threshold.

## Where the Threshold & Exclusions Live

Both the coverage exclusions and minimum threshold are configured in [`pyproject.toml`](../pyproject.toml):

- `[tool.coverage.run]` (`omit`): Excludes `tests/*`, `scripts/*`, `htmlcov/*`, `backups/*`, `uploads/*`, `docs/*`, `api/index.py`, and `wsgi.py`.
- `[tool.coverage.report]` (`fail_under`): Sets the minimum coverage percentage (currently `65`).

## Running Coverage Locally

```bash
pytest --cov=agents --cov=utils --cov-report=term-missing --cov-report=xml:coverage.xml
python scripts/check_coverage.py --xml coverage.xml --pyproject pyproject.toml
```

## Updating the Threshold

1. Edit `fail_under` under `[tool.coverage.report]` in `pyproject.toml`.
2. Update the coverage badge in `README.md` to match the new threshold.

## Pull Request Reports

On every pull request, CI (`matrix-testing` on Python 3.11) runs `scripts/check_coverage.py`, writes the summary to the GitHub Actions job summary, and posts/updates a **Test Coverage Summary** comment on the pull request. If coverage drops below `fail_under`, the CI check fails.

## Per-Blueprint Coverage Report (#3395)

To keep low-coverage route/blueprint modules visible, [`.github/workflows/blueprint-coverage.yml`](../.github/workflows/blueprint-coverage.yml) runs on pull requests that modify `blueprints/**` or `routes/**`. It groups line coverage per blueprint module, prints a sorted table (lowest coverage first), and lists modules below the threshold as warnings in the CI job summary (`GITHUB_STEP_SUMMARY`).

### Configuring the Blueprint Threshold

The warning threshold defaults to `50.0%` under `[tool.coverage.blueprint_report]` in `pyproject.toml`:

```toml
[tool.coverage.blueprint_report]
threshold = 50.0
exclude = [
    "routes/__init__.py",
    "blueprints/__init__.py",
]
prefixes = ["blueprints/", "routes/"]
```

You can also override the threshold at runtime via `BLUEPRINT_COVERAGE_THRESHOLD` or `--threshold <pct>`.

### Excluding a Blueprint Module

1. Add the module's relative path or glob pattern (for example, `"blueprints/experimental_stub.py"` or `"routes/*_preview.py"`) to `exclude` under `[tool.coverage.blueprint_report]` in `pyproject.toml`, or pass `--exclude <pattern>` / `BLUEPRINT_COVERAGE_EXCLUDE` in CI.
2. Document why the module is excluded (e.g., initialization-only module or thin delegating wrapper).

### Running the Blueprint Coverage Report Locally

```bash
pytest --cov=blueprints --cov=routes --cov-report=xml:blueprint-coverage.xml
python scripts/blueprint_coverage_report.py --xml blueprint-coverage.xml --pyproject pyproject.toml
```
