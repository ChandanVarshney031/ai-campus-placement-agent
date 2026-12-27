import importlib.util
import json
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from flask import Blueprint, Flask


class BlueprintSmokeError(Exception):
    """Raised when smoke-test runner inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def discover_blueprint_modules(blueprints_dir: str | Path = Path("blueprints")) -> List[Path]:
    """
    Discovers all standalone Blueprint Python modules (`*.py`, excluding `__init__.py`
    and underscore-prefixed private helpers) under `blueprints_dir`.
    """
    bp_root = Path(blueprints_dir).resolve()
    if not bp_root.exists() or not bp_root.is_dir():
        raise BlueprintSmokeError(
            f"Blueprints directory does not exist: '{bp_root}'.",
            status_code=404,
        )

    return sorted(
        fp
        for fp in bp_root.glob("*.py")
        if fp.is_file() and fp.name != "__init__.py" and not fp.name.startswith("_")
    )


def _extract_blueprints(module_obj: Any) -> List[Blueprint]:
    found: List[Blueprint] = []
    seen_ids: set[int] = set()
    for val in vars(module_obj).values():
        if isinstance(val, Blueprint) and id(val) not in seen_ids:
            seen_ids.add(id(val))
            found.append(val)
    return found


def _validate_response_body(
    mimetype: str,
    raw_bytes: bytes,
) -> Tuple[bool, str]:
    """
    Verifies that a `200 OK` response body is non-empty and structurally valid
    for HTML (`text/html`) or JSON (`application/json`) responses.
    """
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not text:
        return False, "Response body is empty."

    lower_mime = (mimetype or "").lower()
    if "application/json" in lower_mime:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            return False, f"Invalid JSON body: {exc}"
        if parsed in (None, {}, []):
            return False, "JSON body is empty (`null`, `{}`, or `[]`)."
        return True, f"Valid JSON ({len(raw_bytes)} B)"

    if "text/html" in lower_mime:
        if "<html" not in text.lower() and "<!doctype" not in text.lower():
            return False, "HTML body missing `<!DOCTYPE>` or `<html>` root tag."
        return True, f"Valid HTML ({len(raw_bytes)} B)"

    return True, f"Non-empty body ({len(raw_bytes)} B)"


def _smoke_test_single_module(
    bp_file: Path,
    repo_root: Path,
    isolated_db_path: str,
) -> Dict[str, Any]:
    resolved_file = bp_file.resolve()
    slug = resolved_file.stem
    ephemeral_name = f"_smoke_probe_.{slug}_{time.perf_counter_ns()}"

    baseline_modules = set(sys.modules.keys())
    repo_root_str = str(repo_root.resolve())
    inserted_sys_path = False
    if repo_root_str not in sys.path:
        sys.path.insert(0, repo_root_str)
        inserted_sys_path = True

    route_results: List[Dict[str, Any]] = []
    skipped_dynamic_routes: List[str] = []
    import_error: Optional[str] = None
    blueprint_names: List[str] = []

    try:
        try:
            from config import Config

            setattr(Config, "DATABASE_PATH", isolated_db_path)
        except Exception:
            pass

        spec = importlib.util.spec_from_file_location(ephemeral_name, str(resolved_file))
        if spec is None or spec.loader is None:
            raise BlueprintSmokeError(f"Could not create import spec for '{resolved_file}'.")

        module_obj = importlib.util.module_from_spec(spec)
        sys.modules[ephemeral_name] = module_obj

        try:
            spec.loader.exec_module(module_obj)
        except Exception as exc:
            import_error = f"{type(exc).__name__}: {exc}"

        if import_error is None:
            bp_instances = _extract_blueprints(module_obj)
            blueprint_names = [bp.name for bp in bp_instances]

            app = Flask(
                f"smoke_{slug}",
                template_folder=str(repo_root.resolve() / "templates"),
                static_folder=str(repo_root.resolve() / "static"),
            )
            app.config["TESTING"] = True
            app.secret_key = "blueprint-smoke-runner-secret"

            for bp in bp_instances:
                app.register_blueprint(bp)

            get_rules = sorted(
                (
                    r
                    for r in app.url_map.iter_rules()
                    if "GET" in (r.methods or set()) and r.endpoint != "static"
                ),
                key=lambda r: r.rule,
            )

            with app.test_client() as client:
                for rule in get_rules:
                    if rule.arguments:
                        skipped_dynamic_routes.append(rule.rule)
                        continue

                    t0 = time.perf_counter()
                    try:
                        resp = client.get(rule.rule)
                        status_code = int(resp.status_code)
                        mimetype = resp.mimetype or ""
                        body_bytes = resp.get_data() or b""
                    except Exception as exc:
                        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                        route_results.append(
                            {
                                "route": rule.rule,
                                "endpoint": rule.endpoint,
                                "status_code": 500,
                                "mimetype": "",
                                "latency_ms": elapsed_ms,
                                "passed": False,
                                "detail": f"Unhandled exception: {type(exc).__name__}: {exc}",
                            }
                        )
                        continue

                    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    if status_code != 200:
                        route_results.append(
                            {
                                "route": rule.rule,
                                "endpoint": rule.endpoint,
                                "status_code": status_code,
                                "mimetype": mimetype,
                                "latency_ms": elapsed_ms,
                                "passed": False,
                                "detail": f"Expected HTTP 200, received HTTP {status_code}.",
                            }
                        )
                        continue

                    body_ok, body_detail = _validate_response_body(mimetype, body_bytes)
                    route_results.append(
                        {
                            "route": rule.rule,
                            "endpoint": rule.endpoint,
                            "status_code": status_code,
                            "mimetype": mimetype,
                            "latency_ms": elapsed_ms,
                            "passed": body_ok,
                            "detail": body_detail,
                        }
                    )
    finally:
        for mod_key in list(sys.modules.keys()):
            if mod_key not in baseline_modules:
                sys.modules.pop(mod_key, None)
        if inserted_sys_path and repo_root_str in sys.path:
            sys.path.remove(repo_root_str)

    passed_routes = sum(1 for r in route_results if r["passed"])
    failed_routes = len(route_results) - passed_routes
    module_passed = import_error is None and failed_routes == 0

    return {
        "slug": slug,
        "file_path": resolved_file.relative_to(repo_root.resolve()).as_posix()
        if resolved_file.is_relative_to(repo_root.resolve())
        else str(resolved_file),
        "blueprint_names": blueprint_names,
        "import_error": import_error,
        "routes_checked": len(route_results),
        "routes_passed": passed_routes,
        "routes_failed": failed_routes,
        "skipped_dynamic_routes": skipped_dynamic_routes,
        "passed": module_passed,
        "routes": route_results,
    }


def run_blueprint_smoke_suite(
    blueprints_dir: str | Path = Path("blueprints"),
    repo_root: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """
    Discovers all standalone Blueprint modules in `blueprints_dir`, tests every
    static `GET` route against an isolated Flask `test_client()` and temporary
    SQLite database, and verifies `HTTP 200` + non-empty HTML/JSON bodies.
    """
    bp_root = Path(blueprints_dir).resolve()
    root_dir = Path(repo_root).resolve() if repo_root is not None else bp_root.parent
    bp_files = discover_blueprint_modules(bp_root)

    if not bp_files:
        raise BlueprintSmokeError(
            f"No Blueprint *.py files found in '{bp_root}'.",
            status_code=404,
        )

    t_start = time.perf_counter()
    module_reports: List[Dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        isolated_db = str(Path(tmpdir) / "blueprint_smoke.db")
        for bp_file in bp_files:
            rep = _smoke_test_single_module(
                bp_file=bp_file,
                repo_root=root_dir,
                isolated_db_path=isolated_db,
            )
            module_reports.append(rep)

    elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
    total_routes = sum(m["routes_checked"] for m in module_reports)
    total_passed = sum(m["routes_passed"] for m in module_reports)
    total_failed = sum(m["routes_failed"] for m in module_reports)
    import_failures = sum(1 for m in module_reports if m["import_error"] is not None)
    all_passed = import_failures == 0 and total_failed == 0

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "passed": all_passed,
        "elapsed_ms": elapsed_ms,
        "summary": {
            "modules_checked": len(module_reports),
            "import_failures": import_failures,
            "routes_checked": total_routes,
            "routes_passed": total_passed,
            "routes_failed": total_failed,
        },
        "modules": module_reports,
    }


def render_blueprint_smoke_markdown(report: Dict[str, Any]) -> str:
    s = report["summary"]
    badge = "PASS" if report["passed"] else "FAIL"

    lines: List[str] = [
        f"# Blueprint GET Route Smoke-Test Report [{badge}]",
        "",
        f"- **Generated At:** `{report['generated_at_utc']}`",
        f"- **Total Duration:** `{report['elapsed_ms']} ms`",
        f"- **Modules Checked:** `{s['modules_checked']}` (`{s['import_failures']}` import failures)",
        f"- **Static GET Routes:** `{s['routes_passed']}/{s['routes_checked']}` passed (`{s['routes_failed']}` failed)",
        "",
        "| Module | Route | HTTP | MIME | Latency (`ms`) | Result | Detail |",
        "| :--- | :--- | :---: | :--- | :---: | :---: | :--- |",
    ]

    for mod in report["modules"]:
        if mod["import_error"]:
            lines.append(
                f"| `{mod['slug']}` | _(import)_ | ERR | - | - | **FAIL** | `{mod['import_error']}` |"
            )
            continue
        if not mod["routes"]:
            lines.append(
                f"| `{mod['slug']}` | _(no static GET)_ | - | - | - | SKIP | {len(mod['skipped_dynamic_routes'])} dynamic route(s) skipped |"
            )
            continue
        for r in mod["routes"]:
            res_tag = "PASS" if r["passed"] else "**FAIL**"
            lines.append(
                f"| `{mod['slug']}` | `{r['route']}` | `{r['status_code']}` | "
                f"`{r['mimetype']}` | {r['latency_ms']} | {res_tag} | {r['detail']} |"
            )

    lines.append("")
    return "\n".join(lines)