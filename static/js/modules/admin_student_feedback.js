/**
 * Maintainer Student Value Feedback Dashboard (static/js/modules/admin_student_feedback.js)
 * =========================================================================================
 * Fetches aggregate anonymous metrics, deterministic themes, and the report triage queue.
 * Uses Chart.js with Okabe-Ito colorblind-safe colors, dark mode theme updates, and
 * safe DOM construction exclusively (zero innerHTML with untrusted data).
 */

import { getCsrfToken } from "./utils.js";
import { OKABE_ITO, getChartThemeTokens } from "./chart_palette.js";

function clearNode(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function showLoading(container, label) {
  clearNode(container);
  container.setAttribute("aria-busy", "true");
  const p = makeEl("p", "small text-body-secondary mb-0", { role: "status", "aria-live": "polite" });
  p.textContent = label;
  container.appendChild(p);
}

function showEmpty(container, message, title) {
  container.removeAttribute("aria-busy");
  clearNode(container);
  const box = makeEl("div", "border rounded-3 p-3 text-center text-body-secondary", { role: "status" });
  if (title) {
    const h = makeEl("div", "fw-semibold small mb-1");
    h.textContent = title;
    box.appendChild(h);
  }
  const p = makeEl("p", "small mb-0");
  p.textContent = message;
  box.appendChild(p);
  container.appendChild(box);
}

function showError(container, message, retryFn) {
  container.removeAttribute("aria-busy");
  clearNode(container);
  const box = makeEl("div", "alert alert-danger py-2 px-3 small mb-0", { role: "alert" });
  const p = makeEl("span", "me-2");
  p.textContent = message;
  box.appendChild(p);
  if (typeof retryFn === "function") {
    const btn = makeEl("button", "btn btn-sm btn-outline-danger rounded-pill px-2 py-0", { type: "button" });
    btn.textContent = "Retry";
    btn.addEventListener("click", retryFn);
    box.appendChild(btn);
  }
  container.appendChild(box);
}

function replaceNode(container, content) {
  container.removeAttribute("aria-busy");
  clearNode(container);
  container.appendChild(content);
}

const charts = new Map();
let latestOverview = null;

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

function authHeaders() {
  const csrf = typeof getCsrfToken === "function" ? getCsrfToken() : "";
  const headers = { "Content-Type": "application/json", Accept: "application/json" };
  if (csrf) headers["X-CSRFToken"] = csrf;
  return headers;
}

function setText(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = String(val);
}

function destroyChart(id) {
  const existing = charts.get(id);
  if (existing && typeof existing.destroy === "function") existing.destroy();
  charts.delete(id);
}

function renderChart(canvasId, config) {
  destroyChart(canvasId);
  const canvas = document.getElementById(canvasId);
  if (!canvas || typeof window === "undefined" || !window.Chart) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  charts.set(canvasId, new window.Chart(ctx, config));
}

function renderOverviewCharts(data) {
  const isDark = document.documentElement.getAttribute("data-bs-theme") === "dark";
  const tokens = getChartThemeTokens(isDark);
  const summary = data.summary || {};

  renderChart("svfChartPosNeg", {
    type: "doughnut",
    data: {
      labels: ["Thumbs Up", "Thumbs Down"],
      datasets: [
        {
          data: [summary.thumbs_up || 0, summary.thumbs_down || 0],
          backgroundColor: [OKABE_ITO.bluishGreen, OKABE_ITO.vermillion],
          borderWidth: 1,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: tokens.text } } },
    },
  });

  const byActivity = data.by_activity || [];
  renderChart("svfChartByActivity", {
    type: "bar",
    data: {
      labels: byActivity.map((r) => r.activity_label),
      datasets: [
        {
          label: "Satisfaction %",
          data: byActivity.map((r) => (r.satisfaction_pct === null ? 0 : r.satisfaction_pct)),
          backgroundColor: OKABE_ITO.blue,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: { ticks: { color: tokens.text }, grid: { color: tokens.grid } },
        y: { beginAtZero: true, max: 100, ticks: { color: tokens.text }, grid: { color: tokens.grid } },
      },
      plugins: { legend: { labels: { color: tokens.text } } },
    },
  });

  const trend = data.daily_trend || [];
  renderChart("svfChartTrend", {
    type: "line",
    data: {
      labels: trend.map((d) => d.date),
      datasets: [
        { label: "Thumbs Up", data: trend.map((d) => d.up), borderColor: OKABE_ITO.bluishGreen, tension: 0.2 },
        { label: "Thumbs Down", data: trend.map((d) => d.down), borderColor: OKABE_ITO.vermillion, tension: 0.2 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: { ticks: { color: tokens.text }, grid: { color: tokens.grid } },
        y: { beginAtZero: true, ticks: { color: tokens.text, precision: 0 }, grid: { color: tokens.grid } },
      },
      plugins: { legend: { labels: { color: tokens.text } } },
    },
  });

  const issues = data.top_issues || [];
  renderChart("svfChartIssues", {
    type: "bar",
    data: {
      labels: issues.map((i) => i.issue_category_label),
      datasets: [{ label: "Reports", data: issues.map((i) => i.count), backgroundColor: OKABE_ITO.orange }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      indexAxis: "y",
      scales: {
        x: { beginAtZero: true, ticks: { color: tokens.text, precision: 0 }, grid: { color: tokens.grid } },
        y: { ticks: { color: tokens.text }, grid: { color: tokens.grid } },
      },
      plugins: { legend: { display: false } },
    },
  });

  const statuses = data.report_status_distribution || [];
  renderChart("svfChartStatuses", {
    type: "doughnut",
    data: {
      labels: statuses.map((s) => s.label),
      datasets: [
        {
          data: statuses.map((s) => s.count),
          backgroundColor: [OKABE_ITO.orange, OKABE_ITO.skyBlue, OKABE_ITO.bluishGreen, OKABE_ITO.grey],
          borderWidth: 1,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: tokens.text } } },
    },
  });
}

function getFilterParams() {
  const params = new URLSearchParams();
  const map = [
    ["svfFilterActivity", "activity_type"],
    ["svfFilterRating", "rating"],
    ["svfFilterIssue", "issue_category"],
    ["svfFilterStatus", "status"],
    ["svfFilterStart", "start_date"],
    ["svfFilterEnd", "end_date"],
  ];
  map.forEach(([id, key]) => {
    const el = document.getElementById(id);
    if (el && el.value && el.value !== "all") {
      params.set(key, el.value);
    }
  });
  return params;
}

function renderThemes(data) {
  const container = document.getElementById("svfThemesContainer");
  const meta = document.getElementById("svfThemesMeta");
  if (!container) return;

  if (meta) {
    meta.textContent =
      `Last ${data.window_days} days · deterministic aggregation · ` +
      `minimum threshold ${data.min_threshold} for comment-derived themes ` +
      `(${data.suppressed_below_threshold || 0} low-volume theme(s) suppressed).`;
  }

  const themes = data.themes || [];
  if (themes.length === 0) {
    showEmpty(container, "No recurring themes meet the aggregation threshold yet.", "No themes available");
    return;
  }

  const wrapper = makeEl("div", "table-responsive");
  const table = makeEl("table", "table table-hover align-middle mb-0");
  const thead = makeEl("thead");
  const hRow = makeEl("tr");
  ["Theme", "Source", "Occurrences", "Previous Period", "Trend"].forEach((label) => {
    const th = makeEl("th", "small text-uppercase");
    th.textContent = label;
    hRow.appendChild(th);
  });
  thead.appendChild(hRow);
  table.appendChild(thead);

  const tbody = makeEl("tbody");
  themes.forEach((item) => {
    const tr = makeEl("tr");
    const tdName = makeEl("td", "fw-semibold");
    tdName.textContent = item.theme;
    const tdSrc = makeEl("td", "small text-body-secondary");
    tdSrc.textContent = item.source === "comment_keyword" ? "Sanitized comment keyword" : "Controlled category";
    const tdCount = makeEl("td", "fw-bold");
    tdCount.textContent = String(item.occurrences);
    const tdPrev = makeEl("td", "small text-body-secondary");
    tdPrev.textContent = String(item.previous_count);
    const tdTrend = makeEl("td", "small");
    const sign = item.delta > 0 ? "+" : "";
    tdTrend.textContent = `${sign}${item.delta} (${item.direction})`;
    tr.appendChild(tdName);
    tr.appendChild(tdSrc);
    tr.appendChild(tdCount);
    tr.appendChild(tdPrev);
    tr.appendChild(tdTrend);
    tbody.appendChild(tr);
  });
  table.appendChild(tbody);
  wrapper.appendChild(table);
  replaceNode(container, wrapper);
}

function renderReports(items, reloadFn) {
  const container = document.getElementById("svfAdminReportsContainer");
  setText("svfAdminReportsCount", items.length);
  if (!container) return;

  if (items.length === 0) {
    showEmpty(container, "No recommendation reports match the current filters.", "Queue is clear");
    return;
  }

  const wrapper = makeEl("div", "table-responsive");
  const table = makeEl("table", "table table-hover align-middle mb-0");
  const thead = makeEl("thead");
  const hRow = makeEl("tr");
  ["Activity / Ref", "Issue", "Explanation", "Status", "Internal Note", "Action"].forEach((label) => {
    const th = makeEl("th", "small text-uppercase");
    th.textContent = label;
    hRow.appendChild(th);
  });
  thead.appendChild(hRow);
  table.appendChild(thead);

  const tbody = makeEl("tbody");
  items.forEach((item) => {
    const tr = makeEl("tr");

    const tdRef = makeEl("td", "small");
    const strong = makeEl("strong", "d-block");
    strong.textContent = item.activity_label || item.activity_type;
    const ref = makeEl("span", "text-body-secondary");
    ref.textContent = item.recommendation_reference;
    tdRef.appendChild(strong);
    tdRef.appendChild(ref);

    const tdIssue = makeEl("td", "small");
    tdIssue.textContent = item.issue_category_label || item.issue_category;

    const tdExp = makeEl("td", "small");
    tdExp.textContent = item.explanation || "—";

    const tdStatus = makeEl("td");
    const statusSel = makeEl("select", "form-select form-select-sm", {
      "aria-label": `Status for report ${item.id}`,
    });
    [
      ["pending", "Pending"],
      ["under_review", "Under Review"],
      ["resolved", "Resolved"],
      ["dismissed", "Dismissed"],
    ].forEach(([val, lbl]) => {
      const opt = makeEl("option", "", { value: val });
      opt.textContent = lbl;
      if (item.status === val) opt.selected = true;
      statusSel.appendChild(opt);
    });
    tdStatus.appendChild(statusSel);

    const tdNote = makeEl("td");
    const noteInput = makeEl("input", "form-control form-control-sm", {
      type: "text",
      maxlength: "500",
      placeholder: "Maintainer note (private)",
      "aria-label": `Internal note for report ${item.id}`,
      value: item.internal_admin_note || "",
    });
    tdNote.appendChild(noteInput);

    const tdAction = makeEl("td");
    const saveBtn = makeEl("button", "btn btn-sm btn-outline-primary rounded-pill px-3", { type: "button" });
    saveBtn.textContent = "Save";
    saveBtn.addEventListener("click", async () => {
      saveBtn.disabled = true;
      try {
        const resp = await fetch(`/api/v1/admin/feedback/reports/${encodeURIComponent(item.id)}`, {
          method: "PATCH",
          credentials: "same-origin",
          headers: authHeaders(),
          body: JSON.stringify({
            status: statusSel.value,
            internal_admin_note: noteInput.value.trim(),
          }),
        });
        const res = await resp.json().catch(() => null);
        if (!resp.ok || !res || !res.ok) {
          throw new Error((res && res.error && res.error.message) || "Update failed.");
        }
        reloadFn();
      } catch (err) {
        const errBox = document.getElementById("svfAdminError");
        if (errBox) {
          errBox.textContent = err.message || "Failed to update report status.";
          errBox.classList.remove("d-none");
        }
      } finally {
        saveBtn.disabled = false;
      }
    });
    tdAction.appendChild(saveBtn);

    tr.appendChild(tdRef);
    tr.appendChild(tdIssue);
    tr.appendChild(tdExp);
    tr.appendChild(tdStatus);
    tr.appendChild(tdNote);
    tr.appendChild(tdAction);
    tbody.appendChild(tr);
  });
  table.appendChild(tbody);
  wrapper.appendChild(table);
  replaceNode(container, wrapper);
}

export function initAdminStudentFeedback() {
  const refreshBtn = document.getElementById("svfAdminRefreshBtn");
  const themesEl = document.getElementById("svfThemesContainer");
  const reportsEl = document.getElementById("svfAdminReportsContainer");
  if (!themesEl || !reportsEl) return;

  const errBox = document.getElementById("svfAdminError");

  async function loadAll() {
    if (errBox) errBox.classList.add("d-none");
    const params = getFilterParams();
    showLoading(themesEl, "Loading feedback themes...");
    showLoading(reportsEl, "Loading recommendation reports...");

    try {
      const [ovResp, thResp, rpResp] = await Promise.all([
        fetch(`/api/v1/admin/feedback/overview?${params.toString()}`, { credentials: "same-origin" }),
        fetch(`/api/v1/admin/feedback/themes?${params.toString()}`, { credentials: "same-origin" }),
        fetch(`/api/v1/admin/feedback/reports?${params.toString()}`, { credentials: "same-origin" }),
      ]);
      const [ovData, thData, rpData] = await Promise.all([
        ovResp.json().catch(() => null),
        thResp.json().catch(() => null),
        rpResp.json().catch(() => null),
      ]);

      if (!ovResp.ok || !ovData || !ovData.ok) {
        throw new Error((ovData && ovData.error && ovData.error.message) || "Failed to load feedback overview.");
      }

      latestOverview = ovData;
      const s = ovData.summary || {};
      setText("svfKpiTotal", s.total_feedback ?? 0);
      setText("svfKpiUp", s.thumbs_up ?? 0);
      setText("svfKpiDown", s.thumbs_down ?? 0);
      setText("svfKpiSatisfaction", s.satisfaction_pct === null || s.satisfaction_pct === undefined ? "—" : `${s.satisfaction_pct}%`);
      setText("svfKpiReports", s.total_reports ?? 0);
      setText("svfKpiPending", s.pending_reports ?? 0);
      renderOverviewCharts(ovData);

      if (thResp.ok && thData && thData.ok) renderThemes(thData);
      else showError(themesEl, "Unable to load themes.", loadAll);

      if (rpResp.ok && rpData && rpData.ok) renderReports(rpData.items || [], loadAll);
      else showError(reportsEl, "Unable to load reports.", loadAll);
    } catch (err) {
      if (errBox) {
        errBox.textContent = err.message || "Unable to load feedback analytics.";
        errBox.classList.remove("d-none");
      }
      showError(themesEl, "Unable to load feedback themes.", loadAll);
      showError(reportsEl, "Unable to load recommendation reports.", loadAll);
    }
  }

  ["svfFilterActivity", "svfFilterRating", "svfFilterIssue", "svfFilterStatus", "svfFilterStart", "svfFilterEnd"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("change", loadAll);
  });
  if (refreshBtn) refreshBtn.addEventListener("click", loadAll);

  window.addEventListener("themechange", () => {
    if (latestOverview) renderOverviewCharts(latestOverview);
  });

  loadAll();
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAdminStudentFeedback);
  } else {
    initAdminStudentFeedback();
  }
}
