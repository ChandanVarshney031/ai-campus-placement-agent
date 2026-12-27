# ADR-0005: Modular Flask Application Factory (`create_app`) & Feature Blueprints

- **Status:** Accepted
- **Date:** 2026-12-24
- **Area:** Application Architecture
- **Deciders / Issue:** Core Maintainers (#553, #2081, #2319)

---

## Context

Growing the platform beyond a handful of endpoints inside a single monolithic `app.py` caused circular imports, eager loading of heavy PDF/AI libraries on every startup and test run, and brittle route names during refactors.

## Decision

We structure the Flask web layer around an **application factory (`create_app(config_override=None)` in `routes/__init__.py`)** and **feature-scoped Blueprints** (`routes/*.py` and `blueprints/*.py`):

1. **Thin Entrypoint (`app.py`):** Exports `create_app` and module-level `app = create_app()` without housing business routes or CLI handlers directly.
2. **Modular Blueprints + Lazy Imports:** Core domains (`resume_bp`, `analysis_bp`, `interview_bp`, `tracker_bp`, `practice_bp`, `admin_bp`, etc.) and standalone tools (`blueprints/*.py`) live in focused modules, using lazy inside-function imports for heavy SDK/PDF dependencies (`#2319`).
3. **Backwards-Compatible Endpoint Aliases:** `routes/__init__.py` registers bare endpoint aliases and `url_build_error_handler` so templates and tests using legacy un-prefixed endpoint names continue resolving cleanly.
4. **Isolated Test Instances:** Tests construct isolated Flask apps with temporary SQLite paths via `create_app({"TESTING": True, "DATABASE_PATH": ...})`.

## Alternatives Considered

- **Keeping All Routes in `app.py`:** Rejected due to merge conflicts, import-time overhead, and tight test coupling to global singleton state.

## Consequences

### Positive
- Fast cold starts, isolated per-test databases, and parallel feature development with minimal merge conflicts.

### Negative / Trade-offs
- New standalone blueprints must be explicitly registered in `create_app()` (`routes/__init__.py`) and documented in [`docs/BLUEPRINT_INTEGRATION_GUIDE.md`](../BLUEPRINT_INTEGRATION_GUIDE.md).

## References

- `routes/__init__.py`, `app.py`, `docs/BLUEPRINT_INTEGRATION_GUIDE.md`, `docs/STARTUP_PERFORMANCE.md`
