# Contributing to AI Campus Placement Agent

> 🌐 **Language / भाषा:** **English** | [हिन्दी (Hindi)](CONTRIBUTING.hi.md) &nbsp;|&nbsp; **Project README:** [English](README.md) | [हिन्दी](README.hi.md)

Thank you for your interest in contributing to the AI Campus Placement Agent! We welcome contributions from the community to help improve this open-source project.

## Table of Contents

- [Code of Conduct](#code-of-conduct)
- [System Architecture](#system-architecture)
- [Architecture Decision Records (ADRs)](#architecture-decision-records-adrs)
- [Getting Started](#getting-started)
- [Development Setup](#development-setup)
  - [VS Code Setup](#vs-code-setup)
- [Contributing Guidelines](#contributing-guidelines)
- [Docstring Style & API Documentation](#docstring-style--api-documentation)
- [Prompt Engineering & Versioning](#prompt-engineering--versioning)
- [Reusable Test Data Factories](#reusable-test-data-factories)
- [Test Storage Isolation & Data Folder Guard](#test-storage-isolation--data-folder-guard)
- [Reproducing Random-Order Test Failures](#reproducing-random-order-test-failures-3393)
- [Base Template Inheritance & Allowlist Guard](#base-template-inheritance--allowlist-guard)
- [Contributing Company Interview Preparation Guides](#contributing-company-interview-preparation-guides)
- [Pull Request Process](#pull-request-process)
- [Automated PR & Issue Labeling (#2726)](#automated-pr--issue-labeling-2726)
- [Stale Issue & Pull Request Policy](#stale-issue--pull-request-policy)
- [Release Process & Semantic Versioning](#release-process--semantic-versioning)
- [Reporting Issues](#reporting-issues)

## Code of Conduct

By participating in this project, you agree to abide by our [Code of Conduct](CODE_OF_CONDUCT.md).

## System Architecture

Before submitting code changes or exploring new features, contributors are strongly encouraged to read the [System Architecture Guide](docs/architecture.md). It includes:
- **Request Flow**: From resume upload through parsing, sanitization, AI evaluation, and dashboard rendering.
- **Agent Pipeline**: Specialization of `CoordinatorAgent`, `ResumeAgent`, `RolePrepAgent`, `RoadmapAgent`, and `InterviewAgent`.
- **Interview Lifecycle**: State machine diagram covering session checkpoints, STAR grading, pausing, and transcripts.
- **Relational Schema**: Entity-Relationship (ER) diagram of core database tables (`users`, `analyses`, `interviews`, `job_applications`, `student_profiles`, etc.).

## Architecture Decision Records (ADRs)

Key long-lived architectural choices across storage, AI providers, deterministic evaluation, security, and Flask module boundaries live in the [`docs/adr/`](docs/adr/README.md) directory (indexed in [`docs/adr/README.md`](docs/adr/README.md)).

### When to Add a New ADR

Create a new ADR before or alongside your Pull Request whenever a change alters project-wide structure or cross-cutting guarantees:
- **Storage & Migrations**: Introducing a new database engine, changing session/backup strategies, or modifying tenant-isolation conventions.
- **AI Providers & Orchestration**: Adding new model providers, changing `CoordinatorAgent` / `utils/llm/` contracts, or modifying fallback/determinism policies.
- **Security & Privacy Boundaries**: Changing authentication, CSRF/session cookie rules, PII redaction, encryption, URL validation, or sandbox constraints.
- **Cross-Cutting Application Patterns**: Splitting major subsystems, changing API versioning policies, or adopting new build/runtime dependencies.

*You do **not** need an ADR* for routine bug fixes, single-page UI improvements, unit test additions, documentation typos, or new JSON entries in `data/`.

### How to Write an ADR

1. Copy [`docs/adr/template.md`](docs/adr/template.md) to `docs/adr/NNNN-short-kebab-title.md` using the next sequential number (`0006`, `0007`, etc.).
2. Record the **Context**, **Decision**, **Alternatives Considered**, and **Consequences** (both positive trade-offs and operational caveats).
3. Add a row to the index table in [`docs/adr/README.md`](docs/adr/README.md); if replacing an earlier decision, mark the older ADR `Superseded by [ADR-NNNN](...)`.

## Prompt Engineering & Versioning

All AI prompt templates live in `prompts/*.txt`. Before editing an existing prompt or adding a new one, read the [Central Prompt Reference & Safe Modification Guide](docs/prompts.md) (and the companion [AI Prompt Catalog & Maintenance Guide](docs/PROMPT_CATALOG.md)) for every prompt's purpose, input variables, expected output format, known limitations, source links, safe-editing rules, and regression tests to run.

## Getting Started

### Prerequisites

- Python 3.11 or higher
- pip (Python package manager)
- Git

### Fork and Clone

1. Fork the repository on GitHub
2. Clone your fork locally and add the upstream remote:
   ```bash
   git clone https://github.com/<your-username>/ai-campus-placement-agent.git
   cd ai-campus-placement-agent
   git remote add upstream https://github.com/deepikagandla74/ai-campus-placement-agent.git
   ```

## Development Setup

Quickest option on a fresh clone (or see manual steps below):

```bash
make setup   # creates .venv, installs hashed lockfile & dev tools, copies .env.example -> .env
make run     # starts local app server (python app.py)
make test    # runs pytest with CI defaults
make test-js # runs Vitest + jsdom client-side unit tests (`npm test`)
make lint    # runs flake8 and black --check matching CI
make clean   # removes caches and temporary coverage/build artifacts
```

1. Create and activate a virtual environment:
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # macOS / Linux:
   source .venv/bin/activate
   ```

2. Install hash-verified dependencies (including testing and linting tools):
   ```bash
   python -m pip install --upgrade pip
   pip install --require-hashes --no-deps -r requirements-lock.txt
   pip install -r requirements.txt
   pip install flake8 black isort pytest pytest-cov pre-commit ruff
   ```

### Updating the Dependency Lock File

`requirements-lock.txt` pins exact versions with SHA-256 hashes generated from `requirements.txt` (`pip-tools`), and CI installs with `--require-hashes` after validating it via `utils/lockfile_validator.py`.

Whenever you add, remove, or upgrade a package in `requirements.txt`:

1. Update the requirement constraint in `requirements.txt`.
2. Regenerate `requirements-lock.txt` with hashes using `pip-tools`:
   ```bash
   pip install pip-tools
   pip-compile --generate-hashes --output-file=requirements-lock.txt requirements.txt
   ```
3. Verify the runtime pin and hashed lock file before committing:
   ```bash
   python utils/lockfile_validator.py
   ```
   CI will fail automatically if any requirement in `requirements.txt` is missing from `requirements-lock.txt`, unpinned, or missing `--hash=sha256:...` digests.
4. Refresh the repository third-party [`NOTICES`](NOTICES) file (served publicly at `/notices`) whenever dependencies or dataset attributions change:
   ```bash
   python scripts/generate_notices.py
   python scripts/generate_notices.py --check
   ```

3. Set up pre-commit hooks:
   ```bash
   pre-commit install
   ```

4. Set up environment variables:
   - Copy `.env.example` to `.env`:
     ```bash
     cp .env.example .env
     ```
   - Set `FLASK_SECRET_KEY` and `GEMINI_API_KEY` (optional for offline/unit tests):
     ```env
     FLASK_SECRET_KEY=replace_with_a_long_random_secret
     GEMINI_API_KEY=your_gemini_api_key_here
     ```

5. Populate Synthetic Local Development Data (Optional but Recommended):
   Contributors can populate safe synthetic data to test dashboards, job applications, mock interviews, and reports without creating data manually or needing API keys:
   ```bash
   # Seed an isolated local development database
   python utils/seed_data.py
   # or
   flask seed run

   # Test logins:
   # Student: contributor.demo@seed.local / Password123!
   # Admin:   admin.demo@seed.local / AdminPassword123!
   ```

6. Run the application:
   ```bash
   # Standard development startup (safe default, debug mode disabled):
   python app.py

   # Development startup with debug mode and hot reloading enabled:
   python app.py --debug
   # or
   FLASK_DEBUG=1 python app.py

   # To use the seeded development database:
   # Linux / macOS:
   export DATABASE_PATH="placement_agent_dev.db" && python app.py
   # Windows (PowerShell):
   $env:DATABASE_PATH="placement_agent_dev.db"; python app.py

   # Test production WSGI server locally (Gunicorn, debug mode strictly disabled):
   gunicorn --config gunicorn.conf.py wsgi:app
   ```
   *Note: In development, activating debug mode automatically restricts server host binding to `127.0.0.1` to prevent network exposure. In production environments (`APP_ENV=production`), debug mode is strictly fail-closed (`DEBUG=False`).*

7. Visit `http://127.0.0.1:5000/` in your browser

8. Verify local tests, security scans, and lint checks (matching CI workflow):
   ```bash
   # Run flake8 critical syntax and undefined name checks
   flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics

   # Run automated pytest test suite
   pytest

   # Run Bandit AST static security scan with baseline
   bandit -r . -c .bandit.yaml -b .bandit-baseline.json -lll

   # Run dead code (Vulture) and dependency hygiene (Deptry) baseline checks
   python scripts/check_dead_code.py

   # Run pre-flight diagnostic validators
   python utils/ci_pipeline_validator.py
   python utils/deployment_check.py
   python scripts/validate_api_doc_examples.py

   # Optimize newly added static images (WebP + responsive srcset) and check 100 KB budget
   python scripts/optimize_images.py
   python scripts/optimize_images.py --check --max-bytes 102400 --verify-webp
   ```

   For details on secret scanning (Gitleaks), static AST analysis (Bandit), and managing false positives or baselines, refer to the [Secret Scanning & Static Security Analysis Guide](docs/STATIC_SECURITY_ANALYSIS.md). For Vulture/Deptry baseline management and false positives, see the [Dead Code & Dependency Hygiene Guide](docs/DEAD_CODE_AND_DEPENDENCIES.md).

### VS Code Setup

The repository includes shared, cross-platform workspace defaults in [`.vscode/`](.vscode/) for Windows, macOS, and Linux (without any user-specific paths or secrets):

- [`.vscode/extensions.json`](.vscode/extensions.json): Recommended extensions for Python (`ms-python.python`, `ms-python.vscode-pylance`, `ms-python.debugpy`), formatting/linting (`ms-python.black-formatter`, `ms-python.flake8`, `charliermarsh.ruff`), Prettier, and TOML support. Open the repository in VS Code and click **Install All** when prompted (or run `Extensions: Show Recommended Extensions`).
- [`.vscode/settings.json`](.vscode/settings.json): Automatically discovers `.venv` / `venv` inside the workspace root (`python.venvPath: "${workspaceFolder}"`), activates virtual environments in the integrated terminal, loads `.env`, enables **Test Explorer** with `pytest` (`--no-cov` so single-file runs do not trigger whole-repo coverage thresholds), and matches `pyproject.toml` formatting/linting widths (`black` `100`, `flake8` `127`).
- [`.vscode/launch.json`](.vscode/launch.json): Ready-to-run **Run and Debug** (`Ctrl+Shift+D` / `Cmd+Shift+D`) configurations:
  - **Flask: Run App (Debug)**: Launches `flask run --no-debugger --no-reload --host 127.0.0.1 --port 5000` with `FLASK_APP=app:app`, `APP_ENV=development`, Jinja template debugging enabled, and `.env` loaded. Set breakpoints in Python routes or HTML templates and press `F5`.
  - **Pytest: Run Full Suite**: Runs and debugs `pytest -v --no-cov` with rate limiting disabled.
  - **Pytest: Current File**: Runs and debugs only the currently open test file (`${file}`).

To select your virtual environment explicitly on **Windows, macOS, or Linux**, create `.venv` as shown above, open the Command Palette (`Ctrl+Shift+P` / `Cmd+Shift+P`), and run **Python: Select Interpreter** -> choose the `.venv` interpreter. Copy `.env.example` to `.env` before debugging so `FLASK_SECRET_KEY` and any optional keys load from your local `.env` file.

## Contributing Guidelines

### What Can I Contribute?

We welcome contributions in the following areas:

- **Bug fixes**: Help us squash bugs and improve stability
- **New features**: Propose and implement new placement-related features
- **Documentation**: Improve documentation, add examples, or write tutorials
- **UI/UX improvements**: Enhance the user interface and experience
- **Performance optimizations**: Make the application faster and more efficient
- **Test coverage**: Add tests to improve code reliability

### Working on an Issue

Before starting a substantial change, open or claim an issue and confirm the proposed approach with the maintainers. This helps avoid duplicate work and keeps contributions aligned with the project.

#### Choosing an Issue by Level Label

Filter open [Issues](https://github.com/deepikagandla74/ai-campus-placement-agent/issues) by level and scope labels to match your experience:

| Level Label | Best For | Typical Scope |
|---|---|---|
| `good first issue` / `level: easy` | First-time contributors | Documentation updates, small UI fixes, unit tests, or JSON data additions |
| `level: medium` | Contributors familiar with Python/Flask | New route + service helpers, frontend components, or validation improvements |
| `level: hard` | Experienced contributors | Multi-file architecture changes, security/performance fixes, or AI pipeline updates |

You can also filter by area labels such as `bug`, `enhancement`, `documentation`, `ui`, and `ci/cd`.

Issues intended for new contributors should explain the problem, expected outcome, relevant files or routes, reproduction steps where applicable, and how the change can be verified. Maintainers should label issues by scope and difficulty only when those labels are meaningful and the task is ready to work on.

For NSoC Project Kernel consideration, the project maintainer is responsible for keeping real, well-scoped issues for different experience levels, reviewing pull requests, and helping contributors understand the codebase. These are responsibilities described on the [official NSoC site](https://www.nsoc.in/); they are not a promise of acceptance into the program.

### Development Workflow

1. Create a new branch using a descriptive prefix (`feat/`, `fix/`, `docs/`, `test/`, `refactor/`):
   ```bash
   git checkout -b feat/<issue-number>-short-description
   # or
   git checkout -b fix/<issue-number>-short-description
   ```

2. Make your changes following our coding standards and **Conventional Commit** style (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`):
   - Follow PEP 8 style guidelines
   - Write clear, descriptive commit messages (e.g. `feat(resume): add timeline gap check (#840)`)
   - Add comments for complex logic
   - Update relevant documentation

3. Test your changes thoroughly:
   - Run linter: `flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics`
   - Run tests: `pytest`
   - Run diagnostics: `python utils/ci_pipeline_validator.py` and `python utils/deployment_check.py`
   - Ensure the automated CI workflow will pass without lint errors or test failures
   - Test the specific feature you modified and check for regressions

4. Commit your changes:
   ```bash
   git add .
   git commit -m "Short description of your changes"
   ```

### Coding Standards

- **Python**: Follow PEP 8 style guide
- **HTML/CSS/JS**: Follow modern best practices
- **Comments**: Follow the [Docstring Style & API Documentation](#docstring-style--api-documentation) guidelines for modules, classes, and functions
- **Variable naming**: Use descriptive, meaningful names
- **Error handling**: Include proper error handling and logging

### Docstring Style & API Documentation

We use **Google-style Python docstrings** rendered with **pdoc** and checked by **interrogate** in CI (#1147).

#### Required Style Conventions
- **Modules**: Begin every package module with a concise top-level docstring summarizing its responsibility.
- **Classes & Functions**: Write an imperative one-line summary ending in a period, followed (for non-trivial APIs) by a blank line and `Args:`, `Returns:`, and `Raises:` sections in Google docstring format:
  ```python
  def convert_grade(value: float, from_scale: str = "cgpa_10", multiplier: float = 9.5) -> dict:
      """Convert an academic score across 10-point CGPA, percentage, and 4.0 GPA scales.

      Args:
          value: Input numeric score in the selected scale.
          from_scale: Source scale identifier (``cgpa_10``, ``percentage``, or ``gpa_4``).
          multiplier: University-specific CGPA-to-percentage factor (default ``9.5``).

      Returns:
          Dictionary containing converted values and formula explanation strings.

      Raises:
          GradeConversionError: If the score, scale, or multiplier is outside valid bounds.
      """
  ```
- **Threshold Policy**: `[tool.interrogate].fail-under` in `pyproject.toml` acts as a one-way coverage ratchet — it may only increase as docstring coverage improves and must never be lowered to make CI pass.

#### Running Docstring Checks & Building Docs Locally
```bash
pip install pdoc interrogate

# Check docstring coverage against [tool.interrogate] in pyproject.toml
interrogate agents blueprints db routes utils --config pyproject.toml

# Generate static HTML API/module docs under docs/api/
pdoc --docformat google -o docs/api agents blueprints db routes utils
```

### Database Schema, Data Dictionary & Upgrade Snapshots

All tables, columns, SQL types, constraints, foreign keys, indexes, and sensitive (`PII`) column markings are documented in the [Database Data Dictionary](docs/data-dictionary.md). Whenever you add or alter a table or column, regenerate the dictionary and verify CI freshness:

```bash
python scripts/generate_data_dictionary.py
python scripts/generate_data_dictionary.py --check
```

All schema changes are registered sequentially in `db/migrations.py` (`MIGRATIONS`). To ensure upgrading existing populated databases never breaks or drops data (#1143), SQL schema snapshots with sample rows live under `tests/fixtures/schema_snapshots/` and are verified in CI via `tests/test_migration_upgrade_snapshots.py`.

#### Migration Numbering, Ordering & Idempotency Convention (#3400)

Because parallel pull requests can accidentally reuse the same migration version or leave numbering gaps, follow this convention whenever adding a migration:

1. **Find the next free number**: Run `python scripts/check_migrations.py --next-number` after pulling `upstream/main` to get the next unused 3-digit zero-padded prefix (e.g. `027_your_change`).
2. **Append monotonically in `db/migrations.py` (`MIGRATIONS`)**: New entries must use unique consecutive numbers (`027`, `028`, `029`, ...) and appear in ascending numeric order with no gaps or duplicate prefixes. Historical pre-#3400 merged duplicates (`023`, `024`, `025`) remain frozen in `LEGACY_DUPLICATE_GROUPS` for backward compatibility and must not be reused.
3. **Write idempotent DDL/DML**: Every migration must succeed cleanly if run on an empty database, on previous-version snapshot databases, and when re-executed after partial or full application (`CREATE TABLE IF NOT EXISTS`, `CREATE INDEX IF NOT EXISTS`, guarded `ALTER TABLE ... ADD COLUMN` via `get_table_columns`, `INSERT OR IGNORE`).
4. **Run the CI migration check locally** before pushing (CI fails automatically on duplicates, gaps, out-of-order entries, or non-idempotent migrations and prints conflicting names plus the suggested next free number):
   ```bash
   python scripts/check_migrations.py
   ```

#### Adding a Snapshot When a Release Changes the Schema
1. **Create a pre-upgrade SQL fixture** in `tests/fixtures/schema_snapshots/` (for example, `v021_release_baseline.sql`) before applying the new release's migrations:
   - Include the `schema_migrations` table populated up to the target release's last version (e.g. `021_grade_scale_profile_fields`).
   - Include the legacy `CREATE TABLE` definitions as they existed at that version, plus realistic `INSERT` sample rows across key tables (`users`, `analyses`, `student_profiles`, `job_applications`, etc.).
   - Keep snapshots small, self-contained SQL scripts (avoid committing binary `.db` files).
2. **Register the snapshot in `tests/fixtures/schema_snapshots/snapshots_manifest.json`** with:
   - `"filename"`: The `.sql` filename under `tests/fixtures/schema_snapshots/`.
   - `"starting_version"`: The highest migration version already recorded in that snapshot.
   - `"expected_row_counts"`: Exact row counts that must remain unchanged after upgrading.
   - `"key_record_checks"`: Queries verifying representative sample records remain readable and newly added `ALTER TABLE` columns receive their expected defaults.
3. **Verify locally before opening a PR**:
   ```bash
   pytest tests/test_migration_upgrade_snapshots.py -v
   ```
   The test suite loads every `.sql` snapshot into a fresh temporary SQLite database, runs `db.migrations.run_migrations()`, verifies idempotency, runs `PRAGMA integrity_check` and `PRAGMA foreign_key_check`, and confirms the upgraded table/column sets match a brand-new database.

### Code Formatting, Linting & Pre-Commit Hooks

We enforce consistent code formatting, whitespace hygiene, linting, and secret-scanning checks across the entire codebase using `.pre-commit-config.yaml` (**Black**, **isort**, **Flake8**, **pre-commit-hooks**, and **Gitleaks**). GitHub Actions runs the same hooks in the `pre-commit` CI job so local checks match CI.

#### 1. Setting Up Pre-Commit Hooks
Pre-commit hooks automatically format staged files, trim trailing whitespace, check syntax/YAML, and block accidental API key or private-key commits before they reach the repository:
```bash
# Install pre-commit tool and linters/formatters
pip install pre-commit black isort flake8

# Install the git hook scripts into your local repository (.git/hooks/)
pre-commit install
```

Once installed, `pre-commit` runs automatically on every `git commit` for staged files:
- **Formatter**: `black` and `isort` (`--profile black`)
- **Linter**: `flake8` (configured via `.flake8`)
- **File & Whitespace Hygiene**: `trailing-whitespace`, `end-of-file-fixer`, `check-yaml`, `check-added-large-files`, `check-merge-conflict`, and `debug-statements`
- **Secret Scanning**: `gitleaks` (using `.gitleaks.toml`) and `detect-private-key` to block committed API keys, tokens, or private keys

If any file is modified by a hook or fails linting/secret checks, the commit pauses so you can review the changes, re-stage them (`git add .`), and re-commit.

#### 2. Running Pre-Commit Manually (Matches CI)
You can run the full hook suite locally at any time:
```bash
# Run all pre-commit hooks across all files
pre-commit run --all-files

# Run individual checks matching CI
pre-commit run trailing-whitespace --all-files
pre-commit run end-of-file-fixer --all-files
pre-commit run black --all-files
pre-commit run isort --all-files
pre-commit run flake8 --all-files
pre-commit run detect-private-key --all-files
pre-commit run gitleaks --all-files
```

> **Note:** Never commit `.env` files, real API keys (e.g., `GEMINI_API_KEY`, `OPENAI_API_KEY`), or private keys. Place sample placeholders only in `.env.example` or mocked fixtures inside `tests/` covered by `.gitleaks.toml`.

#### 3. Running Code Formatter (Black & isort)
To format code directly:
```bash
# Auto-format all Python files using Black (line length: 100)
black .
# or using python module:
python -m black .

# Auto-sort and organize imports using isort
isort .
# or using python module:
python -m isort .

# Verify formatting without modifying files (matching CI check)
black --check .
isort --check-only .
```

#### 4. Running Linters (Flake8 & Ruff)
To check for syntax errors, style issues, and cyclomatic complexity:
```bash
# Run Flake8 across the repository (configured via .flake8)
flake8 .
# or using python module:
python -m flake8 .

# Check for critical syntax errors and undefined names
flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics

# Optional: Ultra-fast linting and automatic fixes with Ruff
ruff check .
ruff check --fix .
```

#### 5. Running JavaScript Linting & Formatting (ESLint & Prettier) (#2310)
Client-side vanilla JavaScript under `static/js/` is checked with **ESLint** (`eslint.config.mjs`) and **Prettier** (`.prettierrc.json` / `.prettierignore`). GitHub Actions runs these checks on changed `static/js/**/*.js` files (and full-directory checks when lint configs change) in the `js-lint-and-format` job.

1. Install Node.js (v20+) dependencies once locally:
   ```bash
   npm install
   ```
2. Run ESLint and Prettier formatting checks locally:
   ```bash
   # Lint all custom JavaScript under static/js/
   npm run lint:js

   # Verify Prettier formatting without modifying files
   npm run format:js:check

   # Auto-format JavaScript under static/js/
   npm run format:js
   ```
3. Run checks on specific changed files before committing:
   ```bash
   npx eslint static/js/modules/analysis.js
   npx prettier --check static/js/modules/analysis.js
   ```

> **Note:** Third-party vendored bundles (`static/js/vercel-analytics.js`) are explicitly ignored in `eslint.config.mjs`, and legacy pre-existing files in `.prettierignore` carry documented baseline comments so new or refactored files conform incrementally without large reformat diffs.

### Subresource Integrity (SRI) for Frontend Libraries (#648)

To protect users against Content Delivery Network (CDN) tampering or malicious resource manipulation, **all external scripts and stylesheets loaded in `templates/` must use Subresource Integrity (SRI)**.

#### Requirements for External Resources:
1. **Pinned Version**: URLs must reference an exact semantic version (e.g. `@5.3.0` or `@4.6.1`). Floating tags such as `latest`, major-only specifiers like `@5/`, or unversioned URLs are prohibited.
2. **Integrity Attribute**: Tags must define `integrity="sha384-..."` (or `sha256-` / `sha512-`).
3. **Crossorigin Attribute**: Tags must specify `crossorigin="anonymous"`.
4. **CSP Compatibility**: External hostnames must already be permitted in the Content-Security-Policy (CSP) headers in `routes/__init__.py`. Currently allowed origins include `cdn.jsdelivr.net` and `cdnjs.cloudflare.com`.

#### How to Compute an SRI Hash for a New Library:

When introducing a new library or upgrading an existing one, compute the cryptographic SHA-384 digest of the exact file:

- **Using cURL and OpenSSL (Linux / macOS / Git Bash)**:
  ```bash
  curl -sSL "https://cdn.jsdelivr.net/npm/package@1.2.3/dist/file.min.js" | openssl dgst -sha384 -binary | openssl base64 -A
  ```

- **Using Python**:
  ```bash
  python -c "import urllib.request, hashlib, base64; d = urllib.request.urlopen('https://cdn.jsdelivr.net/npm/package@1.2.3/dist/file.min.js').read(); print('sha384-' + base64.b64encode(hashlib.sha384(d).digest()).decode())"
  ```

- **Using Online Generators**:
  You can also use tools like [SRI Hash Generator](https://www.srihash.org/) or the integrity string provided on [cdnjs.com](https://cdnjs.com/).

#### Example Tag Usage:
```html
<!-- Script -->
<script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"
        integrity="sha384-geWF76RCwLtnZ8qwWowPQNguL3RmwHVBC9FhGdlKrxdiJJigb/j/68SIy3Te4Bkz"
        crossorigin="anonymous"></script>

<!-- Stylesheet -->
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css"
      rel="stylesheet"
      integrity="sha384-9ndCyUaIbzAi2FUVXJi0CjmCapSmO7SnpJef0486qhLnuZ2cdeRhO02iuK6FUUVM"
      crossorigin="anonymous">
```

Run the validator locally to confirm compliance:
```bash
python utils/sri_validator.py
```

### Property-Based Testing with Hypothesis (#692)

To ensure pure functions in the platform (parsers, sanitizers, validators, regional formatters, and scoring engines) handle arbitrary user inputs, Unicode artifacts, boundary values, and extreme numbers without crashing or returning invalid results, we use **[Hypothesis](https://hypothesis.readthedocs.io/)** for property-based testing.

Unlike example-based tests that only check inputs anticipated by developers, property-based tests randomly generate hundreds of permutations (including empty strings, unusual Unicode symbols, ligature characters, extreme numeric values, and special file paths) and automatically shrink any failing input down to the minimal reproducible case.

#### Running Property-Based Tests Locally:
```bash
# Run the complete property-based test suite
pytest tests/test_property_based.py -v

# Run with custom verbosity or statistics
pytest tests/test_property_based.py -v --hypothesis-show-statistics
```

#### How to Add or Extend a Property-Based Test:

When writing or modifying pure utility functions, validators, or calculation logic:

1. **Target Pure Functions**: Focus on functions that take inputs and produce outputs without side-effects (e.g. database transactions or network/API calls).
2. **Define Invariants / Properties**: Identify properties that must hold true for *all* valid or arbitrary inputs:
   - **No Unhandled Crashes**: Function always returns the expected type (`str`, `dict`, `int`) without raising unhandled exceptions on arbitrary strings.
   - **Score Bounds**: Numeric scores (e.g. ATS score, match score, bullet impact) must strictly stay within bounds (e.g. `0 <= score <= 100`).
   - **Determinism**: Repeating the function on the exact same input produces identical output.
   - **Idempotence**: `fn(fn(x)) == fn(x)` (e.g. text normalization, filename sanitization, skill canonicalization).
   - **Length & Security Contracts**: Outputs respect maximum length constraints and strip path traversal / injection markers.
3. **Keep Examples Fast for CI**: Use `@settings(max_examples=40, deadline=None)` or `@settings(max_examples=50, deadline=None)` so the full suite runs in under 10 seconds without slowing down CI.
4. **Capture Failing Examples as Regression Tests**: Whenever Hypothesis identifies an edge case bug (such as `decimals=0` or `NaN`/`Infinity` floats in formatters), fix the underlying function and commit the minimal failing example to `TestHypothesisDiscoveredRegressions` in `tests/test_property_based.py`.

#### Example Property-Based Test Pattern:
```python
from hypothesis import given, settings, strategies as st
from utils.file_validation_service import sanitize_filename

@settings(max_examples=50, deadline=None)
@given(
    raw_name=st.one_of(st.text(max_size=300), st.none()),
    max_length=st.integers(min_value=10, max_value=200)
)
def test_prop_sanitize_filename_invariants(raw_name: str | None, max_length: int):
    clean = sanitize_filename(raw_name, max_length=max_length)
    assert isinstance(clean, str)
    assert 0 < len(clean) <= max_length
    assert "/" not in clean and "\\" not in clean and "\x00" not in clean
    # Idempotent
    assert sanitize_filename(clean, max_length=max_length) == clean
```

### Mutation Testing for Scoring & Parsing (#2440)

Line coverage shows executed lines, not whether assertions actually catch bugs in scoring and parsing logic. To run our bounded AST mutation suite locally (uses only Python stdlib, matching the informational `mutation-testing` CI job):

```bash
python scripts/run_mutation_testing.py
# Or write JSON and Markdown reports listing surviving mutants by file and line:
python scripts/run_mutation_testing.py --report mutation-report.json --markdown mutation-report.md
```

- **Targets & CI Budget**: Configured in `[tool.mutation]` inside `pyproject.toml` (`max_total_seconds = 120.0`, CI `timeout-minutes: 5`, recorded baseline `31.9%`).
- **How to Treat Surviving Mutants**:
  - **Missing assertion / boundary gap**: Write a targeted unit test checking the exact boundary or return value so future regressions fail.
  - **Equivalent mutant** (same observable behavior across all valid inputs): Leave production code clean rather than adding contorted workarounds.
  - See [docs/MUTATION_TESTING.md](docs/MUTATION_TESTING.md) for operator details and baseline updates.

### Reusable Test Data Factories

To keep unit and integration tests concise and consistent without hand-building SQL rows or large JSON dicts, use the factory helpers in [`tests/factories.py`](tests/factories.py) for **students**, **resumes**, **analyses**, and **applications**:

- **Non-persisting payload builders** (`make_student` / `build_student`, `make_resume` / `build_resume`, `make_analysis` / `build_analysis`, `make_application` / `build_application`): return fresh synthetic dictionaries (using RFC 2606 `@example.test` emails and fictitious `555-` phone numbers) with overridable fields and never touch a database.
- **Guarded SQLite-persisting helpers** (`create_student`, `create_resume`, `create_analysis`, `create_application`): insert records into an isolated SQLite `:memory:` connection (`conn=...`), a temporary database path (`db_path=...`), or a test-patched `config.DATABASE_PATH`. Attempting to persist against default or production database targets raises `ProductionDataGuardError`.

#### Example Usage:
```python
from tests.factories import (
    create_analysis,
    create_application,
    create_resume,
    create_student,
    make_analysis,
    make_application,
    make_student,
)

# 1. Pure in-memory payloads with field overrides
student = make_student(id="stu-alice", cgpa=9.1)
analysis_record = make_analysis(
    student["id"],
    company_name="Stripe",
    ats_score=88,
    missing_skills=["Kubernetes"],
)
application_payload = make_application(student["id"], company="Stripe", status="Interview")

# 2. Persisting into an isolated temporary DB or :memory: SQLite connection
create_student(conn=in_memory_conn, id="stu-alice")
create_resume(student["id"], db_path=str(tmp_db), version_label="v2 - Tailored")
create_analysis(student["id"], db_path=str(tmp_db), ats_score=90)
create_application(student["id"], db_path=str(tmp_db), status="Applied")
```

### Test Storage Isolation & Data Folder Guard (#2940)

To prevent tests from overwriting local files or leaking state between runs in `data/`, `uploads/`, `reports/`, or `backups/`, [`tests/conftest.py`](tests/conftest.py) enables two automatic safeguards powered by [`utils/test_storage_guard.py`](utils/test_storage_guard.py):

1. **Per-test path isolation (`isolated_storage_paths`, `autouse=True`)**: Before every test function executes, all configurable storage paths (`config.STORAGE_DIR`, `config.UPLOAD_FOLDER`, `config.REPORT_FOLDER`, `config.BACKUP_DIR`, `config.DATABASE_PATH`, `config.DEV_DATABASE_PATH`, `Config.*`, active `app.config` entries, and corresponding environment variables) are redirected to a clean `tmp_path` directory and restored on teardown. Session-level temp defaults are also seeded before importing `app` or `config`.
2. **Project folder write guard (`guard_project_data_folders`, `scope="session"`, `autouse=True`)**: Captures a snapshot of `data/`, `uploads/`, `reports/`, and `backups/` when the pytest session starts and fails the test session if any test adds or modifies a file inside those project folders.

Tests needing explicit access to the temporary database or folder paths should request `isolated_storage_paths` directly instead of manually patching `config` attributes:

```python
@pytest.fixture
def client(isolated_storage_paths):
    init_db()
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_upload_cleanup(isolated_storage_paths):
    sample_upload = isolated_storage_paths.upload_dir / "sample.pdf"
    sample_upload.write_bytes(b"%PDF-1.4 ...")
```

### Reproducing Random-Order Test Failures (#3393)

To uncover hidden shared state and order dependencies across the test suite, the scheduled workflow [`.github/workflows/random-order-tests.yml`](.github/workflows/random-order-tests.yml) runs `pytest` daily using `pytest-randomly` and publishes the exact seed and reproduction commands in the job summary.

1. **Install `pytest-randomly` locally** (included in the `dev` optional extras in `pyproject.toml`):
   ```bash
   pip install pytest-randomly
   ```
2. **Reproduce the failing CI order** using the `Random Seed` printed in the workflow log or GitHub Step Summary:
   ```bash
   pytest -v --randomly-seed=<SEED> --ignore=tests/test_playwright_student_journey.py
   ```
3. **Verify whether the failure is order-dependent**:
   Run the failing test file by itself (`pytest -v tests/<failing_file>.py`) vs. with the failing seed (`pytest -v --randomly-seed=<SEED> --lf`). If it passes alone but fails under `--randomly-seed=<SEED>`, another test leaked shared state before it.
4. **Fix or track shared-state leaks**:
   - Use `isolated_storage_paths`, `monkeypatch`, or `try/finally` restoration for `app.config`, `config.*`, environment variables, and `sys.modules` stubs.
   - Ensure any new module-level in-memory caches are cleared in `tests/conftest.py` (`reset_shared_app_and_module_state`).
   - If an order-dependent failure cannot be resolved immediately, open a bug issue linking back to the failing seed run and add it to your tracking note.

### Base Template Inheritance & Allowlist Guard (#3410)

All new page templates must start with `{% extends "base.html" %}` and place page markup inside `{% block content %}` (with page scripts inside `{% block scripts %}`) so every route automatically receives `_theme_head.html` theme initialization, the `csrf-token` meta tag, `.skip-link`, consistent navbar/mobile nav, and footer links.

- **Tracked Exceptions**: Non-extending templates (partials/components, transactional emails, error/offline pages, standalone print/embed shells, and tracked legacy standalone pages) are recorded with a category and reason in [`data/base_template_allowlist.json`](data/base_template_allowlist.json).
- **Automated Enforcement**: [`tests/test_base_template_inheritance_3410.py`](tests/test_base_template_inheritance_3410.py) calls `audit_base_template_inheritance()` from [`utils/base_template_audit.py`](utils/base_template_audit.py) and fails CI if a new template omits `{% extends "base.html" %}` without a documented allowlist entry or if stale entries remain after migration.

### Testing forced colors

Turn on a Windows contrast theme or emulate `forced-colors: active` in Chromium DevTools. Using Tab, check that dashboard links, profile inputs, and interview round buttons have a visible focus outline. Confirm status badges still have readable labels and dashboard tables show the score and skill counts. Turn forced colors off and confirm the dashboard chart/table switches still work.

### End-to-End Browser UI Testing with Playwright (#858, #2326)

To guard against integration breakages across HTML templates, frontend JavaScript modules, CSS stylesheets, and backend route workflows, we maintain automated end-to-end (E2E) browser UI smoke tests powered by **[Playwright](https://playwright.dev/python/)**.

The browser test replaces the AI client deterministically via configuration (`LLM_PROVIDER=stub`, `AI_STUB_ENABLED=true`) without external network calls or `GEMINI_API_KEY`, and walks through the entire candidate journey:
1. Student registration with credential validation (`/register`).
2. Authentication and session management (`/login`).
3. Uploading a resume PDF and consenting to AI processing (`/`).
4. Multi-agent evaluation with the stubbed AI response and real-time candidate dashboard rendering (`/dashboard/<analysis_id>`).
5. Downloading generated reports (PDF, Markdown, JSON) in the browser (`/download/<analysis_id>*`).
6. Launching an interactive mock interview session (`/interview/<analysis_id>`).
7. Session termination and secure logout (`/logout`).

#### Running Playwright Tests Locally:

1. **Install Playwright and Pytest Extension**:
   ```bash
   pip install pytest-playwright playwright
   ```

2. **Install Browser Binaries (Chromium)**:
   ```bash
   playwright install chromium
   ```

3. **Execute the E2E Test Suite**:
   ```bash
   LLM_PROVIDER=stub AI_STUB_ENABLED=true pytest tests/test_playwright_student_journey.py -v
   ```

4. **Capture Traces and Screenshots on Failure**:
   ```bash
   pytest tests/test_playwright_student_journey.py -v --tracing=retain-on-failure --screenshot=only-on-failure --output=test-results
   ```

5. **Inspect Test Traces with Playwright Trace Viewer**:
   If a test fails, launch the interactive trace viewer to inspect the visual DOM, console logs, and network events at every step:
   ```bash
   playwright show-trace test-results/.../trace.zip
   ```

### OWASP ZAP Baseline Security Scan (#890)

To ensure that newly contributed routes and templates maintain robust security headers, proper cookie flags, and secure input handling, an automated **OWASP ZAP Baseline Passive Scan** runs in CI and can be executed locally:

```bash
# Run local passive baseline scan
python utils/zap_scanner.py --rules .zap/rules.tsv --report zap-report.html --json zap-report.json

# Or run tests verifying rules and header enforcement
pytest tests/test_zap_baseline_scan.py -v
```

If Docker is available, you can also run the official OWASP ZAP container:
```bash
docker run --rm -v $(pwd):/zap/wrk/:rw -t ghcr.io/zaproxy/zaproxy:stable zap-baseline.py \
  -t http://host.docker.internal:5000 \
  -c .zap/rules.tsv \
  -r zap-report.html
```

For complete details on configuring `.zap/rules.tsv`, reviewing rules, and required written reasons for ignored rules, refer to [docs/ZAP_SECURITY_SCAN.md](docs/ZAP_SECURITY_SCAN.md).

### Strict Content Security Policy (CSP) & Script Nonces (#3409)

Responses enforce a strict `Content-Security-Policy` without `'unsafe-inline'` or `'unsafe-eval'` in `script-src`:

- **Staged Rollout (`CSP_ENFORCEMENT_STAGE`)**: Configured in `config.py` (`"report_only"` emits `Content-Security-Policy-Report-Only` and collects violations at `/api/csp-report`; `"enforce"`, the default, enforces the nonce-based `Content-Security-Policy` header). Top reported violations can be inspected with `utils/csp_report_service.py:get_top_csp_violations()`.
- **No Inline `on*` Attributes or `javascript:` URIs**: Bind DOM listeners with `addEventListener(...)` or reuse declarative `data-csp-*` hooks provided by `static/js/csp_event_handlers.js`.
- **Per-Request Nonce on Inline `<script>` Tags**: Prefer external files under `static/js/`. Any remaining executable inline `<script>` block must include `nonce="{{ csp_nonce() if csp_nonce is defined else '' }}"`.
- **CI Verification**: Run `pytest tests/test_strict_csp_3409.py -v` (or `python3 -m unittest tests.test_strict_csp_3409 -v`) before opening a PR.

### Route Organization & Where to Add New Routes (#553, #2081)

When modifying or adding Blueprint modules under `routes/` or `blueprints/`, pull requests automatically trigger the per-blueprint coverage report (`.github/workflows/blueprint-coverage.yml` / `scripts/blueprint_coverage_report.py`). See [Test Coverage & Threshold Guide](docs/COVERAGE_GUIDE.md#per-blueprint-coverage-report-3395) for configuring the warning `threshold` and excluding a module in `pyproject.toml`.

The application uses an **application factory** (`create_app(config_override=None)` in [`routes/__init__.py`](routes/__init__.py)) and groups endpoints into modular Flask Blueprints under `routes/`. **`app.py` is a thin entry point** exporting `create_app` and `app = create_app()` — never add `@app.route(...)` or `@app.cli.command(...)` definitions directly to `app.py`.

When adding or modifying routes, place them in the matching feature Blueprint (grouped around the five core functional areas plus supporting modules):

- **Resume (`routes/resume.py` -> `resume_bp`, and `routes/analysis.py` -> `analysis_bp`)**: Resume builder, DOCX export, section feedback, resume uploads, ATS scoring, parsed preview, resume diff/comparisons, dashboards, and role skill gaps.
- **Interview (`routes/interview.py` -> `interview_bp`)**: Mock interviews, speech & STAR evaluation, aptitude practice, group discussions, saved question practice, and interview preparation notes.
- **Tracker (`routes/tracker.py` -> `tracker_bp`)**: Job application tracking pipelines, Kanban stages, placement milestones, calendar deadlines, and reminder preferences.
- **Practice (`routes/practice.py` -> `practice_bp`, and `routes/coding_practice.py` -> `coding_practice_bp`)**: Coding practice challenges, spaced repetition, practice history, OA sandbox, bookmarks, and submission tracking.
- **Admin (`routes/admin.py` -> `admin_bp`)**: Administrative AI metrics, Gemini usage tracking, database backups, moderation queue, bulk CSV/invite management, and dev demo reset.
- **Supporting Blueprints**:
  - `routes/auth.py` (`auth_bp`): Authentication, login/logout, registration, two-factor auth (2FA), session lifecycle, password recovery.
  - `routes/jobs.py` (`jobs_bp`): Job recommendations, company profiles, internship feeds, GitHub/LinkedIn profile analyzers.
  - `routes/reports.py` (`reports_bp`): PDF reports, outreach generator, certificates, skills gap downloads, watermarking, and read-only report sharing.
  - `routes/api.py` (`api_bp`): Shared/utility endpoints (health checks, system status, i18n translations, walkthroughs).
  - `routes/common.py`: Shared constants (`APPLICATION_STAGES`, `WALKTHROUGH_STEPS_CATALOG`, caches), agent instances, and helper functions.

Use the Blueprint decorator for your area (e.g. `@resume_bp.route("/path")`, `@interview_bp.route("/path")`, `@tracker_bp.route("/path")`, `@practice_bp.route("/path")`, `@admin_bp.route("/path")`) rather than `@app.route(...)`. Endpoints remain backwards-compatible across templates and tests through `url_build_error_handler` and bare endpoint aliases.

For isolated tests or custom app configurations, instantiate an app with `create_app({"TESTING": True, ...})` (or use the `app` / `app_factory` / `client` fixtures in [`tests/conftest.py`](tests/conftest.py)).

### Blueprint Completeness Audit (#3402)

Every Flask blueprint in `blueprints/` or `routes/` is checked on pull requests by [`.github/workflows/blueprint-completeness.yml`](.github/workflows/blueprint-completeness.yml) (`python scripts/audit_blueprints.py`) for four requirements:

1. **Test module (`test_module`)**: A matching test suite in `tests/test_*.py` exercising the blueprint.
2. **Base template (`base_template`)**: At least one rendered template under `templates/` using `{% extends "base.html" %}`.
3. **Navigation or feature registry (`nav_or_registry`)**: Registered in [`utils/tools_registry.py`](utils/tools_registry.py) (`TOOLS_REGISTRY`) or linked from [`templates/base.html`](templates/base.html).
4. **Documentation (`docs_entry`)**: Mentioned in `docs/*.md`, `README.md`, or `CONTRIBUTING.md`.

Known legacy/API-only exceptions live in one file — [`data/blueprint_audit_exceptions.json`](data/blueprint_audit_exceptions.json) — with explicit reasons. See [docs/BLUEPRINT_COMPLETENESS_CHECK.md](docs/BLUEPRINT_COMPLETENESS_CHECK.md) for the full how-to-fix checklist and local commands (`python scripts/audit_blueprints.py`).

## Contributing Company Interview Preparation Guides

We welcome contributions of new company interview guides, hiring process breakdowns, commonly asked questions, and verified campus recruitment criteria.

> **No Code Changes Required:** For a step-by-step walkthrough with copy-pasteable example entries, source expectations, and validation commands, see [docs/CONTRIBUTING_COMPANY_GUIDE.md](docs/CONTRIBUTING_COMPANY_GUIDE.md).

### Company Data Locations

Company data is stored as JSON in the `data/` directory:
- **`data/companies.json`**: Comprehensive recruitment and hiring guide profiles keyed by canonical company name.
- **`data/company_interview_prep.json`**: Interview preparation guides, typical rounds, and tested topics.
- **`data/company_contribution_template.json`**: A reference template showing the exact JSON format for submitting a new company profile.

### How to Add a New Company

Follow these steps to add a company profile safely to `data/companies.json`:

1. **Choose a unique canonical company name** (names are checked case-insensitively across `data/companies.json`, so `"Stripe"` and `"stripe"` will collide and fail CI).
2. **Add an entry in alphabetical order** to [`data/companies.json`](data/companies.json) using this template (all 12 required fields must be present and non-empty, and unknown/misspelled keys are rejected because [`data/schemas/company.schema.json`](data/schemas/company.schema.json) enforces `"additionalProperties": false`):

```json
  "ExampleCorp": {
    "overview": "ExampleCorp builds cloud developer tools and distributed data platforms.",
    "hiring_process": "Online Assessment -> Technical Interview 1 -> Technical Interview 2 -> HR Interview.",
    "technical_rounds": "Covers Data Structures, Algorithms, SQL, and REST API design.",
    "hr_rounds": "Focuses on ownership, teamwork, and situational behavioral questions.",
    "frequent_topics": [
      "Arrays & HashMaps",
      "Trees & Graphs",
      "SQL Queries & Indexing"
    ],
    "required_skills": [
      "Python or Java",
      "Data Structures & Algorithms",
      "Relational Databases"
    ],
    "prep_tips": "Practice medium coding problems, review SQL joins, and walk through trade-offs clearly.",
    "eligibility": "Minimum 6.5 CGPA with no active backlogs; open to CS, IT, and ECE graduates.",
    "last_updated": "2026-12-01",
    "source": "ExampleCorp Careers Portal (https://careers.examplecorp.com/students)",
    "source_name": "ExampleCorp Careers Portal",
    "source_url": "https://careers.examplecorp.com/students",
    "min_cgpa": 6.5,
    "max_backlogs": 0,
    "branches": ["CS", "IT", "ECE"],
    "eligibility_source": "ExampleCorp Campus Drive Guidelines",
    "is_verified": false,
    "verification_status": "pending",
    "verified_by": null
  }
```

3. **Run the strict validator locally before opening a PR** (the same gate runs automatically in CI under `.github/workflows/ci.yml` and fails the build on invalid, misspelled, or duplicate entries):

```bash
python scripts/validate_company_data.py --strict
```

### Schema Requirements

When contributing or updating a company entry, make sure all required fields are present and properly typed according to the formal JSON Schema in [`data/schemas/company.schema.json`](data/schemas/company.schema.json) (#855, #1497):

#### 1. Hiring Guide Profiles (`data/companies.json`)
- `overview` (`string`, required): Summary of the company, engineering culture, and work domains (minimum 10 characters).
- `hiring_process` (`string`, required): Step-by-step description of recruitment stages (e.g. Online Assessment -> Technical -> Managerial -> HR).
- `technical_rounds` (`string`, required): Breakdown of coding, system design, or domain-specific questions asked.
- `hr_rounds` (`string`, required): Behavioral and cultural round expectations.
- `frequent_topics` (`list` of non-empty `string`s, required): Core topics commonly tested (e.g. `["DSA", "System Design", "SQL"]`). Must not be empty.
- `required_skills` (`list` of non-empty `string`s, required): Essential technical and soft skills. Must not be empty.
- `prep_tips` (`string`, required): Actionable advice for students preparing for this company's hiring drive.
- `eligibility` (`string`, required): CGPA cutoffs, allowed backlogs, and eligible academic branches.
- `last_updated` (`string`, required): Revision date in strict ISO 8601 calendar format (`YYYY-MM-DD`, e.g. `2026-11-20`).
- `source` (`string`, required): Attribution summary of the reference source or careers portal (e.g. `Google Careers (https://careers.google.com)`).
- `source_name` (`string`, required): Name of the reference source or careers portal (e.g. `Google Careers`).
- `source_url` (`string`, required): Canonical URL starting with `http://` or `https://` with a valid domain.
- `min_cgpa` (`number | null`, optional): Minimum CGPA threshold (`0` to `10`, e.g. `6.5` or `7.0`).
- `max_backlogs` (`integer | null`, optional): Maximum allowed active backlogs (`>= 0`, e.g. `0`).
- `branches` (`list` of non-empty `string`s, optional): Allowed branches (e.g. `["All"]` or `["CS", "IT", "ECE"]`).
- `eligibility_source` (`string | null`, optional): Source note for the eligibility criteria.
- `is_verified` (`boolean`, optional): Whether the profile has been verified against official sources.
- `verification_status` (`string`, optional): Must be one of `"verified"`, `"pending"`, or `"unverified"`.
- `verified_by` (`string | null`, optional): Team or maintainer who verified the profile.

> **Note on Unique Names & Typos**: Company names must be unique (case-insensitively), and unknown/misspelled field names are disallowed (`"additionalProperties": false`). Duplicate JSON keys, duplicate company names, missing required fields, or misspelled keys will fail the automated CI check (`python scripts/validate_company_data.py --strict`).

#### 2. Interview Prep Profiles (`data/company_interview_prep.json`)
- `company_name` (`string`): Display name of the company.
- `typical_rounds` (`list` of non-empty `string`s): Ordered list of interview stages.
- `commonly_tested_topics` (`list` of non-empty `string`s): Key technical domains tested.
- `preparation_tips` (`list` of non-empty `string`s): Specific tips for candidates.
- `last_updated` (`string`): Revision date in strict ISO 8601 calendar format (`YYYY-MM-DD`).
- `source` (`string`): Attribution summary of the official careers portal or campus interview reports.

### Running the Schema & Company Data Validator

Before opening a pull request that modifies or adds company data, run the automated CI validation test to ensure there are no syntax errors, missing fields, duplicate company names, or broken URLs:

```bash
# Run the companies.json schema validation test
pytest tests/test_companies_schema.py

# Validate standard company data files in data/
python utils/company_data_validator.py

# Or run using the scripts runner
python scripts/validate_company_data.py

# Or run via Flask CLI
flask validate-company-data
```

#### Advanced Validator Options:

- **Check specific files or custom contributor submissions**:
  ```bash
  python scripts/validate_company_data.py path/to/my_company.json
  ```
- **Perform live URL verification** (confirms that links are reachable over HTTP/HTTPS):
  ```bash
  python scripts/validate_company_data.py --live
  ```
- **Strict mode** (treats warnings as fatal errors):
  ```bash
  python scripts/validate_company_data.py --strict
  ```
- **Structured JSON output** (useful for CI and pre-commit automation):
  ```bash
  python scripts/validate_company_data.py --json
  ```
- **Quiet mode** (only reports errors when validation fails):
  ```bash
  python scripts/validate_company_data.py --quiet
  ```

### Understanding Validator Error Output

The validator pinpoints the exact file, company, and field name for each issue so you can resolve it quickly:

```text
[FAIL] data/companies.json (Errors: 1, Warnings: 0):
  1. File   : data/companies.json
     Company: [ExampleCorp]
     Field  : 'source_url'
     Type   : invalid_url
     Issue  : Invalid URL in 'source_url': Invalid scheme 'ftp'. URL must start with http:// or https://.
     Value  : 'ftp://example.com'
     Remedy : Provide a valid canonical URL starting with http:// or https:// with a valid domain name.
```

## Contributing Learning Resources (#885)<a id="suggest-resource"></a>

To help students learn effectively without losing time searching or paying for resources, the project provides a curated free learning resources catalog in `data/learning_resources.json`.

### How It Works
- Resources are mapped by technical skill (e.g. `Python`, `Docker`, `SQL`, `React`, `System Design`).
- Under each skill gap in the analysis dashboard and inside roadmap weeks, students receive matching curated free resources.
- Students can track progress by marking each resource as **To Do**, **Started**, or **Done**.

### Guidelines for Suggesting a Resource
1. **Free Only**: All suggested resources must be 100% free (no paywalls, required credit cards, or trial-only locks).
2. **HTTPS Only**: Links must use strict `https://` schemes.
3. **High Quality**: Documentation, interactive tutorials, reputable video playlists, or open-source guides.
4. **Required Fields**:
   - `id`: Lowercase identifier with hyphens (e.g., `py-official-tutorial`).
   - `title`: Clear title of the resource.
   - `link`: Direct canonical HTTPS link.
   - `type`: One of `documentation`, `tutorial`, `interactive`, `video`, `book`, or `course`.
   - `estimated_hours`: Positive number indicating estimated study time.
   - `review_note`: Concise peer review note explaining why this resource is valuable.
5. **Schema Validation**: All resources are validated against `data/schemas/learning_resources.schema.json` in automated CI tests (`tests/test_learning_resources_schema.py`).

### Checking External Resource Links (#1799)

Run `scripts/check_resource_links.py` to verify that external URLs in `data/*.json` (roadmaps, learning resources, company career pages, certifications, and campus jobs) still return HTTP `200 OK`:
```bash
# Check all URLs under data/ with retries and backoff
python scripts/check_resource_links.py

# Check specific files or emit JSON output
python scripts/check_resource_links.py --files data/learning_resources.json --retries 3 --json
```

- **Retries & Temporary Network Errors**: Requests attempt `HEAD` (falling back to `GET` on `403`/`405`/`501`) with exponential backoff retries. Temporary network failures (timeouts, DNS glitches, `429`, `5xx`) are logged in the Job Summary as non-fatal and do not fail PRs unless `--strict` is specified. Confirmed non-200 URLs (e.g. `404`/`410`) appear in the **Broken Links** summary table.
- **CI Schedule & Triggers**: `.github/workflows/resource-link-check.yml` runs weekly (`cron: '0 6 * * 1'`) and on `push`/`pull_request` changes to `data/**/*.json`, writing broken-link tables directly to the GitHub Actions Job Summary (`GITHUB_STEP_SUMMARY`).
- **How to Ignore a URL**: Add exact URLs or glob patterns to `.link-check-ignore` at the repository root (lines starting with `#` are comments), or pass `--ignore-url <pattern>` on the CLI:
  ```text
  # Exact URL ignore
  https://example.com/some-bot-protected-page

  # Glob pattern ignore
  https://*.example.com/careers/*
  ```

### Dataset Provenance & Review Metadata (#3397)

Every dataset file under `data/` (`*.json` and `*.md`, excluding `data/schemas/*.schema.json`) must include provenance metadata recording **where it came from**, **its license**, and **when it was last reviewed**.

#### Required Fields

| Field | Format | Description |
| :--- | :--- | :--- |
| `source` | Non-empty string | Origin URL, careers/documentation portal, or curation provenance note |
| `license` | Non-empty string | License identifier or terms (e.g. `MIT`, `CC-BY-4.0`) |
| `last_reviewed` | `YYYY-MM-DD` | Strict ISO calendar date when the content was last verified |

Placeholder values (`TODO`, `TBD`, `YYYY-MM-DD`, `unknown`, `n/a`) and future dates are rejected.

#### Supported Metadata Formats

1. **Sidecar file (recommended for all datasets, required for list-root JSONs and strict-schema JSONs):**
   Create `<dataset_path>.meta.yml` alongside the dataset file (for example `data/companies.json.meta.yml` or `data/formula_sheets/analogies.md.meta.yml`):
   ```yaml
   source: "Curated from official company careers portals"
   license: "MIT"
   last_reviewed: "2026-12-30"
   ```
   Using `.meta.yml` keeps existing JSON schemas (`"additionalProperties": false`) and JSON globs clean.

2. **Inline JSON `_metadata` block (or top-level provenance fields on non-strict JSON objects):**
   ```json
   {
     "_metadata": {
       "source": "AI Campus Placement Agent curated dataset",
       "license": "MIT",
       "last_reviewed": "2026-12-30"
     },
     "items": []
   }
   ```

3. **Markdown YAML frontmatter:** Add `source`, `license`, and `last_reviewed` inside a leading `---` frontmatter block (when not using a `.meta.yml` sidecar).

#### Staleness Policy & Local Validation

- **Configurable threshold:** `[tool.datasets.provenance].max_age_days` in [`pyproject.toml`](pyproject.toml) (default: `180` days), overridable via `DATASET_MAX_AGE_DAYS` or `--max-age-days`.
- **Warning-first CI gate:** `.github/workflows/ci.yml` runs `python scripts/validate_dataset_provenance.py --github-annotations`. Missing, incomplete, or malformed provenance metadata fails CI immediately (`exit 1`); `last_reviewed` dates older than `max_age_days` emit GitHub Actions warnings and a summary table first. Pass `--fail-on-stale` (or `DATASET_FAIL_ON_STALE=1`) to enforce stale review dates as errors:
  ```bash
  # Default warning-first check
  python scripts/validate_dataset_provenance.py

  # Strict enforcement including stale review dates
  python scripts/validate_dataset_provenance.py --fail-on-stale --max-age-days 180
  ```


## Pull Request Process

1. **Update Documentation**: If your changes affect functionality, update [README.md](README.md) or [CONTRIBUTING.md](CONTRIBUTING.md), and keep the Hindi translations ([README.hi.md](README.hi.md) and [CONTRIBUTING.hi.md](CONTRIBUTING.hi.md)) in sync.

### Keeping Translations in Sync (#2445)

When you update `README.md` or `CONTRIBUTING.md`, please update `README.hi.md` or `CONTRIBUTING.hi.md` in the same PR or a small follow-up `docs:` PR. Keep all CLI commands, code blocks, file paths, JSON keys, environment variables, and URLs in English and unchanged, and ask a Hindi speaker to review translated prose before merging.

2. **Commit Messages**: Use clear, descriptive commit messages:
   - `feat: add new interview evaluation feature`
   - `fix: resolve PDF parsing error for certain formats`
   - `docs: update installation instructions`
   - `refactor: simplify database initialization`

3. **Push to Your Fork**:
   ```bash
   git push origin feature/your-feature-name
   ```

4. **Create Pull Request**:
   - Go to the original repository on GitHub
   - Click "New Pull Request"
   - Select your branch
   - Fill out the PR template with details about your changes
   - Link related issues using `#issue-number`

5. **Review Process**:
   - Maintainers will review your PR
   - Address any feedback or requested changes
   - Once approved, your PR will be merged

### PR Checklist

Before submitting your PR, ensure:

- [ ] Code follows the project's style guidelines
- [ ] Changes are tested; PR describes what was run and any checks not run
- [ ] Documentation is updated if needed
- [ ] Commit messages are clear and descriptive
- [ ] No merge conflicts with the main branch
- [ ] PR description explains the "why" and "what" of changes
- [ ] PR is linked to a relevant issue or explains why no issue was needed

## Automated PR & Issue Labeling (#2726)

[`.github/workflows/labeler.yml`](.github/workflows/labeler.yml) automatically labels Pull Requests by changed file paths and Issues by title prefixes or keywords using SHA-pinned actions and minimal permissions (`contents: read` at workflow level, `pull-requests: write` / `issues: write` per job).

### Pull Request Label Mapping (`.github/labeler.yml`)

Configured for `actions/labeler` (`v7+`) on `pull_request_target`:

| Label | Matched Paths (`any-glob-to-any-file`) |
| --- | --- |
| `area: backend` | `app.py`, `config.py`, `agents/**`, `blueprints/**`, `db/**`, `prompts/**`, `routes/**`, `utils/**` |
| `area: frontend` | `templates/**`, `static/**` |
| `area: data` | `data/**` |
| `area: tests` | `tests/**` |
| `area: ci-cd` | `.github/**`, `scripts/**`, `Dockerfile`, `docker-compose.yml`, `Makefile` |
| `documentation` | `*.md`, `docs/**` |
| `dependencies` | `requirements.txt`, `requirements-lock.txt`, `pyproject.toml`, `package.json`, `package-lock.json` |

### Issue Label Mapping (`.github/issue-labeler.yml`)

Evaluated by [`scripts/classify_issue_labels.py`](scripts/classify_issue_labels.py) on `issues` (`opened`, `edited`), supporting both issue template prefixes (e.g. `[NSoC26][BUG]`, `[NSoC26][FEATURE]`) and conventional title prefixes/keywords:

| Label | Title Prefixes (case-insensitive) | Keywords |
| --- | --- | --- |
| `bug` | `[bug]`, `[nsoc26][bug]`, `bug:`, `fix:`, `fix(` | `traceback`, `crash`, `regression`, `broken` |
| `enhancement` | `[feature]`, `[nsoc26][feature]`, `feat:`, `feat(`, `feature:`, `enhancement:` | `feature request` |
| `documentation` | `[docs]`, `docs:`, `docs(`, `doc:`, `documentation:` | `readme`, `contributing` |
| `security` | `[security]`, `security:`, `sec:` | `vulnerability`, `xss`, `csrf`, `sql injection`, `secret scanning` |
| `testing` | `[test]`, `[tests]`, `test:`, `tests:` | `playwright`, `e2e`, `unit test` |
| `ci/cd` | `[ci]`, `ci:`, `ci(`, `build:`, `chore(ci):` | `github actions`, `workflow` |
| `accessibility` | `[a11y]`, `a11y:`, `accessibility:` | `screen reader`, `wcag`, `aria` |
| `chore` | `[chore]`, `chore:`, `refactor:`, `refactor(`, `perf:` | — |

Test issue title classification locally:

```bash
python3 scripts/classify_issue_labels.py --title "[NSoC26][BUG] Fix resume upload crash" --json
```

## Stale Issue & Pull Request Policy

To keep open tasks easy for new contributors to discover, [`.github/workflows/stale.yml`](.github/workflows/stale.yml) runs on a daily schedule (`cron: "15 3 * * *"`):

- **30 days of inactivity**: Issues and pull requests without updates for **30 days** receive the `stale` label and a friendly reminder comment.
- **Automatic reactivation**: Any new comment, commit, or update automatically removes the `stale` label and resets the timer.
- **Close after 14 additional days**: Items that remain inactive for **14 more days** after receiving the `stale` label are closed automatically. You can always reopen them when ready to continue.
- **Exempt labels**: Items carrying `pinned`, `security`, or `good first issue` (issues) and `pinned` or `security` (pull requests) are never marked stale or auto-closed.

## Release Process & Semantic Versioning

This project uses [Semantic Versioning 2.0.0](https://semver.org/) (`MAJOR.MINOR.PATCH`, tagged as `vX.Y.Z`). Self-hosters can inspect the running version in the page footer badge (`vX.Y.Z`) or via `/healthz` (`version` field, overridable with `APP_VERSION` in `.env`).

### Steps to Cut a Release

1. **Bump the version and update `CHANGELOG.md`**:
   - Update `[project].version` in `pyproject.toml` to `X.Y.Z` (`MAJOR` for breaking changes, `MINOR` for backwards-compatible features, `PATCH` for fixes).
   - Move items from `## [Unreleased]` in `CHANGELOG.md` into a dated `## [X.Y.Z] - YYYY-MM-DD` section.
   - Commit the version bump on a release PR and merge it into `main`.
2. **Create and push a strict `vX.Y.Z` tag**:
   ```bash
   git checkout main
   git pull origin main
   git tag -a vX.Y.Z -m "Release vX.Y.Z"
   git push origin vX.Y.Z
   ```
3. **Automated GitHub Release**:
   - Pushing a valid `vX.Y.Z` tag (for example `v1.1.0` or `v1.2.0-rc.1`) triggers [`.github/workflows/release.yml`](.github/workflows/release.yml), which validates the SemVer format and creates a GitHub Release with auto-generated release notes (`gh release create --generate-notes`).
   - Non-version tags (such as `latest`, `test`, `verify`, or `v1`) never create a release.

## Reporting Issues

### Bug Reports

When reporting a bug, please include:

- **Title**: Clear, descriptive bug title
- **Description**: Detailed explanation of the bug
- **Steps to Reproduce**: Clear steps to reproduce the issue
- **Expected Behavior**: What you expected to happen
- **Actual Behavior**: What actually happened
- **Screenshots**: If applicable, add screenshots

### Feature Requests

For feature requests, please include:

- **Title**: Clear feature title
- **Description**: Detailed description of the feature
- **Use Case**: Why this feature would be useful
- **Proposed Solution**: How you envision the feature working
- **Alternatives**: Any alternative solutions considered

## Questions

If you have questions about contributing:

- Check existing [Issues](https://github.com/deepikagandla74/ai-campus-placement-agent/issues)
- Open an [Issue](https://github.com/deepikagandla74/ai-campus-placement-agent/issues) with your question
- Contact maintainers through the repository

## Recognition

Contributors will be recognized in the project's CONTRIBUTORS file.

Thank you for contributing to AI Campus Placement Agent! 🚀

---

## `make` Targets & Windows PowerShell Equivalents

If you are on Windows without `make` installed, run the equivalent PowerShell commands directly:

| `make` Target | Windows PowerShell Equivalent |
| :--- | :--- |
| `make setup` | `python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt; Copy-Item .env.example .env` |
| `make run` | `python app.py` |
| `make test` | `$env:RATE_LIMIT_ENABLED="false"; python -m pytest -v` |
| `make test-js` | `npm test` |
| `make lint` | `flake8 . ; black --check .` |
| `make clean` | `python scripts/clean_local_artifacts.py --apply` |


---

## Working with AI Prompts

When adding or modifying AI prompts, follow the project's prompt documentation standards.

Before submitting a prompt-related pull request:

1. Read the [Prompt Architecture and Maintenance Guide](docs/prompts.md).
2. Review the [AI Prompt Catalog](docs/PROMPT_CATALOG.md).
3. Document the prompt's purpose, required inputs, output schema, version, and known failure modes.
4. Update the catalog whenever a prompt's behavior or interface changes.
5. Add or update regression tests for prompt changes.
6. Verify that documented placeholders and versions match the actual prompt implementation.

Run the prompt documentation consistency test:

```bash
python -m unittest tests.test_prompt_catalog_docs -v
```

Do not submit undocumented prompt templates or change a prompt's output contract without reviewing its downstream consumers.
