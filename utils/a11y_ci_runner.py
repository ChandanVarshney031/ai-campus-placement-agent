"""
Automated Accessibility CI Runner & Baseline Gate (#2320).
=========================================================
Renders the five main student-facing pages (`home`, `upload`, `results`,
`interview`, `tracker`) against isolated SQLite fixtures, runs `axe-core`
(via headless Playwright Chromium, with deterministic BeautifulSoup fallback
only when explicitly permitted), fails on unbaselined `serious` and
`critical` violations, tracks known issues in `.accessibility-baseline.json`
with required issue tracker links, and outputs Markdown job summaries.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import socket
import tempfile
import threading
import time
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

FAILING_IMPACTS: frozenset[str] = frozenset({"serious", "critical"})

# 5 core pages required by #2320: (page_key, route_path, template_name, requires_auth, axe_scope_selector)
MAIN_A11Y_PAGES: Tuple[Tuple[str, str, str, bool, Optional[str]], ...] = (
    ("home", "/", "index.html", False, None),
    ("upload", "/#analyzeForm", "index.html", True, "#analyzeForm"),
    ("results", "/dashboard/fixture_a11y_1", "dashboard.html", True, None),
    ("interview", "/interview/fixture_a11y_1", "interview.html", True, None),
    ("tracker", "/tracker", "applications.html", True, None),
)

_ISSUE_URL_RE = re.compile(r"^https?://[^\s]+/issues/\d+(?:[#?].*)?$|^https?://[^\s]+$")


@dataclass
class A11yViolation:
    page: str
    route: str
    template: str
    rule_id: str
    impact: str
    target: str
    summary: str
    help_url: str = ""
    issue_url: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def validate_baseline_entry(entry: Any, index: int) -> Dict[str, Any]:
    """Validates a baseline entry and enforces a valid `issue_url` link."""
    if not isinstance(entry, dict):
        raise ValueError(f"Baseline entry #{index} must be a JSON object.")

    page = str(entry.get("page") or "").strip().lower()
    rule_id = str(entry.get("rule_id") or "").strip()
    impact = str(entry.get("impact") or "").strip().lower()
    target = str(entry.get("target") or "").strip()
    issue_url = str(entry.get("issue_url") or "").strip()

    if not page or not rule_id or not impact or not target:
        raise ValueError(
            f"Baseline entry #{index} must specify non-empty 'page', 'rule_id', 'impact', and 'target'."
        )
    if impact not in ("critical", "serious", "moderate", "minor"):
        raise ValueError(f"Baseline entry #{index} has invalid impact '{impact}'.")
    if not issue_url or not _ISSUE_URL_RE.match(issue_url):
        raise ValueError(
            f"Baseline entry #{index} ({page}:{rule_id}) must include a valid 'issue_url' link."
        )

    return {
        "page": page,
        "route": str(entry.get("route") or ""),
        "rule_id": rule_id,
        "impact": impact,
        "target": target,
        "issue_url": issue_url,
        "reason": str(entry.get("reason") or "").strip(),
        "count": max(1, int(entry.get("count", 1) or 1)),
    }


def load_a11y_baseline(baseline_path: pathlib.Path) -> Dict[str, Any]:
    """Loads `.accessibility-baseline.json` and enforces issue URLs on all known issues."""
    if not baseline_path.exists():
        return {"schema_version": "1.0", "entries": []}
    raw = json.loads(baseline_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Accessibility baseline file must be a JSON object.")
    raw_entries = raw.get("entries") or []
    if not isinstance(raw_entries, list):
        raise ValueError("Accessibility baseline 'entries' must be a JSON array.")
    validated = [validate_baseline_entry(item, idx) for idx, item in enumerate(raw_entries)]
    return {
        "schema_version": str(raw.get("schema_version") or "1.0"),
        "entries": validated,
    }


def save_a11y_baseline(
    baseline_path: pathlib.Path,
    violations: Sequence[A11yViolation],
    *,
    default_issue_url: str,
) -> int:
    """Writes serious/critical violations to baseline JSON with required issue links."""
    if not default_issue_url or not _ISSUE_URL_RE.match(default_issue_url.strip()):
        raise ValueError("A valid `default_issue_url` is required when creating baseline entries.")

    grouped: Counter[Tuple[str, str, str, str]] = Counter()
    meta: Dict[Tuple[str, str, str, str], A11yViolation] = {}
    for v in violations:
        if v.impact not in FAILING_IMPACTS:
            continue
        key = (v.page, v.rule_id, v.impact, v.target)
        grouped[key] += 1
        meta.setdefault(key, v)

    entries = [
        {
            "page": page,
            "route": meta[(page, rule_id, impact, target)].route,
            "rule_id": rule_id,
            "impact": impact,
            "target": target,
            "count": count,
            "issue_url": default_issue_url.strip(),
            "reason": meta[(page, rule_id, impact, target)].summary,
        }
        for (page, rule_id, impact, target), count in sorted(grouped.items())
    ]
    payload = {
        "schema_version": "1.0",
        "tracked_impacts": sorted(FAILING_IMPACTS),
        "entries": entries,
    }
    baseline_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return len(entries)


def normalize_axe_results(
    raw_axe: Dict[str, Any],
    *,
    page_key: str,
    route: str,
    template_name: str,
) -> List[A11yViolation]:
    """Normalizes `axe.run()` JSON output into flat `A11yViolation` entries per node/rule."""
    results: List[A11yViolation] = []
    for v in raw_axe.get("violations") or []:
        rule_id = str(v.get("id") or "axe-rule")
        impact = str(v.get("impact") or "moderate").strip().lower()
        help_text = str(v.get("help") or v.get("description") or rule_id).strip()
        help_url = str(v.get("helpUrl") or "").strip()
        nodes = v.get("nodes") or []
        if not nodes:
            results.append(
                A11yViolation(
                    page=page_key,
                    route=route,
                    template=template_name,
                    rule_id=rule_id,
                    impact=impact,
                    target="document",
                    summary=help_text,
                    help_url=help_url,
                )
            )
            continue
        for node in nodes:
            target_list = node.get("target") or ["document"]
            target_str = ", ".join(str(t) for t in target_list)
            failure_summary = str(node.get("failureSummary") or help_text).strip().replace("\n", " ")
            results.append(
                A11yViolation(
                    page=page_key,
                    route=route,
                    template=template_name,
                    rule_id=rule_id,
                    impact=impact,
                    target=target_str[:180],
                    summary=f"{help_text}: {failure_summary}"[:280],
                    help_url=help_url,
                )
            )
    return results


def normalize_fallback_violations(
    html_content: str,
    *,
    page_key: str,
    route: str,
    template_name: str,
) -> List[A11yViolation]:
    """Fallback adapter converting `utils.accessibility_audit` findings into `A11yViolation`."""
    from utils.accessibility_audit import audit_html_accessibility

    findings = audit_html_accessibility(html_content or "", page_name=route, check_inline_contrast=True)
    return [
        A11yViolation(
            page=page_key,
            route=route,
            template=template_name,
            rule_id=f.rule_id,
            impact=str(f.severity or "moderate").lower(),
            target=str(f.location or route)[:180],
            summary=str(f.message or "")[:280],
        )
        for f in findings
    ]


def partition_a11y_violations(
    violations: Sequence[A11yViolation],
    baseline_data: Dict[str, Any],
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Separates findings into:
      - `failing`: unbaselined `serious` or `critical` violations
      - `baselined`: known violations matched in `.accessibility-baseline.json` (with `issue_url`)
      - `informational`: `moderate` or `minor` violations (logged cleanly, non-blocking)
    """
    budget: Counter[Tuple[str, str, str]] = Counter()
    issue_urls: Dict[Tuple[str, str, str], str] = {}

    for entry in baseline_data.get("entries") or []:
        key = (str(entry["page"]).lower(), str(entry["rule_id"]), str(entry["target"]))
        budget[key] += max(1, int(entry.get("count", 1) or 1))
        issue_urls[key] = str(entry["issue_url"])

    failing: List[Dict[str, Any]] = []
    baselined: List[Dict[str, Any]] = []
    informational: List[Dict[str, Any]] = []

    for v in violations:
        key = (v.page.lower(), v.rule_id, v.target)
        wildcard_key = (v.page.lower(), v.rule_id, "*")
        matched_key: Optional[Tuple[str, str, str]] = None
        if budget[key] > 0:
            matched_key = key
        else:
            # Support matching CSS `#id` selector against fallback locator `identifier='...'`
            for candidate_key, remaining in budget.items():
                if remaining <= 0:
                    continue
                c_page, c_rule, c_target = candidate_key
                if c_page == v.page.lower() and c_rule == v.rule_id and c_target.startswith("#"):
                    id_name = c_target[1:]
                    if f"identifier='{id_name}'" in v.target or f"#{id_name}" in v.target:
                        matched_key = candidate_key
                        break
            if matched_key is None and budget[wildcard_key] > 0:
                matched_key = wildcard_key

        if matched_key is not None:
            budget[matched_key] -= 1
            rec = v.to_dict()
            rec["issue_url"] = issue_urls[matched_key]
            baselined.append(rec)
            continue

        rec = v.to_dict()
        if v.impact in FAILING_IMPACTS:
            failing.append(rec)
        else:
            informational.append(rec)

    return {
        "failing": failing,
        "baselined": baselined,
        "informational": informational,
    }


def format_a11y_markdown_summary(
    page_results: Sequence[Dict[str, Any]],
    partitioned: Dict[str, List[Dict[str, Any]]],
    *,
    engine: str = "axe-core",
) -> str:
    """Formats a GitHub Actions job summary listing failing serious/critical violations and baseline issue links."""
    failing = partitioned.get("failing", [])
    baselined = partitioned.get("baselined", [])
    informational = partitioned.get("informational", [])
    passed = len(failing) == 0 and all(p.get("status_code") == 200 for p in page_results)

    lines: List[str] = [
        f"## Automated Accessibility Gate ({engine}) — **{'PASS' if passed else 'FAIL'}**",
        "",
        f"- **Main Pages Audited:** {len(page_results)}",
        f"- **Failing Violations (`serious` / `critical`):** {len(failing)}",
        f"- **Tracked Baseline Issues:** {len(baselined)}",
        f"- **Informational Violations (`moderate` / `minor`):** {len(informational)}",
        "",
        "| Page | Route | Template | HTTP | Critical | Serious | Moderate/Minor | Baselined | Result |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]

    for p in page_results:
        page_key = p["page"]
        p_fail = [v for v in failing if v["page"] == page_key]
        p_base = [v for v in baselined if v["page"] == page_key]
        p_info = [v for v in informational if v["page"] == page_key]
        crit_cnt = sum(1 for v in p_fail if v["impact"] == "critical")
        ser_cnt = sum(1 for v in p_fail if v["impact"] == "serious")
        status_label = "PASS" if (not p_fail and p.get("status_code") == 200) else "FAIL"
        lines.append(
            f"| `{page_key}` | `{p['route']}` | `{p['template']}` | {p.get('status_code', 0)} | "
            f"{crit_cnt} | {ser_cnt} | {len(p_info)} | {len(p_base)} | **{status_label}** |"
        )

    if failing:
        lines.extend(["", "### Failing Serious & Critical Violations", ""])
        for v in failing[:60]:
            doc_suffix = f" ([docs]({v['help_url']}))" if v.get("help_url") else ""
            lines.append(
                f"- **[{v['impact'].upper()}]** `{v['page']}` (`{v['route']}`) — "
                f"`{v['rule_id']}` on `{v['target']}`: {v['summary']}{doc_suffix}"
            )

    if baselined:
        lines.extend(["", "### Known Tracked Accessibility Issues (Baseline)", ""])
        for v in baselined[:40]:
            lines.append(
                f"- `{v['page']}` (`{v['rule_id']}`, {v['impact']}) on `{v['target']}` — "
                f"Tracked in [issue]({v['issue_url']})"
            )

    return "\n".join(lines) + "\n"


def _seed_a11y_fixtures() -> None:
    """Seeds deterministic SQLite fixtures so home, upload, results, interview, and tracker render richly."""
    from db.interviews import create_interview_session, update_interview_session
    from utils.database import create_user, get_db_connection, init_db, save_analysis

    init_db()
    create_user(
        user_id="fixture_a11y_student",
        name="A11y Fixture Student",
        email="a11y.fixture@campus.example",
        password_hash="fixture-not-used",
    )
    save_analysis(
        analysis_id="fixture_a11y_1",
        resume_filename="a11y_resume.pdf",
        company_name="Acme Systems",
        job_description="Software Engineer designing accessible web apps and APIs.",
        results_dict={
            "ats_score": 84,
            "match_percentage": 80,
            "verdict": "Strong Match",
            "executive_summary": "Strong Python, frontend accessibility, and testing experience.",
            "summary": {
                "ats_score": 84,
                "match_percentage": 80,
                "target_ats": 75,
                "target_match": 75,
                "has_custom_jd": True,
                "verdict": "Strong Match",
            },
            "skill_gaps": [
                {"skill": "WCAG Testing", "severity": "low", "recommendation": "Run axe checks in CI."}
            ],
            "roadmap": [
                {"week": 1, "focus": "Automated Accessibility Testing", "tasks": ["Add axe assertions"]}
            ],
            "interview_questions": {
                "technical": ["How do ARIA live regions improve screen reader announcements?"],
                "hr": ["Why do you want to work on developer tools?"],
                "behavioral": ["Tell me about an accessibility bug you caught early."],
            },
        },
        student_id="fixture_a11y_student",
    )
    questions = [
        {"index": 0, "type": "Technical", "question": "Explain keyboard focus traps.", "difficulty": "Intermediate", "is_behavioral": False},
        {"index": 1, "type": "HR", "question": "Why Acme Systems?", "difficulty": "Intermediate", "is_behavioral": False},
        {"index": 2, "type": "Behavioral", "question": "Describe improving UI accessibility.", "difficulty": "Intermediate", "is_behavioral": True},
        {"index": 3, "type": "Technical", "question": "What contrast ratio does WCAG AA require?", "difficulty": "Intermediate", "is_behavioral": False},
        {"index": 4, "type": "Behavioral", "question": "Share a cross-team collaboration example.", "difficulty": "Intermediate", "is_behavioral": True},
    ]
    create_interview_session("fixture_a11y_1", "fixture_a11y_1", questions)
    update_interview_session(
        interview_id="fixture_a11y_1",
        current_question_index=1,
        answers_list=[
            {
                "question_index": 0,
                "type": "Technical",
                "question": "Explain keyboard focus traps.",
                "answer": "Always keep keyboard navigation unobstructed and restore focus on dialog close.",
                "evaluation": {"score": 88, "technical_accuracy": 90, "communication_score": 86},
            }
        ],
        completed=False,
    )
    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO job_applications (
                id, student_id, company_name, role_title, status, application_date, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "fixture_a11y_app_1",
                "fixture_a11y_student",
                "Acme Systems",
                "Software Engineer",
                "Applied",
                "2026-10-05",
                "Accessibility CI fixture entry",
            ),
        )
        conn.commit()


def run_live_accessibility_audit(
    *,
    baseline_path: pathlib.Path,
    axe_script_path: Optional[pathlib.Path] = None,
    allow_fallback: bool = False,
    page_specs: Sequence[Tuple[str, str, str, bool, Optional[str]]] = MAIN_A11Y_PAGES,
) -> Dict[str, Any]:
    """
    Renders the main application pages against seeded fixtures and runs `axe-core`
    in headless Playwright Chromium (or deterministic fallback if `allow_fallback=True`
    and browser/axe binaries are unavailable).
    """
    import config
    from routes import create_app

    baseline_data = load_a11y_baseline(baseline_path)
    orig_db = config.DATABASE_PATH
    orig_base = config.BASE_DIR

    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = os.path.join(tmpdir, "a11y_ci_fixtures.db")
        config.DATABASE_PATH = db_file
        config.BASE_DIR = tmpdir

        app = create_app()
        app.config.update({
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "ENFORCE_LOGIN_IN_TESTS": False,
            "TESTING_BYPASS_VERIFICATION": True,
        })

        try:
            _seed_a11y_fixtures()

            use_playwright_axe = False
            axe_path_resolved = axe_script_path or (pathlib.Path.cwd() / "node_modules" / "axe-core" / "axe.min.js")
            try:
                from playwright.sync_api import sync_playwright  # noqa: F401
                if axe_path_resolved.exists():
                    use_playwright_axe = True
            except Exception:
                use_playwright_axe = False

            if not use_playwright_axe and not allow_fallback:
                raise RuntimeError(
                    f"Playwright + axe-core required (checked script at {axe_path_resolved}). "
                    "Install playwright chromium and npm axe-core, or pass --allow-fallback."
                )

            all_violations: List[A11yViolation] = []
            page_results: List[Dict[str, Any]] = []

            if use_playwright_axe:
                from werkzeug.serving import make_server
                from playwright.sync_api import sync_playwright

                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                    sock.bind(("127.0.0.1", 0))
                    port = sock.getsockname()[1]

                @app.route("/__a11y_test_login/<student_id>")
                def _a11y_test_login(student_id: str):
                    from flask import session as flask_session, redirect
                    flask_session["user_id"] = student_id
                    flask_session["student_id"] = student_id
                    flask_session["user"] = {"id": student_id, "name": "A11y Fixture Student"}
                    return redirect("/")

                server = make_server("127.0.0.1", port, app, threaded=True)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                base_url = f"http://127.0.0.1:{port}"
                for _ in range(50):
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                            break
                    except OSError:
                        time.sleep(0.05)

                try:
                    with sync_playwright() as p:
                        browser = p.chromium.launch()
                        try:
                            for page_key, route, tpl_name, requires_auth, scope_sel in page_specs:
                                context = browser.new_context()
                                page = context.new_page()
                                if requires_auth:
                                    page.goto(f"{base_url}/__a11y_test_login/fixture_a11y_student", wait_until="domcontentloaded")
                                resp = page.goto(f"{base_url}{route}", wait_until="domcontentloaded")
                                status_code = resp.status if resp else 0
                                page.add_script_tag(path=str(axe_path_resolved))
                                axe_options = "{ runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] } }"
                                expr = (
                                    f"axe.run(document.querySelector({json.dumps(scope_sel)}) || document, {axe_options})"
                                    if scope_sel
                                    else f"axe.run(document, {axe_options})"
                                )
                                axe_out = page.evaluate(expr)
                                vs = normalize_axe_results(
                                    axe_out,
                                    page_key=page_key,
                                    route=route,
                                    template_name=tpl_name,
                                )
                                all_violations.extend(vs)
                                page_results.append({
                                    "page": page_key,
                                    "route": route,
                                    "template": tpl_name,
                                    "status_code": status_code,
                                })
                                context.close()
                        finally:
                            browser.close()
                finally:
                    server.shutdown()
                    thread.join(timeout=3)
                engine = "axe-core"
            else:
                with app.test_client() as client:
                    for page_key, route, tpl_name, requires_auth, _scope in page_specs:
                        with client.session_transaction() as sess:
                            sess.clear()
                            if requires_auth:
                                sess["user_id"] = "fixture_a11y_student"
                                sess["student_id"] = "fixture_a11y_student"
                                sess["user"] = {"id": "fixture_a11y_student", "name": "A11y Fixture Student"}
                        http_route = route.split("#")[0] or "/"
                        resp = client.get(http_route, follow_redirects=True)
                        status_code = int(resp.status_code)
                        html_body = resp.get_data(as_text=True)
                        vs = normalize_fallback_violations(
                            html_body,
                            page_key=page_key,
                            route=route,
                            template_name=tpl_name,
                        )
                        all_violations.extend(vs)
                        page_results.append({
                            "page": page_key,
                            "route": route,
                            "template": tpl_name,
                            "status_code": status_code,
                        })
                engine = "fallback-auditor"
        finally:
            config.DATABASE_PATH = orig_db
            config.BASE_DIR = orig_base

    partitioned = partition_a11y_violations(all_violations, baseline_data)
    passed = (
        len(partitioned["failing"]) == 0
        and all(p.get("status_code") == 200 for p in page_results)
    )
    return {
        "passed": passed,
        "engine": engine,
        "pages_audited": len(page_results),
        "failing_count": len(partitioned["failing"]),
        "baselined_count": len(partitioned["baselined"]),
        "informational_count": len(partitioned["informational"]),
        "page_results": page_results,
        "partitioned": partitioned,
        "all_violations": all_violations,
    }
