/**
 * Internship Relevance Score & Skill Gap Analysis Module
 * ======================================================
 * Powers filtering, sorting, resume-version switching, custom JD scoring,
 * multi-internship comparison, and saving improvement tasks to roadmap.
 *
 * Security: Uses safe DOM builders (createElement / textContent) only.
 */

import { getCsrfToken } from "./utils.js";
import { SkeletonLoader } from "./skeleton-loader.js";

function makeEl(tag, className, attrs) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (attrs) {
    Object.keys(attrs).forEach((k) => {
      if (attrs[k] !== undefined && attrs[k] !== null) {
        node.setAttribute(k, String(attrs[k]));
      }
    });
  }
  return node;
}

function scoreClass(score) {
  if (score === null || score === undefined) return "ir-score-low";
  if (score >= 70) return "ir-score-high";
  if (score >= 45) return "ir-score-mid";
  return "ir-score-low";
}

function formatScore(score) {
  if (score === null || score === undefined || !Number.isFinite(Number(score))) return "—";
  const num = Number(score);
  return `${Number.isInteger(num) ? num : num.toFixed(1)}/100`;
}

function authHeaders() {
  const csrf = typeof getCsrfToken === "function" ? getCsrfToken() : "";
  const headers = { "Content-Type": "application/json", Accept: "application/json" };
  if (csrf) headers["X-CSRFToken"] = csrf;
  return headers;
}

function buildDetailHref(internshipId, state) {
  const params = new URLSearchParams();
  if (state.analysisId) params.set("analysis_id", state.analysisId);
  if (state.role) params.set("role", state.role);
  if (state.skills) params.set("skills", state.skills);
  const qs = params.toString();
  return `/internship-match/${encodeURIComponent(internshipId)}${qs ? `?${qs}` : ""}`;
}

export function initInternshipMatchDashboard() {
  const listEl = document.getElementById("irListingsGrid");
  if (!listEl) return;

  const analysisSelect = document.getElementById("irAnalysisSelect");
  const roleInput = document.getElementById("irRoleInput");
  const skillsInput = document.getElementById("irSkillsInput");
  const locationSelect = document.getElementById("irLocationFilter");
  const roleFilterSelect = document.getElementById("irRoleFilter");
  const sortSelect = document.getElementById("irSortSelect");
  const applyProfileBtn = document.getElementById("irApplyProfileBtn");
  const compareBtn = document.getElementById("irCompareBtn");
  const comparePanel = document.getElementById("irComparePanel");
  const compareTableWrap = document.getElementById("irCompareTableWrap");
  const countBadge = document.getElementById("irTotalCount");
  const customForm = document.getElementById("irCustomCalcForm");
  const customResult = document.getElementById("irCustomCalcResult");

  const selectedCompare = new Set();
  const guard = SkeletonLoader.createRequestGuard();

  function currentState() {
    return {
      analysisId: analysisSelect ? analysisSelect.value.trim() : "",
      role: roleInput ? roleInput.value.trim() : "",
      skills: skillsInput ? skillsInput.value.trim() : "",
      location: locationSelect ? locationSelect.value : "all",
      roleFilter: roleFilterSelect ? roleFilterSelect.value : "all",
      sort: sortSelect ? sortSelect.value : "relevance",
    };
  }

  function updateCompareBtn() {
    if (!compareBtn) return;
    compareBtn.disabled = selectedCompare.size < 2;
    compareBtn.textContent = `Compare Selected (${selectedCompare.size})`;
  }

  function renderListings(items, state) {
    if (countBadge) countBadge.textContent = `${items.length} internship(s)`;
    if (items.length === 0) {
      SkeletonLoader.showEmpty(listEl, "No internships matched your current filters. Clear a filter to view all opportunities.", {
        title: "No matches found",
      });
      return;
    }

    const row = makeEl("div", "row g-3");
    items.forEach((item) => {
      const col = makeEl("div", "col-12 col-lg-6");
      const card = makeEl("article", "ir-card");

      const top = makeEl("div", "d-flex justify-content-between align-items-start gap-2 mb-2");
      const titleWrap = makeEl("div");
      const h = makeEl("h3", "h6 fw-bold mb-0");
      h.textContent = item.title || "Internship";
      const co = makeEl("div", "small text-body-secondary");
      co.textContent = `${item.company || "Company"} · ${item.location || "Not specified"}`;
      titleWrap.appendChild(h);
      titleWrap.appendChild(co);

      const pill = makeEl("span", `ir-score-pill ${scoreClass(item.relevance_score)}`, {
        title: item.disclaimer || "Estimated alignment only, not selection probability.",
      });
      pill.textContent = `Relevance: ${formatScore(item.relevance_score)}`;
      top.appendChild(titleWrap);
      top.appendChild(pill);
      card.appendChild(top);

      const meta = makeEl("div", "d-flex flex-wrap gap-2 mb-2 small text-body-secondary");
      meta.textContent = `${item.salary_range || "Stipend N/A"} · ${item.deadline || "Deadline N/A"}`;
      card.appendChild(meta);

      const reqWrap = makeEl("div", "d-flex flex-wrap gap-1 mb-2");
      (item.required_skills || []).slice(0, 6).forEach((s) => {
        const tag = makeEl("span", "ir-skill-tag");
        tag.textContent = s;
        reqWrap.appendChild(tag);
      });
      card.appendChild(reqWrap);

      const stats = makeEl("div", "small mb-2");
      stats.textContent =
        `Matched: ${item.matched_count || 0} · Missing Required: ${item.missing_required_count || 0} · Missing Preferred: ${item.missing_preferred_count || 0}`;
      card.appendChild(stats);

      if (item.eligibility_warnings && item.eligibility_warnings.length > 0) {
        const warn = makeEl("div", "ir-warning-box mb-3");
        warn.textContent = item.eligibility_warnings[0];
        card.appendChild(warn);
      }

      const footer = makeEl("div", "mt-auto pt-2 border-top d-flex flex-wrap justify-content-between align-items-center gap-2");
      const checkLabel = makeEl("label", "form-check-label small d-flex align-items-center gap-1");
      const cb = makeEl("input", "form-check-input mt-0", {
        type: "checkbox",
        "data-compare-id": item.id,
        "aria-label": `Select ${item.title} for comparison`,
      });
      cb.checked = selectedCompare.has(item.id);
      cb.addEventListener("change", () => {
        if (cb.checked) {
          if (selectedCompare.size >= 5) {
            cb.checked = false;
            return;
          }
          selectedCompare.add(item.id);
        } else {
          selectedCompare.delete(item.id);
        }
        updateCompareBtn();
      });
      const cbText = makeEl("span");
      cbText.textContent = "Compare";
      checkLabel.appendChild(cb);
      checkLabel.appendChild(cbText);

      const actions = makeEl("div", "d-flex flex-wrap gap-2");
      const detailLink = makeEl("a", "btn btn-sm btn-outline-primary rounded-pill px-3", {
        href: buildDetailHref(item.id, state),
      });
      detailLink.textContent = "View Skill Match";

      const applyLink = makeEl("a", "btn btn-sm btn-primary rounded-pill px-3", {
        href: item.apply_url || "#",
        target: "_blank",
        rel: "noopener noreferrer",
      });
      applyLink.textContent = "Apply Now";

      actions.appendChild(detailLink);
      actions.appendChild(applyLink);
      footer.appendChild(checkLabel);
      footer.appendChild(actions);
      card.appendChild(footer);

      col.appendChild(card);
      row.appendChild(col);
    });
    SkeletonLoader.replace(listEl, row);
  }

  async function loadListings() {
    const req = guard.next();
    const state = currentState();
    const params = new URLSearchParams();
    if (state.analysisId) params.set("analysis_id", state.analysisId);
    if (state.role) params.set("role", state.role);
    if (state.skills) params.set("skills", state.skills);
    if (state.location && state.location !== "all") params.set("location", state.location);
    if (state.roleFilter && state.roleFilter !== "all") params.set("role_filter", state.roleFilter);
    if (state.sort) params.set("sort", state.sort);

    SkeletonLoader.show(listEl, "job-listing", { count: 4, label: "Calculating internship relevance scores..." });
    try {
      const resp = await fetch(`/api/v1/internships/relevance?${params.toString()}`, {
        credentials: "same-origin",
        signal: req.signal,
      });
      const data = await resp.json().catch(() => null);
      if (!req.isCurrent()) return;
      if (!resp.ok || !data || !data.ok) {
        throw new Error((data && data.error && data.error.message) || "Unable to score internships.");
      }
      renderListings(data.internships || [], state);
    } catch (err) {
      if (!req.isCurrent() || (err && err.name === "AbortError")) return;
      SkeletonLoader.showError(listEl, err.message || "Unable to score internships.", loadListings);
    }
  }

  async function runComparison() {
    if (!comparePanel || !compareTableWrap || selectedCompare.size < 2) return;
    const state = currentState();
    comparePanel.classList.remove("d-none");
    SkeletonLoader.show(compareTableWrap, "table", { rows: 4, cols: selectedCompare.size + 1, label: "Comparing internships..." });

    try {
      const resp = await fetch("/api/v1/internships/compare", {
        method: "POST",
        credentials: "same-origin",
        headers: authHeaders(),
        body: JSON.stringify({
          internship_ids: Array.from(selectedCompare),
          analysis_id: state.analysisId || undefined,
          role: state.role || undefined,
          skills: state.skills || undefined,
        }),
      });
      const data = await resp.json().catch(() => null);
      if (!resp.ok || !data || !data.ok) {
        throw new Error((data && data.error && data.error.message) || "Comparison failed.");
      }
      const items = data.comparisons || [];
      const wrap = makeEl("div", "table-responsive");
      const table = makeEl("table", "table table-bordered align-middle mb-0 small");
      const thead = makeEl("thead");
      const hr = makeEl("tr");
      const corner = makeEl("th");
      corner.textContent = "Metric";
      hr.appendChild(corner);
      items.forEach((it) => {
        const th = makeEl("th");
        th.textContent = `${it.internship.title} (${it.internship.company})`;
        hr.appendChild(th);
      });
      thead.appendChild(hr);
      table.appendChild(thead);

      const tbody = makeEl("tbody");
      const rows = [
        ["Relevance Score", (it) => formatScore(it.relevance_score)],
        ["Matched Skills", (it) => (it.matched_skills || []).map((s) => s.skill).join(", ") || "None"],
        ["Missing Required", (it) => (it.missing_required_skills || []).map((s) => s.skill).join(", ") || "None"],
        ["Missing Preferred", (it) => (it.missing_preferred_skills || []).map((s) => s.skill).join(", ") || "None"],
        ["Deadline", (it) => it.internship.deadline || "Not confirmed"],
        ["Warnings", (it) => (it.important_requirements.warnings || []).join(" ") || "None"],
      ];
      rows.forEach(([label, getter]) => {
        const tr = makeEl("tr");
        const th = makeEl("th", "text-nowrap");
        th.textContent = label;
        tr.appendChild(th);
        items.forEach((it) => {
          const td = makeEl("td");
          td.textContent = getter(it);
          tr.appendChild(td);
        });
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      wrap.appendChild(table);
      SkeletonLoader.replace(compareTableWrap, wrap);
    } catch (err) {
      SkeletonLoader.showError(compareTableWrap, err.message || "Comparison failed.", runComparison);
    }
  }

  if (applyProfileBtn) applyProfileBtn.addEventListener("click", loadListings);
  if (locationSelect) locationSelect.addEventListener("change", loadListings);
  if (roleFilterSelect) roleFilterSelect.addEventListener("change", loadListings);
  if (sortSelect) sortSelect.addEventListener("change", loadListings);
  if (compareBtn) compareBtn.addEventListener("click", runComparison);

  if (customForm && customResult) {
    customForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const state = currentState();
      const title = (document.getElementById("irCustomTitle")?.value || "").trim();
      const desc = (document.getElementById("irCustomDesc")?.value || "").trim();
      const req = (document.getElementById("irCustomReq")?.value || "").trim();
      const pref = (document.getElementById("irCustomPref")?.value || "").trim();
      SkeletonLoader.show(customResult, "card", { label: "Calculating match score..." });

      try {
        const resp = await fetch("/api/v1/internships/relevance/calculate", {
          method: "POST",
          credentials: "same-origin",
          headers: authHeaders(),
          body: JSON.stringify({
            title: title || "Custom Internship",
            description: desc,
            required_skills: req,
            preferred_skills: pref,
            analysis_id: state.analysisId || undefined,
            role: state.role || undefined,
            skills: state.skills || undefined,
          }),
        });
        const data = await resp.json().catch(() => null);
        if (!resp.ok || !data || !data.ok) {
          throw new Error((data && data.error && data.error.message) || "Calculation failed.");
        }
        const a = data.analysis;
        const box = makeEl("div", "ir-panel mt-3");
        const head = makeEl("div", "d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2");
        const t = makeEl("strong");
        t.textContent = a.internship.title;
        const pill = makeEl("span", `ir-score-pill ${scoreClass(a.relevance_score)}`);
        pill.textContent = `Relevance: ${formatScore(a.relevance_score)}`;
        head.appendChild(t);
        head.appendChild(pill);
        box.appendChild(head);

        const summary = makeEl("p", "small mb-1");
        summary.textContent =
          `Matched: ${(a.matched_skills || []).map((s) => s.skill).join(", ") || "None"} · ` +
          `Missing Required: ${(a.missing_required_skills || []).map((s) => s.skill).join(", ") || "None"} · ` +
          `Missing Preferred: ${(a.missing_preferred_skills || []).map((s) => s.skill).join(", ") || "None"}`;
        box.appendChild(summary);

        const disc = makeEl("p", "small text-body-secondary mb-0");
        disc.textContent = a.disclaimer;
        box.appendChild(disc);
        SkeletonLoader.replace(customResult, box);
      } catch (err) {
        SkeletonLoader.showError(customResult, err.message || "Could not analyze description.");
      }
    });
  }

  updateCompareBtn();
  loadListings();
}

export function initSaveRoadmapButton() {
  const btn = document.getElementById("irSaveRoadmapBtn");
  const statusEl = document.getElementById("irSaveRoadmapStatus");
  if (!btn) return;

  btn.addEventListener("click", async () => {
    const internshipId = btn.getAttribute("data-internship-id") || "";
    const analysisId = btn.getAttribute("data-analysis-id") || "";
    const rawTasks = btn.getAttribute("data-tasks") || "[]";
    let tasks = [];
    try {
      tasks = JSON.parse(rawTasks);
    } catch {
      tasks = [];
    }
    if (!analysisId) {
      if (statusEl) {
        statusEl.textContent = "Select a saved resume analysis on the Internship Match page to save roadmap tasks.";
        statusEl.className = "small text-warning mt-2 mb-0";
      }
      return;
    }
    btn.disabled = true;
    try {
      const resp = await fetch(`/api/v1/internships/${encodeURIComponent(internshipId)}/save-roadmap`, {
        method: "POST",
        credentials: "same-origin",
        headers: authHeaders(),
        body: JSON.stringify({ analysis_id: analysisId, tasks }),
      });
      const data = await resp.json().catch(() => null);
      if (!resp.ok || !data || !data.ok) {
        throw new Error((data && data.error && data.error.message) || "Could not save roadmap tasks.");
      }
      if (statusEl) {
        statusEl.textContent = `Saved ${data.saved_count} task(s) to your roadmap progress.`;
        statusEl.className = "small text-success mt-2 mb-0";
      }
    } catch (err) {
      if (statusEl) {
        statusEl.textContent = err.message || "Could not save roadmap tasks.";
        statusEl.className = "small text-danger mt-2 mb-0";
      }
    } finally {
      btn.disabled = false;
    }
  });
}

if (typeof document !== "undefined") {
  const boot = () => {
    initInternshipMatchDashboard();
    initSaveRoadmapButton();
  };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
}
