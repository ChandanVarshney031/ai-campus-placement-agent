"""Reusable IDOR (Insecure Direct Object Reference) route verification harness (#3411).

Discovers every parameterized route across all registered Flask blueprints (and statically
via AST when Flask is unavailable), substitutes record IDs owned by User A, requests each
route as User B, and fails loudly on any non-allowlisted route that returns a status code
other than HTTP 403 or 404.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
import pathlib
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

ALLOWED_UNAUTHORIZED_STATUS_CODES = frozenset({403, 404})

_PARAM_PATTERN = re.compile(r"<(?:(?P<converter>[a-zA-Z_][a-zA-Z0-9_]*):)?(?P<name>[a-zA-Z_][a-zA-Z0-9_]*)>")

# Explicit allowlist of parameterized routes that intentionally do not represent
# another student's private owned record. Every entry MUST carry a concrete reason.
PUBLIC_PARAMETERIZED_ROUTES: Dict[str, str] = {
    # Locale / translation catalogs (public UI preference and static bundles)
    "/set-language/<lang_code>": "Public UI locale switcher stored on the caller's own session; no user record queried.",
    "/api/translations/<locale>": "Public static UI translation dictionary keyed by ISO language code.",

    # Public company / role / track / formula / difficulty / question-bank reference catalogs
    "/api/company/<company_name>": "Public curated company hiring guide catalog keyed by company slug/name.",
    "/api/company/<company_name>/eligibility": "Evaluates the caller's own profile against public company eligibility criteria.",
    "/api/company/<company_name>/process-timeline": "Public interview stage timeline metadata for a curated company.",
    "/company/<company_name>/cheat-sheet": "Public downloadable cheat-sheet PDF generated from curated company catalog data.",
    "/api/companies/<company_id>/follow": "Mutates the caller's own watchlist for a catalog company identifier.",
    "/api/companies/<company_id>/unfollow": "Removes a catalog company identifier from the caller's own watchlist.",
    "/roles/<role_id>": "Public role-explainer detail page backed by static catalog data.",
    "/api/role-explainers/<role_id>": "Public JSON role explainer catalog entry keyed by role slug.",
    "/api/role-templates/<role_id>": "Public role evaluation template catalog entry.",
    "/api/skill-gap/roles/<role_id>": "Public benchmark role skill requirements for role comparison.",
    "/api/core-branch-tracks/<track_id>": "Public core engineering branch preparation catalog track.",
    "/api/degree-tracks/<degree_id>/skill-gap": "Evaluates the caller's skills against a public degree/branch syllabus track.",
    "/aptitude/formulas/<topic_slug>": "Public static aptitude formula reference sheet keyed by topic slug.",
    "/api/interview/question-bank/<question_id>": "Public interview question-bank catalog entry.",
    "/api/interview/question-bank/<question_id>/history": "Public question-bank metadata and edit changelog.",
    "/api/question-difficulty/<question_id>": "Public aggregated difficulty rating statistics for a catalog question.",
    "/api/interview/questions/<question_id>/explanation": "Structured concept explanation for a question catalog item scoped to the caller when mutated.",
    "/api/interview-puzzles/<puzzle_id>/hint": "Public logic puzzle progressive hint keyed by catalog puzzle ID for the active caller.",
    "/api/interview-puzzles/<puzzle_id>/reveal": "Records the caller's own puzzle attempt and reveals catalog worked solution.",
    "/api/interview-puzzles/<puzzle_id>/solved": "Updates the caller's own solved flag on a catalog puzzle.",
    "/api/funding-programmes/<programme_id>/bookmark": "Toggles the caller's own bookmark on a curated funding/mentorship programme.",
    "/api/funding-programmes/<programme_id>/add-to-tracker": "Copies a public curated funding programme deadline into the caller's own tracker.",
    "/api/skills-quiz/<skill_key>/start": "Starts a skills quiz session owned by the caller for a public skill topic key.",
    "/weak-topics/<topic_key>/status": "Updates a weak-topic status strictly scoped to the caller's authenticated student_id.",
    "/api/weak-topics/<topic_key>/status": "Updates a weak-topic status API record strictly scoped to the caller's student_id.",
    "/api/announcements/<announcement_id>/dismiss": "Records announcement dismissal exclusively for the caller's own user/session.",
    "/api/recommendations/undismiss/<rec_id>": "Restores a dismissed recommendation strictly scoped to the caller's student_id.",

    # Public community / shared forums & campus drive actions scoped to acting user
    "/api/interview-experiences/<exp_id>/report": "Flags a community-shared approved interview experience; writes caller's own report record.",
    "/api/interview-experiences/<exp_id>/helpful": "Toggles the caller's own helpful vote on a community-shared interview experience.",
    "/api/interview-experiences/<exp_id>/vote": "Toggles the caller's own vote on a community-shared interview experience.",
    "/api/placement-qa/<question_id>": "Public Placement Q&A forum thread detail shared across campus students.",
    "/api/placement-qa/<question_id>/answers": "Posts an answer authored by the caller to a public Placement Q&A forum thread.",
    "/api/placement-qa/questions/<question_id>/upvote": "Records the caller's own upvote on a public Placement Q&A question.",
    "/api/placement-qa/<question_id>/upvote": "Records the caller's own upvote on a public Placement Q&A question.",
    "/api/placement-qa/answers/<answer_id>/upvote": "Records the caller's own upvote on a public Placement Q&A answer.",
    "/api/placement-qa/<target_type>/<target_id>/report": "Submits a moderation report from the caller on a public Q&A post.",
    "/api/drive-registration/drives/<drive_id>/register": "Registers the caller themselves for a campus drive after checking their own eligibility.",
    "/api/drive-registration/drives/<drive_id>/withdraw": "Withdraws the caller's own registration from a campus drive.",
    "/api/post-drive-feedback/drives/<drive_id>/submit": "Submits anonymous post-drive feedback from the caller for a campus drive.",

    # Self-only exports and ephemeral gallery preview/download
    "/api/export/csv/<data_type>": "Exports CSV rows strictly filtered to the caller's own authenticated student_id.",
    "/api/streaming-exports/table/<table_name>": "Streams SQLite rows from an allowlisted table strictly filtered to the caller's own user_id.",
    "/resume/templates/<file_uuid>": "Public ATS resume template gallery falling back to sample resume without exposing another student's DB rows.",
    "/resume/download/<file_uuid>": "Renders an in-memory template download for a known upload UUID or falls back to sample template.",
    "/resume/review/<file_uuid>": "Renders session-cached parse preview keyed by random upload UUID generated during upload.",

    # Public portfolio & bearer capability-token routes (publicly shareable by design or secret token)
    "/u/<slug>": "Intentionally public opt-in student portfolio showcase page.",
    "/p/<slug>": "Intentionally public opt-in student portfolio showcase alias.",
    "/u/<slug>/report": "Public abuse/takedown reporting endpoint for an opt-in student portfolio.",
    "/p/<slug>/report": "Public abuse/takedown reporting alias for an opt-in student portfolio.",
    "/shared/report/<token>": "Read-only mentor review view authenticated by unguessable cryptographic share token.",
    "/shared/plan/<token>": "Read-only preparation plan view authenticated by unguessable cryptographic share token.",
    "/shared/preparation-plan/<token>": "Read-only preparation plan alias authenticated by cryptographic share token.",
    "/api/shared/plan/<token>": "Read-only JSON preparation plan authenticated by cryptographic share token.",
    "/guardian-progress/<token>": "Read-only whitelisted guardian summary view authenticated by cryptographic token.",
    "/calendar/feed/<token>.ics": "Read-only iCalendar subscription feed authenticated by per-user secret token.",
    "/endorse/<token>": "Public peer skill endorsement form authenticated by single-purpose invite token.",

    # Email verification, invite acceptance, and password recovery token routes
    "/reset-password/<token>": "Public password recovery flow authenticated solely by single-use reset token.",
    "/invite/accept/<token>": "Public student invitation acceptance flow authenticated by cryptographic invite token.",
    "/verify-email/<token>": "Public email verification callback authenticated by cryptographic verification token.",
    "/verify-email-change/<token>": "Email change confirmation callback authenticated by single-use verification token.",
    "/cancel-email-change/<token>": "Email change security cancellation callback authenticated by single-use alert token.",
}


@dataclass(frozen=True)
class ParameterizedRoute:
    """Represents a Flask route rule containing one or more URL parameters."""

    rule: str
    endpoint: str
    methods: Tuple[str, ...]
    arguments: Tuple[str, ...]
    converter_types: Dict[str, str]
    source_file: Optional[str] = None


def normalize_parameterized_rule(rule: str) -> str:
    """Canonicalize versioned ``/api/v1/`` mirrors to ``/api/`` for allowlist lookup."""
    if rule.startswith("/api/v1/"):
        return "/api/" + rule[len("/api/v1/"):]
    return rule


def get_allowlist_reason(
    rule: str,
    allowlist: Mapping[str, str] = PUBLIC_PARAMETERIZED_ROUTES,
) -> Optional[str]:
    """Return the documented allowlist reason if ``rule`` is explicitly public, else ``None``."""
    canonical = normalize_parameterized_rule(rule)
    reason = allowlist.get(rule) or allowlist.get(canonical)
    return reason


def validate_allowlist(
    allowlist: Mapping[str, str] = PUBLIC_PARAMETERIZED_ROUTES,
    known_rules: Optional[Iterable[str]] = None,
) -> List[str]:
    """Validate that every allowlist entry has a non-empty reason and is not stale."""
    errors: List[str] = []
    known_set: Optional[Set[str]] = None
    if known_rules is not None:
        known_set = {normalize_parameterized_rule(r) for r in known_rules} | set(known_rules)

    for rule, reason in sorted(allowlist.items()):
        if not isinstance(reason, str) or len(reason.strip()) < 10:
            errors.append(f"Allowlist entry '{rule}' must provide a clear non-empty reason.")
        if known_set is not None and rule not in known_set and normalize_parameterized_rule(rule) not in known_set:
            errors.append(f"Allowlist entry '{rule}' does not match any registered parameterized route.")
    return errors


def _extract_param_specs(rule: str) -> Tuple[Tuple[str, ...], Dict[str, str]]:
    names: List[str] = []
    converters: Dict[str, str] = {}
    for match in _PARAM_PATTERN.finditer(rule):
        name = match.group("name")
        converter = match.group("converter") or "string"
        if name not in converters:
            names.append(name)
        converters[name] = converter
    return tuple(names), converters


def discover_parameterized_routes(app: Any) -> List[ParameterizedRoute]:
    """Discover all parameterized routes dynamically from a Flask app's ``url_map``."""
    discovered: List[ParameterizedRoute] = []
    for rule in sorted(app.url_map.iter_rules(), key=lambda r: (r.rule, r.endpoint)):
        if not rule.arguments:
            continue
        methods = tuple(sorted(m for m in (rule.methods or ()) if m not in {"HEAD", "OPTIONS"}))
        if not methods:
            continue
        names, converters = _extract_param_specs(rule.rule)
        discovered.append(
            ParameterizedRoute(
                rule=rule.rule,
                endpoint=rule.endpoint,
                methods=methods,
                arguments=names,
                converter_types=converters,
            )
        )
    return discovered


def discover_parameterized_routes_from_ast(
    repo_root: str | pathlib.Path = ".",
    folders: Sequence[str] = ("routes", "blueprints"),
) -> List[ParameterizedRoute]:
    """Statically discover all ``@bp.route(...)`` parameterized decorators via AST."""
    root = pathlib.Path(repo_root)
    discovered: List[ParameterizedRoute] = []
    for folder in folders:
        folder_path = root / folder
        if not folder_path.is_dir():
            continue
        for py_file in sorted(folder_path.glob("*.py")):
            source = py_file.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(py_file))
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef):
                    continue
                for dec in node.decorator_list:
                    if not (
                        isinstance(dec, ast.Call)
                        and isinstance(dec.func, ast.Attribute)
                        and dec.func.attr == "route"
                        and dec.args
                        and isinstance(dec.args[0], ast.Constant)
                        and isinstance(dec.args[0].value, str)
                    ):
                        continue
                    rule = dec.args[0].value
                    if "<" not in rule:
                        continue
                    methods_list = ["GET"]
                    endpoint = f"{py_file.stem}.{node.name}"
                    for kw in dec.keywords:
                        if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                            methods_list = [
                                str(elt.value).upper()
                                for elt in kw.value.elts
                                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
                            ]
                        elif kw.arg == "endpoint" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            endpoint = kw.value.value
                    names, converters = _extract_param_specs(rule)
                    discovered.append(
                        ParameterizedRoute(
                            rule=rule,
                            endpoint=endpoint,
                            methods=tuple(sorted(methods_list or ["GET"])),
                            arguments=names,
                            converter_types=converters,
                            source_file=str(py_file.relative_to(root)),
                        )
                    )
    return discovered


def substitute_route_arguments(
    rule: str,
    id_map: Mapping[str, Any],
    *,
    default_string_id: str = "idor-owner-record-001",
    default_int_id: int = 900001,
) -> str:
    """Replace ``<param>`` placeholders in ``rule`` with seeded owner record IDs."""

    def _replace(match: re.Match[str]) -> str:
        name = match.group("name")
        converter = match.group("converter") or "string"
        if name in id_map and id_map[name] is not None:
            return str(id_map[name])
        if converter in {"int", "float"}:
            return str(default_int_id)
        return str(default_string_id)

    return _PARAM_PATTERN.sub(_replace, rule)


def evaluate_idor_result(
    *,
    rule: str,
    method: str,
    endpoint: str,
    status_code: int,
    allowlist: Mapping[str, str] = PUBLIC_PARAMETERIZED_ROUTES,
) -> Optional[str]:
    """Return an error string if a non-allowlisted route did not return 403 or 404."""
    reason = get_allowlist_reason(rule, allowlist=allowlist)
    if reason is not None:
        if not reason.strip():
            return f"Allowlisted route {method} {rule} (endpoint={endpoint}) is missing a reason."
        return None

    if status_code in ALLOWED_UNAUTHORIZED_STATUS_CODES:
        return None

    return (
        f"IDOR check failed for {method} {rule} (endpoint={endpoint}): "
        f"expected HTTP 403 or 404 when accessed by another user, got HTTP {status_code}"
    )


def run_idor_route_sweep(
    app: Any,
    client: Any,
    *,
    id_map: Mapping[str, Any],
    allowlist: Mapping[str, str] = PUBLIC_PARAMETERIZED_ROUTES,
    json_body_by_rule: Optional[Mapping[str, Dict[str, Any]]] = None,
    headers: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Execute the automated cross-user IDOR sweep across every parameterized route on ``app``.

    Raises ``AssertionError`` naming every offending route if allowlist validation fails
    or any non-allowlisted parameterized route returns a status code outside ``{403, 404}``.
    """
    routes = discover_parameterized_routes(app)
    known_rules = [r.rule for r in routes]
    allowlist_errors = validate_allowlist(allowlist=allowlist, known_rules=known_rules)
    if allowlist_errors:
        raise AssertionError("Invalid PUBLIC_PARAMETERIZED_ROUTES allowlist:\n- " + "\n- ".join(allowlist_errors))

    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)

    checked: List[Dict[str, Any]] = []
    skipped_allowlist: List[Dict[str, str]] = []
    failures: List[str] = []

    for route in routes:
        reason = get_allowlist_reason(route.rule, allowlist=allowlist)
        if reason is not None:
            skipped_allowlist.append({"rule": route.rule, "endpoint": route.endpoint, "reason": reason})
            continue

        concrete_path = substitute_route_arguments(route.rule, id_map)
        canonical = normalize_parameterized_rule(route.rule)
        payload = None
        if json_body_by_rule:
            payload = json_body_by_rule.get(route.rule) or json_body_by_rule.get(canonical)

        for method in route.methods:
            open_kwargs: Dict[str, Any] = {
                "method": method,
                "headers": dict(req_headers),
                "follow_redirects": False,
            }
            if method in {"POST", "PUT", "PATCH"}:
                open_kwargs["json"] = payload if payload is not None else {}

            resp = client.open(concrete_path, **open_kwargs)
            checked.append({
                "rule": route.rule,
                "path": concrete_path,
                "method": method,
                "endpoint": route.endpoint,
                "status_code": resp.status_code,
            })
            err = evaluate_idor_result(
                rule=route.rule,
                method=method,
                endpoint=route.endpoint,
                status_code=resp.status_code,
                allowlist=allowlist,
            )
            if err is not None:
                failures.append(err)

    if failures:
        raise AssertionError(
            f"{len(failures)} parameterized route(s) failed cross-user IDOR enforcement:\n- "
            + "\n- ".join(failures)
        )

    return {
        "total_parameterized_rules": len(routes),
        "checked_requests": checked,
        "allowlisted_routes": skipped_allowlist,
    }
