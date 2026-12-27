import importlib.util
import inspect
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from flask import Blueprint, Flask

RULE_PARAM_RE = re.compile(r"<(?:(?P<converter>[a-zA-Z_][a-zA-Z0-9_]*):)?(?P<name>[a-zA-Z_][a-zA-Z0-9_]*)>")

CONVERTER_SCHEMA_MAP: Dict[str, Dict[str, Any]] = {
    "int": {"type": "integer", "format": "int64"},
    "float": {"type": "number", "format": "float"},
    "uuid": {"type": "string", "format": "uuid"},
    "path": {"type": "string"},
    "string": {"type": "string"},
}

HTTP_METHODS_ALLOWED: Tuple[str, ...] = ("GET", "POST", "PUT", "PATCH", "DELETE")


class OpenApiExporterError(Exception):
    """Raised when OpenAPI 3.0 specification export fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def discover_blueprint_files(blueprints_dir: str | Path = Path("blueprints")) -> List[Path]:
    bp_root = Path(blueprints_dir).resolve()
    if not bp_root.exists() or not bp_root.is_dir():
        raise OpenApiExporterError(
            f"Blueprints directory does not exist: '{bp_root}'.",
            status_code=404,
        )
    return sorted(
        fp
        for fp in bp_root.glob("*.py")
        if fp.is_file() and fp.name != "__init__.py" and not fp.name.startswith("_")
    )


def _extract_blueprint_instances(module_obj: Any) -> List[Blueprint]:
    found: List[Blueprint] = []
    seen_ids: Set[int] = set()
    for val in vars(module_obj).values():
        if isinstance(val, Blueprint) and id(val) not in seen_ids:
            seen_ids.add(id(val))
            found.append(val)
    return found


def _convert_flask_rule_to_openapi(rule: str) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Converts a Flask URL rule (e.g., `/api/items/<int:item_id>`) into an OpenAPI
    path (`/api/items/{item_id}`) and extracts typed path parameter definitions.
    """
    parameters: List[Dict[str, Any]] = []

    def _replace(match: re.Match[str]) -> str:
        converter = (match.group("converter") or "string").lower()
        name = match.group("name")
        schema = dict(CONVERTER_SCHEMA_MAP.get(converter, {"type": "string"}))
        parameters.append(
            {
                "name": name,
                "in": "path",
                "required": True,
                "description": f"Path parameter `{name}` ({converter}).",
                "schema": schema,
            }
        )
        return "{" + name + "}"

    openapi_path = RULE_PARAM_RE.sub(_replace, rule)
    return openapi_path, parameters


def _parse_docstring(view_fn: Any, fallback_summary: str) -> Tuple[str, str]:
    raw_doc = inspect.getdoc(view_fn) or ""
    if not raw_doc:
        return fallback_summary, ""

    lines = [ln.strip() for ln in raw_doc.splitlines()]
    non_empty_indices = [i for i, ln in enumerate(lines) if ln]
    if not non_empty_indices:
        return fallback_summary, ""

    first_idx = non_empty_indices[0]
    summary = lines[first_idx][:120]
    rest = "\n".join(lines[first_idx + 1 :]).strip()
    return summary, rest


def _infer_operation_id(method: str, endpoint: str) -> str:
    clean_ep = re.sub(r"[^A-Za-z0-9_]+", "_", endpoint).strip("_")
    return f"{method.lower()}_{clean_ep}"


def _build_default_responses(method: str, is_api_route: bool) -> Dict[str, Any]:
    content_type = "application/json" if is_api_route else "text/html"
    responses: Dict[str, Any] = {
        "200": {
            "description": "Successful response.",
            "content": {
                content_type: {
                    "schema": {"type": "object"} if is_api_route else {"type": "string"}
                }
            },
        }
    }
    if method in ("POST", "PUT", "PATCH"):
        responses["400"] = {
            "description": "Invalid request payload or validation error.",
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "properties": {
                            "success": {"type": "boolean"},
                            "message": {"type": "string"},
                        },
                    }
                }
            },
        }
    return responses


def _introspect_single_blueprint_module(
    bp_file: Path,
    repo_root: Path,
    include_html_routes: bool = True,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
    """
    Returns `(tags_meta, route_specs, import_error)` for a single Blueprint file.
    """
    resolved = bp_file.resolve()
    slug = resolved.stem
    ephemeral_name = f"_openapi_probe_.{slug}_{time.perf_counter_ns()}"

    baseline_modules = set(sys.modules.keys())
    repo_root_str = str(repo_root.resolve())
    inserted_sys_path = False
    if repo_root_str not in sys.path:
        sys.path.insert(0, repo_root_str)
        inserted_sys_path = True

    tags_meta: List[Dict[str, Any]] = []
    route_specs: List[Dict[str, Any]] = []
    import_error: Optional[str] = None

    try:
        spec = importlib.util.spec_from_file_location(ephemeral_name, str(resolved))
        if spec is None or spec.loader is None:
            return [], [], f"Unable to create ImportSpec for '{resolved}'."

        module_obj = importlib.util.module_from_spec(spec)
        sys.modules[ephemeral_name] = module_obj

        try:
            spec.loader.exec_module(module_obj)
        except Exception as exc:
            return [], [], f"{type(exc).__name__}: {exc}"

        blueprints = _extract_blueprint_instances(module_obj)
        if not blueprints:
            return [], [], None

        probe_app = Flask(f"openapi_probe_{slug}")
        for bp in blueprints:
            probe_app.register_blueprint(bp)
            tags_meta.append(
                {
                    "name": bp.name,
                    "description": f"Standalone Blueprint `{bp.name}` (`blueprints/{resolved.name}`).",
                }
            )

        for rule in sorted(probe_app.url_map.iter_rules(), key=lambda r: r.rule):
            if rule.endpoint == "static":
                continue

            is_api_route = rule.rule.startswith("/api/")
            if not include_html_routes and not is_api_route:
                continue

            view_fn = probe_app.view_functions.get(rule.endpoint)
            if view_fn is None:
                continue

            openapi_path, path_params = _convert_flask_rule_to_openapi(rule.rule)
            tag_name = rule.endpoint.split(".", 1)[0] if "." in rule.endpoint else slug
            fallback_summary = f"{rule.endpoint.replace('_', ' ').title()}"
            summary, description = _parse_docstring(view_fn, fallback_summary=fallback_summary)

            methods = sorted(
                m for m in (rule.methods or set()) if m.upper() in HTTP_METHODS_ALLOWED
            )
            for method in methods:
                operation: Dict[str, Any] = {
                    "tags": [tag_name],
                    "operationId": _infer_operation_id(method, rule.endpoint),
                    "summary": summary,
                    "responses": _build_default_responses(method, is_api_route=is_api_route),
                }
                if description:
                    operation["description"] = description
                if path_params:
                    operation["parameters"] = path_params
                if method in ("POST", "PUT", "PATCH") and is_api_route:
                    operation["requestBody"] = {
                        "required": False,
                        "content": {
                            "application/json": {
                                "schema": {"type": "object"}
                            }
                        },
                    }

                route_specs.append(
                    {
                        "path": openapi_path,
                        "method": method.lower(),
                        "operation": operation,
                    }
                )
    finally:
        for mod_key in list(sys.modules.keys()):
            if mod_key not in baseline_modules:
                sys.modules.pop(mod_key, None)
        if inserted_sys_path and repo_root_str in sys.path:
            sys.path.remove(repo_root_str)

    return tags_meta, route_specs, import_error


def generate_openapi_spec(
    blueprints_dir: str | Path = Path("blueprints"),
    repo_root: Optional[str | Path] = None,
    title: str = "AI Campus Placement Agent API",
    version: str = "1.0.0",
    server_url: str = "http://127.0.0.1:5000",
    include_html_routes: bool = True,
) -> Dict[str, Any]:
    """
    Introspects all standalone Flask Blueprints under `blueprints_dir` and returns
    a complete OpenAPI 3.0.3 specification dictionary plus export telemetry.
    """
    bp_root = Path(blueprints_dir).resolve()
    root_dir = Path(repo_root).resolve() if repo_root is not None else bp_root.parent
    bp_files = discover_blueprint_files(bp_root)

    if not bp_files:
        raise OpenApiExporterError(
            f"No Blueprint *.py files found in '{bp_root}'.",
            status_code=404,
        )

    all_tags: Dict[str, Dict[str, Any]] = {}
    paths: Dict[str, Dict[str, Any]] = {}
    import_errors: List[Dict[str, str]] = []
    operations_count = 0

    for bp_file in bp_files:
        tags_meta, route_specs, err = _introspect_single_blueprint_module(
            bp_file=bp_file,
            repo_root=root_dir,
            include_html_routes=include_html_routes,
        )
        if err:
            import_errors.append({"file": bp_file.name, "error": err})
            continue

        for t in tags_meta:
            all_tags.setdefault(t["name"], t)

        for spec in route_specs:
            path_bucket = paths.setdefault(spec["path"], {})
            path_bucket[spec["method"]] = spec["operation"]
            operations_count += 1

    ordered_paths = {p: paths[p] for p in sorted(paths.keys())}
    ordered_tags = [all_tags[k] for k in sorted(all_tags.keys())]

    openapi_doc: Dict[str, Any] = {
        "openapi": "3.0.3",
        "info": {
            "title": title,
            "version": version,
            "description": (
                "Auto-generated OpenAPI 3.0 specification introspected from standalone "
                f"Flask Blueprints on {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}."
            ),
        },
        "servers": [{"url": server_url}],
        "tags": ordered_tags,
        "paths": ordered_paths,
    }

    return {
        "spec": openapi_doc,
        "summary": {
            "blueprints_scanned": len(bp_files),
            "tags_exported": len(ordered_tags),
            "paths_exported": len(ordered_paths),
            "operations_exported": operations_count,
            "import_errors": import_errors,
        },
    }


def write_openapi_spec_file(
    output_path: str | Path,
    spec: Dict[str, Any],
) -> Path:
    dest = Path(output_path).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    return dest