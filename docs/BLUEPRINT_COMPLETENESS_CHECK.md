# Blueprint Completeness Check (#3402)

Every Flask blueprint in `blueprints/` or `routes/` is checked automatically on pull requests via [`.github/workflows/blueprint-completeness.yml`](../.github/workflows/blueprint-completeness.yml) (`scripts/audit_blueprints.py`) so new or updated features do not omit tests, base-template accessibility, discoverability, or documentation.

## What Is Checked

| Check | Requirement | Scope |
| :--- | :--- | :--- |
| `test_module` | A matching test file in `tests/test_*.py` imports, references, or exercises the blueprint/routes | All blueprints |
| `base_template` | Rendered page template in `templates/` includes `{% extends "base.html" %}` (provides skip link, theme script, CSRF meta tag, and shared navigation) | UI blueprints |
| `nav_or_registry` | Blueprint or route appears in [`utils/tools_registry.py`](../utils/tools_registry.py) (`TOOLS_REGISTRY`) or [`templates/base.html`](../templates/base.html) navigation | User-facing blueprints |
| `docs_entry` | Blueprint or feature appears in `docs/*.md`, `README.md`, or `CONTRIBUTING.md` | All blueprints |

Known exceptions (legacy pre-#3402 modules or API/middleware-only blueprints without HTML pages) are tracked in one file — [`data/blueprint_audit_exceptions.json`](../data/blueprint_audit_exceptions.json) — with an explicit `reason` and exact `allowed_missing` list.

## How to Fix Violations

1. **Missing `test_module`**: Add `tests/test_<your_blueprint>.py` (or import/exercise your blueprint in a dedicated test module) covering happy paths, validation errors, and ownership checks.
2. **Missing `base_template`**: Update your page template in `templates/` to `{% extends "base.html" %}` and place body content inside `{% block content %}` (remove duplicate `<head>` / navbar markup). For purely JSON/middleware blueprints with no HTML template, add an exception entry in `data/blueprint_audit_exceptions.json` with a clear `reason`.
3. **Missing `nav_or_registry`**: Register a `ToolRegistryEntry` in [`utils/tools_registry.py`](../utils/tools_registry.py) (`TOOLS_REGISTRY`) or add an appropriate link in [`templates/base.html`](../templates/base.html).
4. **Missing `docs_entry`**: Document the endpoints, parameters, or guide summary in [`docs/API_ENDPOINTS_REFERENCE.md`](API_ENDPOINTS_REFERENCE.md), [`docs/BLUEPRINT_INTEGRATION_GUIDE.md`](BLUEPRINT_INTEGRATION_GUIDE.md), or a feature doc under `docs/`.
5. **Stale exception in `data/blueprint_audit_exceptions.json`**: If you fixed a previously exempted check (for example, migrated a template to `base.html` or added tests), remove that resolved check from `allowed_missing` (or delete the entry if all checks now pass).

## Running Locally

```bash
# Run full audit using known exceptions allowlist
python scripts/audit_blueprints.py

# Audit only blueprints changed compared to upstream/main
python scripts/audit_blueprints.py --changed-from upstream/main

# Inspect raw codebase gaps ignoring exceptions
python scripts/audit_blueprints.py --ignore-exceptions
```
