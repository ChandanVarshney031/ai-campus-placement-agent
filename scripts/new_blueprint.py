#!/usr/bin/env python3
"""Scaffold a new Flask blueprint feature with safe defaults and app registration (#3403).

Generates:
  1. ``blueprints/<slug>.py`` (user-scoped routes & validation helpers)
  2. ``templates/<slug>.html`` (extends ``base.html``, accessible labels, CSP-safe)
  3. ``static/js/<slug>.js`` (``getCsrfToken`` / ``X-CSRFToken``, ``escapeHtml``, busy state)
  4. ``tests/test_<slug>.py`` (``unittest`` + ``pytest`` compatible unit & isolation tests)

And automatically registers the blueprint in:
  5. ``routes/__init__.py`` (``from blueprints.<slug> import <slug>_bp`` + ``app.register_blueprint``)
  6. ``utils/tools_registry.py`` (``ToolRegistryEntry`` in ``TOOLS_REGISTRY``)
"""

from __future__ import annotations

import argparse
import dataclasses
import html as _html
import json
import keyword
from pathlib import Path
import re
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SNAKE_CASE_SLUG_RE = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
VALID_CATEGORIES = (
    "Resume & Profile",
    "Analysis & Readiness",
    "Practice & Coding",
    "Interview & Communication",
    "Applications & Offers",
    "Planning & Habits",
    "Guides & Community",
    "Account & System",
    "Admin & TPO",
)
DEFAULT_CATEGORY = "Planning & Habits"
DEFAULT_ICON = "fa-toolbox"

ROUTES_INIT_ANCHOR = (
    "    # Dynamic URL build error handler for backwards-compatibility with bare & alias endpoint names (#553, #2081)"
)
TOOLS_REGISTRY_ANCHOR = "\n)\n\n\ndef get_all_tools()"


class ScaffoldError(ValueError):
    """Raised when scaffold arguments or target files fail pre-flight validation."""


@dataclasses.dataclass(frozen=True)
class ScaffoldSpec:
    """Normalized parameters for scaffolding a new blueprint."""

    slug: str
    title: str
    route: str
    category: str
    description: str
    icon: str
    keywords: tuple[str, ...]
    register: bool = True

    @property
    def bp_var(self) -> str:
        """Return the blueprint variable identifier."""
        return f"{self.slug}_bp"

    @property
    def pascal_name(self) -> str:
        """Return PascalCase identifier prefix."""
        return "".join(part.capitalize() for part in self.slug.split("_") if part)


def validate_slug(raw_slug: str) -> str:
    """Validate and normalize a lowercase ``snake_case`` blueprint slug."""
    slug = (raw_slug or "").strip()
    if not slug:
        raise ScaffoldError("Blueprint slug is required (e.g., `interview_notes_sync`).")
    if len(slug) < 3 or len(slug) > 48:
        raise ScaffoldError(f"Slug '{slug}' must be between 3 and 48 characters long.")
    if not SNAKE_CASE_SLUG_RE.match(slug):
        raise ScaffoldError(
            f"Invalid slug '{slug}'. Use lowercase snake_case (letters, digits, single underscores)."
        )
    if keyword.iskeyword(slug):
        raise ScaffoldError(f"Slug '{slug}' is a reserved Python keyword.")
    return slug


def normalize_route(raw_route: Optional[str], slug: str) -> str:
    """Normalize URL route prefix (leading slash, no trailing slash)."""
    candidate = (raw_route or "").strip()
    if not candidate:
        return "/" + slug.replace("_", "-")
    if not candidate.startswith("/"):
        candidate = "/" + candidate
    candidate = candidate.rstrip("/") or "/"
    if any(ch.isspace() for ch in candidate):
        raise ScaffoldError(f"Invalid route '{candidate}': whitespace is not allowed.")
    return candidate


def normalize_title(raw_title: Optional[str], slug: str) -> str:
    """Return display title for templates and registry entries."""
    cleaned = " ".join((raw_title or "").split()).strip()
    if cleaned:
        return cleaned
    return " ".join(part.capitalize() for part in slug.split("_") if part)


def normalize_category(raw_category: Optional[str]) -> str:
    """Validate tool registry category name."""
    cleaned = (raw_category or "").strip() or DEFAULT_CATEGORY
    if cleaned not in VALID_CATEGORIES:
        raise ScaffoldError(
            f"Unknown category '{cleaned}'. Choose one of: {', '.join(VALID_CATEGORIES)}."
        )
    return cleaned


def build_spec(
    slug: str,
    *,
    title: Optional[str] = None,
    route: Optional[str] = None,
    category: Optional[str] = None,
    description: Optional[str] = None,
    icon: Optional[str] = None,
    keywords: Optional[Iterable[str]] = None,
    register: bool = True,
) -> ScaffoldSpec:
    """Build a validated `ScaffoldSpec` from CLI or programmatic inputs."""
    clean_slug = validate_slug(slug)
    clean_title = normalize_title(title, clean_slug)
    clean_route = normalize_route(route, clean_slug)
    clean_category = normalize_category(category)
    clean_desc = (description or "").strip() or (
        f"Manage your personal {clean_title.lower()} workspace with user-scoped storage."
    )
    clean_icon = (icon or "").strip() or DEFAULT_ICON
    if keywords:
        kw_list = [k.strip().lower() for k in keywords if str(k).strip()]
    else:
        kw_list = [part for part in clean_slug.split("_") if len(part) >= 2] + ["tool"]
    unique_keywords = tuple(dict.fromkeys(kw_list))[:8]
    return ScaffoldSpec(
        slug=clean_slug,
        title=clean_title,
        route=clean_route,
        category=clean_category,
        description=clean_desc,
        icon=clean_icon,
        keywords=unique_keywords,
        register=register,
    )


def render_blueprint_python(spec: ScaffoldSpec) -> str:
    """Render `blueprints/<slug>.py` source with user scoping and validation."""
    slug = spec.slug
    bp_var = spec.bp_var
    err_cls = f"{spec.pascal_name}ValidationError"
    return f'''"""{spec.title} Blueprint.

Provides user-scoped routes for {spec.title.lower()} at ``{spec.route}``.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, List

from flask import Blueprint, g, jsonify, render_template, request, session as flask_session

{bp_var} = Blueprint("{slug}", __name__)

_STORE: Dict[str, List[Dict[str, Any]]] = {{}}
_MAX_TITLE_LEN = 120


class {err_cls}(ValueError):
    """Raised when user input for {slug} fails validation."""


def _resolve_student_id() -> str:
    """Resolve the active authenticated or session-scoped student identifier."""
    uid = (
        flask_session.get("user_id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    generated = f"student-{{uuid.uuid4().hex[:12]}}"
    flask_session["user_id"] = generated
    return generated


def validate_{slug}_title(raw_title: Any) -> str:
    """Validate and normalize an item title before saving."""
    if not isinstance(raw_title, str):
        raise {err_cls}("Title must be a non-empty text string.")
    cleaned = " ".join(raw_title.split()).strip()
    if len(cleaned) < 2:
        raise {err_cls}("Title must contain at least 2 characters.")
    if len(cleaned) > _MAX_TITLE_LEN:
        raise {err_cls}(f"Title must be at most {{_MAX_TITLE_LEN}} characters.")
    return cleaned


def list_user_{slug}_items(student_id: str) -> List[Dict[str, Any]]:
    """Return all items owned strictly by ``student_id``."""
    return [dict(item) for item in _STORE.get(student_id, [])]


def create_user_{slug}_item(student_id: str, raw_title: Any) -> Dict[str, Any]:
    """Create and store a new item scoped to ``student_id``."""
    clean_title = validate_{slug}_title(raw_title)
    item = {{
        "id": uuid.uuid4().hex[:12],
        "student_id": student_id,
        "title": clean_title,
    }}
    _STORE.setdefault(student_id, []).append(item)
    return dict(item)


def delete_user_{slug}_item(student_id: str, item_id: str) -> bool:
    """Delete ``item_id`` only if owned by ``student_id``; return True if removed."""
    items = _STORE.get(student_id, [])
    for idx, item in enumerate(items):
        if item.get("id") == item_id and item.get("student_id") == student_id:
            items.pop(idx)
            return True
    return False


@{bp_var}.route("{spec.route}", methods=["GET"])
def {slug}_page():
    """Render the {spec.title} workspace."""
    student_id = _resolve_student_id()
    items = list_user_{slug}_items(student_id)
    return render_template(
        "{slug}.html",
        page_title="{spec.title}",
        items=items,
    )


@{bp_var}.route("/api{spec.route}/items", methods=["GET"])
def api_list_{slug}_items():
    """Return items belonging strictly to the active student."""
    student_id = _resolve_student_id()
    return jsonify({{"success": True, "items": list_user_{slug}_items(student_id)}}), 200


@{bp_var}.route("/api{spec.route}/items", methods=["POST"])
def api_create_{slug}_item():
    """Create a new user-scoped item."""
    student_id = _resolve_student_id()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {{}}

    try:
        item = create_user_{slug}_item(student_id, payload.get("title", ""))
    except {err_cls} as exc:
        return jsonify({{"success": False, "message": str(exc)}}), 400

    return jsonify({{"success": True, "item": item}}), 201


@{bp_var}.route("/api{spec.route}/items/<item_id>", methods=["DELETE"])
def api_delete_{slug}_item(item_id: str):
    """Delete an item owned by the active student (404 when missing or unowned)."""
    student_id = _resolve_student_id()
    if not delete_user_{slug}_item(student_id, item_id):
        return jsonify({{"success": False, "message": "Item not found."}}), 404
    return jsonify({{"success": True, "deleted_id": item_id}}), 200
'''


def render_template_html(spec: ScaffoldSpec) -> str:
    """Render `templates/<slug>.html` extending `base.html` with accessible labels."""
    slug = spec.slug
    return f'''{{% extends "base.html" %}}
{{% block title %}}{{{{ page_title or "{spec.title}" }}}} — AI Campus Placement Agent{{% endblock %}}

{{% block content %}}
<div class="container py-4">
  <header class="mb-4">
    <h1 id="{slug}Heading" class="h3 fw-bold mb-1">{spec.title}</h1>
    <p class="text-muted mb-0">{spec.description}</p>
  </header>

  <div id="{slug}StatusBanner" class="alert d-none" role="status" aria-live="polite"></div>

  <section aria-labelledby="{slug}FormHeading" class="card shadow-sm border-0 rounded-4 mb-4">
    <div class="card-header bg-transparent">
      <h2 id="{slug}FormHeading" class="h5 mb-0">Add Entry</h2>
    </div>
    <div class="card-body">
      <form id="{slug}Form" class="row g-3 align-items-end" novalidate>
        <div class="col-12 col-md-9">
          <label for="{slug}TitleInput" class="form-label fw-semibold small mb-1">
            Entry title <span class="text-danger" aria-hidden="true">*</span>
          </label>
          <input
            type="text"
            class="form-control"
            id="{slug}TitleInput"
            name="title"
            maxlength="120"
            aria-describedby="{slug}TitleHelp"
            required
          >
          <div id="{slug}TitleHelp" class="form-text small">
            Enter 2 to 120 characters. Items are private to your account.
          </div>
        </div>
        <div class="col-12 col-md-3 d-grid">
          <button type="submit" id="{slug}SubmitBtn" class="btn btn-primary">
            Save Entry
          </button>
        </div>
      </form>
    </div>
  </section>

  <section aria-labelledby="{slug}ListHeading" class="card shadow-sm border-0 rounded-4" aria-live="polite">
    <div class="card-header bg-transparent d-flex justify-content-between align-items-center">
      <h2 id="{slug}ListHeading" class="h5 mb-0">Your Saved Entries</h2>
      <span class="badge bg-secondary-subtle text-secondary rounded-pill" id="{slug}CountBadge">
        {{{{ items|length }}}}
      </span>
    </div>
    <div class="card-body">
      <ul id="{slug}ItemsList" class="list-group list-group-flush">
        {{% for item in items %}}
        <li class="list-group-item d-flex justify-content-between align-items-center gap-2" data-item-id="{{{{ item.id }}}}">
          <span>{{{{ item.title }}}}</span>
          <button
            type="button"
            class="btn btn-outline-danger btn-sm {slug}-delete-btn"
            data-item-id="{{{{ item.id }}}}"
            aria-label="Delete entry {{{{ item.title }}}}"
          >
            Delete
          </button>
        </li>
        {{% else %}}
        <li class="list-group-item text-muted small" id="{slug}EmptyState">
          No entries saved yet.
        </li>
        {{% endfor %}}
      </ul>
    </div>
  </section>
</div>
{{% endblock %}}

{{% block extra_js %}}
<script src="{{{{ url_for('static', filename='js/{slug}.js') }}}}" defer></script>
{{% endblock %}}
'''


def render_client_js(spec: ScaffoldSpec) -> str:
    """Render `static/js/<slug>.js` with CSRF header helper, escaping, and busy state."""
    slug = spec.slug
    return f'''"use strict";

document.addEventListener("DOMContentLoaded", () => {{
  const form = document.getElementById("{slug}Form");
  const titleInput = document.getElementById("{slug}TitleInput");
  const submitBtn = document.getElementById("{slug}SubmitBtn");
  const statusBanner = document.getElementById("{slug}StatusBanner");
  const itemsList = document.getElementById("{slug}ItemsList");
  const countBadge = document.getElementById("{slug}CountBadge");

  function getCsrfToken() {{
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? (meta.getAttribute("content") || "") : "";
  }}

  function csrfHeaders(extraHeaders = {{}}) {{
    const token = getCsrfToken();
    return {{
      ...extraHeaders,
      ...(token ? {{ "X-CSRFToken": token }} : {{}}),
    }};
  }}

  function escapeHtml(value) {{
    return String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => ({{
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }}[ch]));
  }}

  function announceStatus(type, message) {{
    if (!statusBanner) return;
    statusBanner.className = `alert alert-${{type}}`;
    statusBanner.textContent = message;
  }}

  function renderItems(items) {{
    if (!itemsList) return;
    itemsList.textContent = "";
    if (countBadge) {{
      countBadge.textContent = String(items.length);
    }}
    if (!items.length) {{
      const empty = document.createElement("li");
      empty.className = "list-group-item text-muted small";
      empty.textContent = "No entries saved yet.";
      itemsList.appendChild(empty);
      return;
    }}

    items.forEach((item) => {{
      const li = document.createElement("li");
      li.className = "list-group-item d-flex justify-content-between align-items-center gap-2";
      li.dataset.itemId = String(item.id || "");

      const titleSpan = document.createElement("span");
      titleSpan.textContent = String(item.title || "");

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-outline-danger btn-sm {slug}-delete-btn";
      delBtn.dataset.itemId = String(item.id || "");
      delBtn.setAttribute("aria-label", `Delete entry ${{String(item.title || "")}}`);
      delBtn.textContent = "Delete";

      li.appendChild(titleSpan);
      li.appendChild(delBtn);
      itemsList.appendChild(li);
    }});
  }}

  async function refreshItems() {{
    const resp = await fetch("/api{spec.route}/items", {{
      headers: {{ Accept: "application/json" }},
    }});
    if (!resp.ok) return;
    const data = await resp.json();
    if (data && Array.isArray(data.items)) {{
      renderItems(data.items);
    }}
  }}

  if (form) {{
    form.addEventListener("submit", async (event) => {{
      event.preventDefault();
      const title = titleInput ? titleInput.value : "";
      if (submitBtn) {{
        submitBtn.disabled = true;
        submitBtn.setAttribute("aria-busy", "true");
      }}
      try {{
        const resp = await fetch("/api{spec.route}/items", {{
          method: "POST",
          headers: csrfHeaders({{ "Content-Type": "application/json" }}),
          body: JSON.stringify({{ title }}),
        }});
        const data = await resp.json().catch(() => ({{}}));
        if (!resp.ok || !data.success) {{
          announceStatus("danger", data.message || "Unable to save entry.");
          return;
        }}
        if (titleInput) titleInput.value = "";
        announceStatus("success", "Saved entry.");
        await refreshItems();
      }} finally {{
        if (submitBtn) {{
          submitBtn.disabled = false;
          submitBtn.removeAttribute("aria-busy");
        }}
      }}
    }});
  }}

  if (itemsList) {{
    itemsList.addEventListener("click", async (event) => {{
      const btn = event.target.closest(".{slug}-delete-btn");
      if (!btn) return;
      const itemId = btn.dataset.itemId;
      if (!itemId) return;
      btn.disabled = true;
      try {{
        const resp = await fetch(`/api{spec.route}/items/${{encodeURIComponent(itemId)}}`, {{
          method: "DELETE",
          headers: csrfHeaders(),
        }});
        if (resp.ok) {{
          announceStatus("info", "Entry deleted.");
          await refreshItems();
        }}
      }} finally {{
        btn.disabled = false;
      }}
    }});
  }}
}});
'''


def render_test_python(spec: ScaffoldSpec) -> str:
    """Render `tests/test_<slug>.py` passing immediately under unittest and pytest."""
    slug = spec.slug
    bp_var = spec.bp_var
    err_cls = f"{spec.pascal_name}ValidationError"
    reg_assertions = ""
    if spec.register:
        reg_assertions = f'''
        init_src = (REPO_ROOT / "routes" / "__init__.py").read_text(encoding="utf-8")
        self.assertIn("from blueprints.{slug} import {bp_var}", init_src)
        self.assertIn("app.register_blueprint({bp_var})", init_src)
        reg_src = (REPO_ROOT / "utils" / "tools_registry.py").read_text(encoding="utf-8")
        self.assertIn('blueprint="{slug}"', reg_src)
'''
    return f'''"""Tests for {spec.title} blueprint scaffold and user isolation."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
HAS_FLASK = importlib.util.find_spec("flask") is not None


class Test{spec.pascal_name}Blueprint(unittest.TestCase):
    """Verify validation, user isolation, accessible templates, and CSRF JS helpers."""

    def test_template_js_and_registration_defaults(self) -> None:
        bp_src = (REPO_ROOT / "blueprints" / "{slug}.py").read_text(encoding="utf-8")
        self.assertIn('Blueprint("{slug}"', bp_src)
        self.assertIn("_resolve_student_id", bp_src)

        tpl_src = (REPO_ROOT / "templates" / "{slug}.html").read_text(encoding="utf-8")
        self.assertIn('{{% extends "base.html" %}}', tpl_src)
        self.assertIn('for="{slug}TitleInput"', tpl_src)
        self.assertIn('aria-live="polite"', tpl_src)

        js_src = (REPO_ROOT / "static" / "js" / "{slug}.js").read_text(encoding="utf-8")
        self.assertIn("getCsrfToken", js_src)
        self.assertIn("X-CSRFToken", js_src)
        self.assertIn("escapeHtml", js_src)
{reg_assertions}
    @unittest.skipUnless(HAS_FLASK, "Flask runtime required for unit & route execution")
    def test_validation_and_user_isolation(self) -> None:
        from blueprints.{slug} import (
            _STORE,
            {err_cls},
            create_user_{slug}_item,
            delete_user_{slug}_item,
            list_user_{slug}_items,
            validate_{slug}_title,
        )

        _STORE.clear()
        with self.assertRaises({err_cls}):
            validate_{slug}_title(" ")

        created = create_user_{slug}_item("user_alpha", "  First Entry  ")
        self.assertEqual(created["title"], "First Entry")
        self.assertEqual(len(list_user_{slug}_items("user_alpha")), 1)
        self.assertEqual(list_user_{slug}_items("user_beta"), [])

        # Cross-user deletion must fail cleanly without affecting user_alpha
        self.assertFalse(delete_user_{slug}_item("user_beta", created["id"]))
        self.assertEqual(len(list_user_{slug}_items("user_alpha")), 1)
        self.assertTrue(delete_user_{slug}_item("user_alpha", created["id"]))

    @unittest.skipUnless(HAS_FLASK, "Flask runtime required for HTTP route tests")
    def test_routes_render_and_isolate_users(self) -> None:
        from flask import Flask
        from blueprints.{slug} import _STORE, {bp_var}

        _STORE.clear()
        test_app = Flask(__name__, template_folder=str(REPO_ROOT / "templates"))
        test_app.config["TESTING"] = True
        test_app.secret_key = "test-{slug}-secret"

        @test_app.context_processor
        def _inject_defaults():
            return {{
                "csrf_token": lambda: "test-csrf-token",
                "csp_nonce": lambda: "test-nonce",
                "current_theme": "light",
            }}

        test_app.register_blueprint({bp_var})
        client_a = test_app.test_client()
        with client_a.session_transaction() as sess:
            sess["user_id"] = "student_a"

        page = client_a.get("{spec.route}")
        self.assertEqual(page.status_code, 200)
        self.assertIn({json.dumps(spec.title)}, page.get_data(as_text=True))

        create_resp = client_a.post("/api{spec.route}/items", json={{"title": "Checklist item"}})
        self.assertEqual(create_resp.status_code, 201)
        item_id = create_resp.get_json()["item"]["id"]

        client_b = test_app.test_client()
        with client_b.session_transaction() as sess:
            sess["user_id"] = "student_b"
        self.assertEqual(client_b.get("/api{spec.route}/items").get_json()["items"], [])
        self.assertEqual(client_b.delete(f"/api{spec.route}/items/{{item_id}}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
'''


def _build_routes_init_edit(init_text: str, spec: ScaffoldSpec) -> str:
    """Return updated `routes/__init__.py` content registering the new blueprint."""
    import_line = f"from blueprints.{spec.slug} import {spec.bp_var}"
    if import_line in init_text:
        return init_text
    if ROUTES_INIT_ANCHOR not in init_text:
        raise ScaffoldError(
            "Unable to locate blueprint registration anchor inside routes/__init__.py."
        )
    snippet = (
        f"    {import_line}\n"
        f"    app.register_blueprint({spec.bp_var})\n\n"
        f"{ROUTES_INIT_ANCHOR}"
    )
    return init_text.replace(ROUTES_INIT_ANCHOR, snippet, 1)


def _build_tools_registry_edit(registry_text: str, spec: ScaffoldSpec) -> str:
    """Return updated `utils/tools_registry.py` content with `ToolRegistryEntry` added."""
    if f'blueprint="{spec.slug}"' in registry_text or f"blueprint='{spec.slug}'" in registry_text:
        return registry_text
    if TOOLS_REGISTRY_ANCHOR not in registry_text:
        raise ScaffoldError(
            "Unable to locate TOOLS_REGISTRY closing anchor inside utils/tools_registry.py."
        )
    kw_literal = ", ".join(f'"{k}"' for k in spec.keywords)
    if len(spec.keywords) == 1:
        kw_literal += ","
    entry = (
        "\n    ToolRegistryEntry(\n"
        f"        id={json.dumps(spec.slug)},\n"
        f"        blueprint={json.dumps(spec.slug)},\n"
        f"        title={json.dumps(spec.title)},\n"
        f"        category={json.dumps(spec.category)},\n"
        f"        description={json.dumps(spec.description)},\n"
        f"        keywords=({kw_literal}),\n"
        f"        url={json.dumps(spec.route)},\n"
        f"        icon={json.dumps(spec.icon)},\n"
        "    ),"
    )
    return registry_text.replace(TOOLS_REGISTRY_ANCHOR, entry + TOOLS_REGISTRY_ANCHOR, 1)


def planned_files_for_spec(spec: ScaffoldSpec) -> Dict[str, str]:
    """Return mapping of repo-relative file path -> generated content."""
    return {
        f"blueprints/{spec.slug}.py": render_blueprint_python(spec),
        f"templates/{spec.slug}.html": render_template_html(spec),
        f"static/js/{spec.slug}.js": render_client_js(spec),
        f"tests/test_{spec.slug}.py": render_test_python(spec),
    }


def scaffold_blueprint(
    spec: ScaffoldSpec,
    *,
    root_dir: Path = PROJECT_ROOT,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Create generated files and register blueprint inside `root_dir`."""
    base = Path(root_dir).resolve()
    files = planned_files_for_spec(spec)
    collisions = [rel for rel in files if (base / rel).exists()]
    if collisions:
        raise ScaffoldError(
            "Aborted because target file(s) already exist: " + ", ".join(collisions)
        )

    routes_init = base / "routes" / "__init__.py"
    tools_registry = base / "utils" / "tools_registry.py"
    updated_files: List[str] = []
    new_init_text: Optional[str] = None
    new_registry_text: Optional[str] = None

    if spec.register:
        if not routes_init.is_file():
            raise ScaffoldError(f"Missing registration file: {routes_init}")
        if not tools_registry.is_file():
            raise ScaffoldError(f"Missing tools registry file: {tools_registry}")

        init_before = routes_init.read_text(encoding="utf-8")
        new_init_text = _build_routes_init_edit(init_before, spec)
        if new_init_text != init_before:
            updated_files.append("routes/__init__.py")

        reg_before = tools_registry.read_text(encoding="utf-8")
        new_registry_text = _build_tools_registry_edit(reg_before, spec)
        if new_registry_text != reg_before:
            updated_files.append("utils/tools_registry.py")

    if not dry_run:
        for rel, content in files.items():
            target = base / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        if new_init_text is not None and "routes/__init__.py" in updated_files:
            routes_init.write_text(new_init_text, encoding="utf-8")
        if new_registry_text is not None and "utils/tools_registry.py" in updated_files:
            tools_registry.write_text(new_registry_text, encoding="utf-8")

    return {
        "slug": spec.slug,
        "route": spec.route,
        "category": spec.category,
        "dry_run": dry_run,
        "created_files": list(files.keys()),
        "updated_files": updated_files,
    }


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scaffold a new user-scoped Flask blueprint, template, JS, test, and registration."
    )
    parser.add_argument(
        "positional_slug",
        nargs="?",
        default=None,
        help="Lowercase snake_case blueprint name (e.g. interview_notes_sync).",
    )
    parser.add_argument(
        "--slug",
        dest="flag_slug",
        default=None,
        help="Optional flag alias for blueprint slug.",
    )
    parser.add_argument("--title", default=None, help="Human-readable page/tool title.")
    parser.add_argument("--route", default=None, help="URL route prefix (defaults to /<kebab-slug>).")
    parser.add_argument(
        "--category",
        default=DEFAULT_CATEGORY,
        choices=VALID_CATEGORIES,
        help="TOOLS_REGISTRY category name.",
    )
    parser.add_argument("--description", default=None, help="Short registry description.")
    parser.add_argument("--icon", default=DEFAULT_ICON, help="FontAwesome icon class.")
    parser.add_argument(
        "--keywords",
        default=None,
        help="Comma-separated search keywords for TOOLS_REGISTRY.",
    )
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT, help="Repository root path.")
    parser.add_argument("--skip-registration", action="store_true", help="Do not edit routes/__init__.py or tools_registry.py.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and print plan without writing files.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint for scaffolding a new blueprint."""
    args = _parse_args(argv)
    raw_slug = args.flag_slug or args.positional_slug or ""
    kw_items = [k.strip() for k in args.keywords.split(",")] if args.keywords else None

    try:
        spec = build_spec(
            raw_slug,
            title=args.title,
            route=args.route,
            category=args.category,
            description=args.description,
            icon=args.icon,
            keywords=kw_items,
            register=not args.skip_registration,
        )
        result = scaffold_blueprint(spec, root_dir=args.root, dry_run=args.dry_run)
    except ScaffoldError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    action = "Planned" if result["dry_run"] else "Created"
    print(f"{action} blueprint '{result['slug']}' ({result['route']}):")
    for rel in result["created_files"]:
        print(f"  + {rel}")
    for rel in result["updated_files"]:
        print(f"  ~ {rel}")
    if not result["dry_run"]:
        print(f"Next: run `pytest tests/test_{result['slug']}.py` (or `python3 -m unittest tests.test_{result['slug']}`).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
