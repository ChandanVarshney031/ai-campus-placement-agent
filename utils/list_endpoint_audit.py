"""Route-introspection audit verifying every list endpoint enforces a page limit (#3405)."""
from __future__ import annotations

import ast
import dataclasses
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent

LIST_HANDLER_INDICATORS = (
    "list",
    "history",
    "logs",
    "items",
    "entries",
    "events",
    "notes",
    "goals",
    "notifications",
    "backups",
    "flags",
    "announcements",
    "suggestions",
    "trash",
    "shares",
    "applications",
    "offers",
    "reflections",
    "explanations",
    "sessions",
    "attempts",
    "drafts",
    "plans",
    "courses",
    "drives",
    "stories",
    "referrals",
    "benchmarks",
    "tracks",
    "rules",
    "programmes",
    "diffs",
    "puzzles",
    "challenges",
    "explainers",
    "skims",
    "versions",
    "disagreements",
    "blocks",
    "questions",
    "scenarios",
)

# Non-list utility/stats/settings routes whose names happen to contain a list keyword
NON_LIST_ROUTE_EXCLUSIONS: frozenset[str] = frozenset(
    {
        "/api/applications/stats",
        "/api/applications/export",
        "/api/applications/export-summary",
        "/api/applications/bulk/export",
        "/api/notifications/preferences",
        "/api/notifications/quiet-hours",
        "/api/notifications/unread-count",
        "/api/settings/practice-history",
        "/api/preferences/practice-history",
        "/api/admin/backups/verification",
        "/api/admin/backups/verify-single",
        "/api/admin/announcements/audience-preview",
        "/api/interview/practice/topics",
        "/api/interview/practice/start-from-saved",
        "/api/aptitude/topics-and-difficulties",
        "/api/aptitude/weak-topics",
        "/api/weak-topics",
        "/api/eligibility/what-if/scenarios",
        "/api/ppt-notes/export.md",
        "/api/referrals/export",
        "/api/star-stories/export",
        "/api/star-stories/export.md",
    }
)

# Legacy pre-#3405 list routes protected by register_list_endpoint_pagination_guard(app).
# Any NEW list route must handle `parse_list_limit_params` / `paginated_json_response`
# explicitly in its handler rather than relying on this frozen baseline.
GUARDED_LEGACY_LIST_ROUTES: frozenset[str] = frozenset(
    {
        "/api/admin/database/backups",
        "/api/admin/feature-flags",
        "/api/admin/announcements",
        "/api/announcements/active",
        "/api/admin/companies/pending-versions",
        "/api/goals",
        "/api/trash/items",
        "/api/account/sessions",
        "/api/coding-practice/topics",
        "/api/coding-practice/output-prediction/questions",
        "/api/coding-practice/clarifying-questions",
        "/api/interview/managerial-questions",
        "/api/interview/data-ml-questions",
        "/api/interview/sessions",
        "/api/interview-history",
        "/api/notes",
        "/api/notes/categories",
        "/api/mock-assessment/history",
        "/api/group-discussion/topics",
        "/api/interview/questions/saved-explanations",
        "/api/placement-qa",
        "/api/preparation-plans/shares",
        "/api/reflections",
        "/api/outreach-messages/drafts",
        "/api/aptitude-drill/questions",
        "/api/bullet-quantifier/questions",
        "/api/clean-code/history",
        "/api/cloud-fundamentals/questions",
        "/api/coding-practice/code-review/diffs",
        "/api/concurrency-lab/scenarios",
        "/api/core-branch-tracks",
        "/api/courses",
        "/api/ctc-benchmarks",
        "/api/admin/ctc-reports",
        "/api/degree-tracks",
        "/api/document-vault/items",
        "/api/drive-logistics/plans",
        "/api/drive-registration/drives",
        "/api/admin/drive-registration/drives",
        "/api/admin/drive-exports/drives",
        "/api/elevator-pitch/history",
        "/api/eligibility/rules",
        "/api/exam-hall/drives",
        "/api/funding-programmes",
        "/api/gd-prep/topics",
        "/api/git-simulator/scenarios",
        "/api/group-study/sessions",
        "/api/http-drill/scenarios",
        "/api/interview-puzzles",
        "/api/linux-drill/scenarios",
        "/api/aptitude/non-verbal/questions",
        "/api/oa-test-series",
        "/api/offer-auditor/rules",
        "/api/peer-rubric/sessions",
        "/api/perf-ui-sandbox/items",
        "/api/post-drive-feedback/drives",
        "/api/ppt-notes",
        "/api/admin/question-disagreements",
        "/api/resume-skim/saved",
        "/api/referrals",
        "/api/resume-versions",
        "/api/role-explainers",
        "/api/senior-stories",
        "/api/senior-stories/mine",
        "/api/admin/senior-stories/queue",
        "/api/sql-index-lab/scenarios",
        "/api/sql-sandbox/challenges",
        "/api/star-stories",
        "/api/system-design/history",
        "/api/tracker/forwarding/drafts",
        "/api/typing-test/history",
    }
)

LIMIT_PATTERNS = (
    "parse_list_limit_params",
    "paginated_json_response",
    "enforce_list_response_limits",
    "paginate_items",
    "max_limit",
    "MAX_LIST_LIMIT",
    "MAX_PAGE_SIZE",
    'args.get("limit"',
    "args.get('limit'",
    'args.get("per_page"',
    "args.get('per_page'",
    "limit=",
)


@dataclasses.dataclass(frozen=True)
class DiscoveredListRoute:
    """Introspected GET /api collection route and limit status."""

    path: str
    handler_name: str
    source_file: str
    line: int
    has_explicit_limit: bool
    has_guarded_fallback: bool

    @property
    def is_compliant(self) -> bool:
        """Return True when route has explicit limit logic or is in guarded legacy baseline."""
        return self.has_explicit_limit or self.has_guarded_fallback


@dataclasses.dataclass(frozen=True)
class ListRouteAuditReport:
    """Aggregate route-introspection report."""

    total_list_routes: int
    explicitly_limited: int
    guarded_legacy: int
    unbounded_routes: Tuple[DiscoveredListRoute, ...]

    @property
    def ok(self) -> bool:
        """Return True when every introspected list route enforces a limit."""
        return not self.unbounded_routes


def _is_list_route(path: str, handler_name: str) -> bool:
    if not path.startswith("/api") or "<" in path:
        return False
    if path in NON_LIST_ROUTE_EXCLUSIONS:
        return False
    lowered_fn = handler_name.lower()
    lowered_path = path.lower()
    return any(tok in lowered_fn or tok in lowered_path for tok in LIST_HANDLER_INDICATORS)


def _body_has_limit(body_source: str) -> bool:
    return any(token in body_source for token in LIMIT_PATTERNS)


def discover_static_list_routes(repo_root: Path = PROJECT_ROOT) -> List[DiscoveredListRoute]:
    """Discover GET `/api/*` list routes statically across `routes/` and `blueprints/`."""
    discovered: List[DiscoveredListRoute] = []
    seen_pairs: Set[Tuple[str, str]] = set()

    for folder in ("routes", "blueprints"):
        folder_path = repo_root / folder
        if not folder_path.is_dir():
            continue
        for py_path in sorted(folder_path.glob("*.py")):
            if py_path.name in {"__init__.py", "common.py"}:
                continue
            lines = py_path.read_text(encoding="utf-8", errors="ignore").splitlines()
            rel_file = py_path.relative_to(repo_root).as_posix()

            idx = 0
            while idx < len(lines):
                if ".route(" not in lines[idx]:
                    idx += 1
                    continue
                dec_lines = [lines[idx]]
                j = idx + 1
                while j < len(lines) and (
                    lines[j].lstrip().startswith("@")
                    or lines[j].lstrip().startswith((")", '"', "'", "methods"))
                ):
                    dec_lines.append(lines[j])
                    j += 1
                while j < len(lines) and not lines[j].startswith("def "):
                    if lines[j].strip() and not lines[j].lstrip().startswith(("@", "#")):
                        break
                    j += 1
                if j >= len(lines) or not lines[j].startswith("def "):
                    idx = j + 1
                    continue

                def_line = lines[j]
                fn_name = def_line.split("(", 1)[0].replace("def ", "").strip()
                k = j + 1
                while k < len(lines) and (lines[k].startswith((" ", "\t")) or not lines[k].strip()):
                    k += 1
                body_src = "\n".join(lines[j:k])
                dec_src = " ".join(dec_lines)
                route_paths = re.findall(r"\.route\(\s*[\"']([^\"']+)[\"']", dec_src)
                is_get = (
                    '"GET"' in dec_src
                    or "'GET'" in dec_src
                    or "methods=" not in dec_src
                )
                if is_get:
                    has_explicit = _body_has_limit(body_src)
                    for r_path in route_paths:
                        if not _is_list_route(r_path, fn_name):
                            continue
                        key = (r_path, fn_name)
                        if key in seen_pairs:
                            continue
                        seen_pairs.add(key)
                        discovered.append(
                            DiscoveredListRoute(
                                path=r_path,
                                handler_name=fn_name,
                                source_file=rel_file,
                                line=j + 1,
                                has_explicit_limit=has_explicit,
                                has_guarded_fallback=r_path in GUARDED_LEGACY_LIST_ROUTES,
                            )
                        )
                idx = k

    return discovered


def inspect_flask_app_list_routes(
    app: Any,
    *,
    guarded_baseline: frozenset[str] = GUARDED_LEGACY_LIST_ROUTES,
) -> List[DiscoveredListRoute]:
    """Introspect live Flask `app.url_map` GET `/api/*` list routes and inspect handler code."""
    import inspect

    routes: List[DiscoveredListRoute] = []
    seen: Set[str] = set()
    for rule in app.url_map.iter_rules():
        if "GET" not in (rule.methods or set()):
            continue
        path = str(rule.rule)
        if path in seen or not _is_list_route(path, rule.endpoint):
            continue
        view_fn = app.view_functions.get(rule.endpoint)
        if view_fn is None:
            continue
        seen.add(path)
        try:
            src = inspect.getsource(view_fn)
            src_file = inspect.getsourcefile(view_fn) or "<runtime>"
            _, start_line = inspect.getsourcelines(view_fn)
        except (OSError, TypeError):
            src = ""
            src_file = "<runtime>"
            start_line = 1
        routes.append(
            DiscoveredListRoute(
                path=path,
                handler_name=getattr(view_fn, "__name__", rule.endpoint),
                source_file=src_file,
                line=start_line,
                has_explicit_limit=_body_has_limit(src),
                has_guarded_fallback=path in guarded_baseline,
            )
        )
    return sorted(routes, key=lambda r: r.path)


def audit_list_routes(
    routes: Sequence[DiscoveredListRoute],
) -> ListRouteAuditReport:
    """Audit discovered list routes and return unbounded route violations."""
    explicit = sum(1 for r in routes if r.has_explicit_limit)
    guarded = sum(1 for r in routes if not r.has_explicit_limit and r.has_guarded_fallback)
    unbounded = tuple(r for r in routes if not r.is_compliant)
    return ListRouteAuditReport(
        total_list_routes=len(routes),
        explicitly_limited=explicit,
        guarded_legacy=guarded,
        unbounded_routes=unbounded,
    )
