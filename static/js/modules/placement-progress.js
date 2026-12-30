/**
 * Placement Preparation Progress Tracker Module
 * ==============================================
 * Renders student-scoped placement preparation metrics, Chart.js trends
 * (Okabe-Ito colorblind-safe palette), weekly activity summaries, deterministic
 * insights, roadmap checklist syncing, and chronological activity filtering.
 */

import { escapeHtml, apiFetch } from "./utils.js";
import { OKABE_ITO, getChartThemeTokens } from "./chart_palette.js";
import { isReducedMotion } from "./motion.js";

const chartInstances = new Map();
let latestPayload = null;
let currentState = {
  dateRange: "all",
  weekPeriod: "last_7_days",
  category: "all",
};

/**
 * Formats a numeric score without coercing null/missing values into 0.
 * @param {number|null|undefined} value
 * @param {string} [suffix=""]
 * @returns {string}
 */
export function formatScore(value, suffix = "") {
  if (value === null || value === undefined || typeof value === "boolean") {
    return "—";
  }
  const num = Number(value);
  if (!Number.isFinite(num)) {
    return "—";
  }
  const formatted = Number.isInteger(num) ? String(num) : num.toFixed(1);
  return `${formatted}${suffix}`;
}

/**
 * Formats a numeric delta with an explicit sign, or null if unavailable.
 * @param {number|null|undefined} value
 * @param {string} [suffix=""]
 * @returns {string|null}
 */
export function formatDelta(value, suffix = "") {
  if (value === null || value === undefined || typeof value === "boolean") {
    return null;
  }
  const num = Number(value);
  if (!Number.isFinite(num)) {
    return null;
  }
  const prefix = num > 0 ? "+" : "";
  const formatted = Number.isInteger(num) ? String(num) : num.toFixed(1);
  return `${prefix}${formatted}${suffix}`;
}

/**
 * Builds Chart.js dataset values for a time-series history, preserving null gaps.
 * @param {Array<Object>} history
 * @param {string} valueKey
 * @param {string} [labelKey="date"]
 * @returns {{labels: string[], values: Array<number|null>}}
 */
export function buildLineChartSeries(history, valueKey, labelKey = "date") {
  const rows = Array.isArray(history) ? history : [];
  const labels = [];
  const values = [];
  for (const row of rows) {
    labels.push(String((row && row[labelKey]) || "N/A"));
    const raw = row ? row[valueKey] : null;
    if (raw === null || raw === undefined || typeof raw === "boolean") {
      values.push(null);
    } else {
      const num = Number(raw);
      values.push(Number.isFinite(num) ? num : null);
    }
  }
  return { labels, values };
}

/**
 * Builds bar-chart series from readiness dimension metadata (available dimensions only).
 * @param {Array<Object>} dimensions
 * @returns {{labels: string[], values: number[]}}
 */
export function buildDimensionChartData(dimensions) {
  const list = Array.isArray(dimensions) ? dimensions : [];
  const labels = [];
  const values = [];
  for (const dim of list) {
    if (dim && dim.available && dim.score !== null && dim.score !== undefined) {
      const num = Number(dim.score);
      if (Number.isFinite(num)) {
        labels.push(String(dim.label || dim.key).split(" (")[0]);
        values.push(num);
      }
    }
  }
  return { labels, values };
}

/**
 * Reads existing localStorage roadmap checklist completions for an analysis ID.
 * @param {string|null|undefined} analysisId
 * @returns {string[]}
 */
export function readLocalRoadmapTasks(analysisId) {
  if (!analysisId || typeof localStorage === "undefined") {
    return [];
  }
  try {
    const raw = localStorage.getItem(`roadmap_tasks_${analysisId}`);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed)
      ? parsed.map((item) => String(item)).filter(Boolean)
      : [];
  } catch (_err) {
    return [];
  }
}

/**
 * Destroys any existing Chart.js instance bound to `canvasId`.
 * @param {string} canvasId
 */
export function destroyChart(canvasId) {
  const existing = chartInstances.get(canvasId);
  if (existing && typeof existing.destroy === "function") {
    existing.destroy();
  }
  chartInstances.delete(canvasId);
}

/**
 * Destroys all tracked Chart.js instances.
 */
export function destroyAllCharts() {
  for (const key of Array.from(chartInstances.keys())) {
    destroyChart(key);
  }
}

function getThemeColors() {
  const isDark =
    document.documentElement.getAttribute("data-bs-theme") === "dark";
  return getChartThemeTokens(isDark);
}

function renderChart(canvasId, config) {
  destroyChart(canvasId);
  const canvas = document.getElementById(canvasId);
  if (!canvas || typeof window === "undefined" || !window.Chart) {
    return null;
  }
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  const instance = new window.Chart(ctx, config);
  chartInstances.set(canvasId, instance);
  return instance;
}

function setText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

function toggleHidden(id, hide) {
  const el = document.getElementById(id);
  if (el) el.classList.toggle("d-none", Boolean(hide));
}

function renderOverview(data) {
  const overall = data.overall || {};
  const resume = data.resume || {};
  const coding = data.coding || {};
  const streak = data.streak || {};

  setText(
    "ppStatusLabel",
    overall.status_label || "No assessment data yet"
  );
  setText(
    "ppStatReadiness",
    formatScore(overall.readiness_score, "%")
  );
  setText(
    "ppStatReadinessSub",
    overall.dimensions_available > 0
      ? `${overall.dimensions_available} of ${overall.total_dimensions || 4} dimensions`
      : "No valid scores yet"
  );
  setText("ppStatActivities", String(overall.total_activities ?? 0));
  setText(
    "ppStatLastActive",
    streak.last_activity_date
      ? `Last: ${streak.last_activity_date}`
      : "No activity yet"
  );
  setText("ppStatResumes", String(overall.resume_analyses_completed ?? 0));
  setText(
    "ppStatLatestAts",
    `Latest ATS: ${formatScore(resume.latest_ats_score, "/100")}`
  );
  setText(
    "ppStatInterviews",
    String(overall.completed_mock_interviews ?? 0)
  );
  setText("ppStatCodingSolved", String(overall.coding_problems_solved ?? 0));
  setText(
    "ppStatCodingSub",
    coding.has_reliable_solved_status
      ? `${coding.total_attempts ?? 0} total submissions`
      : "Solved status unavailable"
  );
  setText("ppStatStreak", `${streak.current_streak ?? 0}d`);
  setText(
    "ppStatActiveDays",
    `${streak.total_active_days ?? 0} active days (best ${streak.longest_streak ?? 0}d)`
  );
  setText("ppDisclaimerText", overall.disclaimer || "");

  const dimListEl = document.getElementById("ppDimensionList");
  const dimensions = Array.isArray(overall.dimensions)
    ? overall.dimensions
    : [];
  if (dimListEl) {
    dimListEl.innerHTML = dimensions
      .map((dim) => {
        const scoreLabel = dim.available
          ? formatScore(dim.score, "/100")
          : "No data";
        const weightPct = dim.available
          ? `Active weight: ${(Number(dim.normalized_weight || 0) * 100).toFixed(0)}%`
          : `Default weight: ${(Number(dim.base_weight || 0) * 100).toFixed(0)}% (excluded)`;
        const barWidth = dim.available
          ? Math.max(0, Math.min(100, Number(dim.score) || 0))
          : 0;
        return `
          <div class="pp-dimension-row">
            <div class="d-flex justify-content-between align-items-baseline gap-2 mb-1">
              <span class="fw-semibold small">${escapeHtml(dim.label || dim.key)}</span>
              <span class="pp-mono small fw-semibold">${escapeHtml(scoreLabel)}</span>
            </div>
            <div class="pp-progress-track mb-1">
              <div class="pp-progress-fill" style="width: ${barWidth}%;"></div>
            </div>
            <div class="pp-note">${escapeHtml(weightPct)}</div>
          </div>
        `;
      })
      .join("");
  }

  const dimSeries = buildDimensionChartData(dimensions);
  const hasDims = dimSeries.values.length > 0;
  toggleHidden("ppOverviewChartWrap", !hasDims);
  toggleHidden("ppOverviewEmpty", hasDims);
  if (hasDims) {
    const tokens = getThemeColors();
    renderChart("ppOverviewChart", {
      type: "bar",
      data: {
        labels: dimSeries.labels,
        datasets: [
          {
            label: "Recorded Score",
            data: dimSeries.values,
            backgroundColor: [
              OKABE_ITO.blue,
              OKABE_ITO.bluishGreen,
              OKABE_ITO.orange,
              OKABE_ITO.reddishPurple,
            ].slice(0, dimSeries.values.length),
            borderRadius: 6,
            maxBarThickness: 56,
          },
        ],
      },
      options: {
        animation: isReducedMotion() ? false : undefined,
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: {
            ticks: { color: tokens.textColor },
            grid: { display: false },
          },
          y: {
            min: 0,
            max: 100,
            ticks: { color: tokens.textColor },
            grid: { color: tokens.gridColor },
          },
        },
      },
    });
  } else {
    destroyChart("ppOverviewChart");
  }
}

function renderResume(resume = {}) {
  setText("ppResumeTotal", String(resume.total_analyses ?? 0));
  setText("ppResumeLatest", formatScore(resume.latest_ats_score));
  const delta = formatDelta(resume.ats_score_delta);
  setText("ppResumeDelta", delta !== null ? delta : "—");

  const history = Array.isArray(resume.history) ? resume.history : [];
  const series = buildLineChartSeries(history, "ats_score", "date");
  const hasPoints = series.values.some((v) => v !== null);
  toggleHidden("ppResumeChartWrap", !hasPoints);
  toggleHidden("ppResumeEmpty", history.length > 0);

  if (hasPoints) {
    const tokens = getThemeColors();
    renderChart("ppResumeChart", {
      type: "line",
      data: {
        labels: series.labels,
        datasets: [
          {
            label: "ATS Score",
            data: series.values,
            borderColor: OKABE_ITO.blue,
            backgroundColor: "rgba(0, 114, 178, 0.1)",
            tension: 0.25,
            fill: true,
            spanGaps: true,
            pointRadius: 4,
            pointBackgroundColor: OKABE_ITO.blue,
          },
        ],
      },
      options: {
        animation: isReducedMotion() ? false : undefined,
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: {
            ticks: { color: tokens.textColor, maxRotation: 30 },
            grid: { color: tokens.gridColor },
          },
          y: {
            min: 0,
            max: 100,
            ticks: { color: tokens.textColor },
            grid: { color: tokens.gridColor },
          },
        },
      },
    });
  } else {
    destroyChart("ppResumeChart");
  }

  const tbody = document.getElementById("ppResumeTableBody");
  if (tbody) {
    tbody.innerHTML = history
      .slice()
      .reverse()
      .slice(0, 10)
      .map((row) => {
        const dStr = formatDelta(row.delta_from_previous);
        const target = [row.target_role, row.company_name]
          .filter(Boolean)
          .join(" · ");
        return `
          <tr>
            <td class="pp-mono">${escapeHtml(row.date || "—")}</td>
            <td>${escapeHtml(target || "General")}</td>
            <td class="text-end pp-mono">${escapeHtml(formatScore(row.ats_score))}</td>
            <td class="text-end pp-mono">${escapeHtml(dStr !== null ? dStr : "—")}</td>
          </tr>
        `;
      })
      .join("");
  }
}

function renderInterviews(interviews = {}) {
  setText("ppIntCompleted", String(interviews.completed_sessions ?? 0));
  setText("ppIntAverage", formatScore(interviews.average_score));
  setText("ppIntLatest", formatScore(interviews.latest_score));
  setText("ppIntHighest", formatScore(interviews.highest_score));

  const history = Array.isArray(interviews.history) ? interviews.history : [];
  const completedRows = history.filter((r) => r.completed);
  const series = buildLineChartSeries(completedRows, "score", "date");
  const hasPoints = series.values.some((v) => v !== null);
  toggleHidden("ppInterviewChartWrap", !hasPoints);
  toggleHidden("ppInterviewEmpty", history.length > 0);

  if (hasPoints) {
    const tokens = getThemeColors();
    renderChart("ppInterviewChart", {
      type: "line",
      data: {
        labels: series.labels,
        datasets: [
          {
            label: "Completed Interview Score",
            data: series.values,
            borderColor: OKABE_ITO.bluishGreen,
            backgroundColor: "rgba(0, 158, 115, 0.1)",
            tension: 0.25,
            fill: true,
            spanGaps: true,
            pointRadius: 4,
            pointStyle: "rectRot",
            pointBackgroundColor: OKABE_ITO.bluishGreen,
          },
        ],
      },
      options: {
        animation: isReducedMotion() ? false : undefined,
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: {
            ticks: { color: tokens.textColor, maxRotation: 30 },
            grid: { color: tokens.gridColor },
          },
          y: {
            min: 0,
            max: 100,
            ticks: { color: tokens.textColor },
            grid: { color: tokens.gridColor },
          },
        },
      },
    });
  } else {
    destroyChart("ppInterviewChart");
  }

  const tbody = document.getElementById("ppInterviewTableBody");
  if (tbody) {
    tbody.innerHTML = history
      .slice()
      .reverse()
      .slice(0, 10)
      .map((row) => {
        const statusBadge = row.completed
          ? '<span class="badge bg-success-subtle text-success-emphasis border">Completed</span>'
          : '<span class="badge bg-warning-subtle text-warning-emphasis border">In Progress</span>';
        return `
          <tr>
            <td class="pp-mono">${escapeHtml(row.date || "—")}</td>
            <td>${escapeHtml(row.company_name || "General")}</td>
            <td>${statusBadge}</td>
            <td class="text-end pp-mono">${escapeHtml(formatScore(row.score))}</td>
          </tr>
        `;
      })
      .join("");
  }
}

function renderCoding(coding = {}) {
  setText("ppCodeAttempts", String(coding.total_attempts ?? 0));
  setText(
    "ppCodeSolved",
    coding.has_reliable_solved_status ? String(coding.solved_count ?? 0) : "—"
  );
  setText("ppCodeRate", formatScore(coding.success_rate, "%"));

  if (coding.status_note) {
    setText("ppCodeStatusNote", coding.status_note);
    toggleHidden("ppCodeStatusNote", false);
  } else {
    toggleHidden("ppCodeStatusNote", true);
  }
  setText("ppCodeDiffNote", coding.difficulty_note || "");

  const history = Array.isArray(coding.history) ? coding.history : [];
  const diff = coding.difficulty_breakdown || {};
  const diffLabels = ["Easy", "Medium", "Hard", "Unspecified"];
  const attemptedCounts = diffLabels.map((k) => (diff[k] && diff[k].attempted) || 0);
  const solvedCounts = diffLabels.map((k) => (diff[k] && diff[k].solved) || 0);
  const hasDiffData = attemptedCounts.some((n) => n > 0);

  toggleHidden("ppCodingChartWrap", !hasDiffData);
  toggleHidden("ppCodingEmpty", history.length > 0);

  if (hasDiffData) {
    const tokens = getThemeColors();
    renderChart("ppCodingChart", {
      type: "bar",
      data: {
        labels: diffLabels,
        datasets: [
          {
            label: "Attempted Problems",
            data: attemptedCounts,
            backgroundColor: OKABE_ITO.skyBlue,
            borderRadius: 4,
          },
          {
            label: "Solved Problems",
            data: solvedCounts,
            backgroundColor: OKABE_ITO.bluishGreen,
            borderRadius: 4,
          },
        ],
      },
      options: {
        animation: isReducedMotion() ? false : undefined,
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: tokens.textColor } },
        },
        scales: {
          x: {
            ticks: { color: tokens.textColor },
            grid: { display: false },
          },
          y: {
            beginAtZero: true,
            ticks: { color: tokens.textColor, precision: 0 },
            grid: { color: tokens.gridColor },
          },
        },
      },
    });
  } else {
    destroyChart("ppCodingChart");
  }

  const tbody = document.getElementById("ppCodingTableBody");
  if (tbody) {
    tbody.innerHTML = history
      .slice(0, 10)
      .map((row) => {
        let statusHtml =
          '<span class="badge bg-secondary-subtle text-secondary-emphasis border">Unknown</span>';
        if (row.passed === true) {
          statusHtml =
            '<span class="badge bg-success-subtle text-success-emphasis border">Passed</span>';
        } else if (row.passed === false) {
          statusHtml =
            '<span class="badge bg-danger-subtle text-danger-emphasis border">Failed</span>';
        }
        return `
          <tr>
            <td>${escapeHtml(row.question_title || "Problem")}</td>
            <td>${escapeHtml(row.difficulty || "Unspecified")}</td>
            <td>${escapeHtml(row.language || "—")}</td>
            <td>${statusHtml}</td>
          </tr>
        `;
      })
      .join("");
  }
}

function renderAptitude(aptitude = {}) {
  setText("ppAptAttempts", String(aptitude.total_attempts ?? 0));
  setText("ppAptAverage", formatScore(aptitude.average_score, "%"));
  setText("ppAptLatest", formatScore(aptitude.latest_score, "%"));
  setText("ppAptHighest", formatScore(aptitude.highest_score, "%"));

  const weakEl = document.getElementById("ppAptWeakTopics");
  const weakTopics = Array.isArray(aptitude.weak_topics)
    ? aptitude.weak_topics
    : [];
  if (weakEl) {
    if (weakTopics.length > 0) {
      weakEl.innerHTML =
        '<div class="small fw-semibold mb-1">Weak topics needing practice:</div>' +
        weakTopics
          .map(
            (t) =>
              `<span class="badge bg-warning-subtle text-warning-emphasis border me-1 mb-1">${escapeHtml(t.topic || "Topic")} (${escapeHtml(formatScore(t.accuracy_percentage, "%"))})</span>`
          )
          .join("");
    } else {
      weakEl.innerHTML = "";
    }
  }

  const history = Array.isArray(aptitude.history) ? aptitude.history : [];
  toggleHidden("ppAptEmpty", history.length > 0);
  const tbody = document.getElementById("ppAptTableBody");
  if (tbody) {
    tbody.innerHTML = history
      .slice()
      .reverse()
      .slice(0, 10)
      .map(
        (row) => `
          <tr>
            <td class="pp-mono">${escapeHtml(row.date || "—")}</td>
            <td>${escapeHtml(row.test_category || "all")}</td>
            <td class="text-end pp-mono">${escapeHtml(`${row.correct_count ?? 0}/${row.total_questions ?? 0}`)}</td>
            <td class="text-end pp-mono">${escapeHtml(formatScore(row.score_percentage, "%"))}</td>
          </tr>
        `
      )
      .join("");
  }
}

function renderRoadmap(roadmap = {}, isDemo = false) {
  setText(
    "ppRoadmapSubtitle",
    roadmap.company_name
      ? `${roadmap.company_name}${roadmap.target_role ? ` · ${roadmap.target_role}` : ""}`
      : "No roadmap linked yet"
  );
  setText("ppRmTotal", String(roadmap.total_tasks ?? 0));
  setText("ppRmDone", String(roadmap.completed_tasks ?? 0));
  setText("ppRmPending", String(roadmap.pending_tasks ?? 0));
  setText("ppRmPct", formatScore(roadmap.completion_percentage, "%"));
  setText("ppRoadmapNote", roadmap.sync_note || "");

  const bar = document.getElementById("ppRmProgressBar");
  if (bar) {
    const pct = Number(roadmap.completion_percentage);
    bar.style.width = `${Number.isFinite(pct) ? Math.max(0, Math.min(100, pct)) : 0}%`;
  }

  const openLink = document.getElementById("ppOpenRoadmapLink");
  if (openLink) {
    openLink.href = roadmap.analysis_id
      ? `/dashboard/${encodeURIComponent(roadmap.analysis_id)}`
      : "/history";
  }

  const syncBtn = document.getElementById("ppSyncRoadmapBtn");
  if (syncBtn) {
    const localIds =
      !isDemo && roadmap.analysis_id
        ? readLocalRoadmapTasks(roadmap.analysis_id)
        : [];
    syncBtn.classList.toggle("d-none", isDemo || !roadmap.analysis_id);
    syncBtn.dataset.analysisId = roadmap.analysis_id || "";
    syncBtn.dataset.localCount = String(localIds.length);
    syncBtn.innerHTML =
      localIds.length > 0
        ? `<i class="fa-solid fa-arrows-rotate me-1" aria-hidden="true"></i>Sync Browser Checklist (${localIds.length})`
        : '<i class="fa-solid fa-arrows-rotate me-1" aria-hidden="true"></i>Sync Browser Checklist';
  }

  const weeksEl = document.getElementById("ppRmWeekList");
  const weeks = Array.isArray(roadmap.week_breakdown)
    ? roadmap.week_breakdown
    : [];
  if (weeksEl) {
    if (weeks.length === 0) {
      weeksEl.innerHTML =
        '<div class="pp-empty-box">No weekly roadmap tasks found yet.</div>';
    } else {
      weeksEl.innerHTML = weeks
        .map((w) => {
          const pct = Number(w.completion_percentage);
          const width = Number.isFinite(pct)
            ? Math.max(0, Math.min(100, pct))
            : 0;
          return `
            <div class="pp-dimension-row">
              <div class="d-flex justify-content-between small mb-1">
                <span class="fw-semibold">${escapeHtml(w.week)}</span>
                <span class="pp-mono">${escapeHtml(`${w.completed_tasks}/${w.total_tasks} (${formatScore(w.completion_percentage, "%")})`)}</span>
              </div>
              <div class="pp-progress-track">
                <div class="pp-progress-fill" style="width: ${width}%;"></div>
              </div>
            </div>
          `;
        })
        .join("");
    }
  }

  const outEl = document.getElementById("ppRmOutstanding");
  const pending = Array.isArray(roadmap.outstanding_tasks)
    ? roadmap.outstanding_tasks
    : [];
  if (outEl) {
    if (pending.length === 0) {
      outEl.innerHTML =
        roadmap.total_tasks > 0
          ? '<div class="pp-empty-box">All synced roadmap tasks are completed.</div>'
          : '<div class="pp-empty-box">No pending tasks yet.</div>';
    } else {
      outEl.innerHTML =
        '<ul class="list-group list-group-flush small">' +
        pending
          .slice(0, 8)
          .map(
            (t) => `
              <li class="list-group-item bg-transparent px-0 py-2 d-flex justify-content-between gap-2">
                <span>${escapeHtml(t.title)}</span>
                <span class="badge bg-secondary-subtle text-secondary-emphasis border flex-shrink-0">${escapeHtml(t.week)}</span>
              </li>
            `
          )
          .join("") +
        "</ul>";
    }
  }
}

function renderWeekly(weekly = {}) {
  setText(
    "ppWeeklyWindowLabel",
    weekly.start_date && weekly.end_date
      ? `${weekly.start_date} to ${weekly.end_date} (${weekly.timezone || "UTC"})`
      : "—"
  );
  setText("ppWeeklyTotal", String(weekly.total_activities ?? 0));

  const chg = formatDelta(weekly.change_percentage, "%");
  setText(
    "ppWeeklyDelta",
    chg !== null
      ? `${chg} vs prior 7d (${weekly.previous_week_total ?? 0})`
      : `Prior window: ${weekly.previous_week_total ?? 0}`
  );
  setText(
    "ppWeeklyConsistency",
    formatScore(weekly.consistency_percentage, "%")
  );
  setText(
    "ppWeeklyActiveDays",
    `${weekly.active_days_count ?? 0} of 7 days active`
  );
  if (weekly.most_active_day) {
    setText("ppWeeklyTopDay", weekly.most_active_day.label || weekly.most_active_day.date);
    setText(
      "ppWeeklyTopDaySub",
      `${weekly.most_active_day.count} recorded activities`
    );
  } else {
    setText("ppWeeklyTopDay", "—");
    setText("ppWeeklyTopDaySub", "No activity");
  }

  const mix = weekly.breakdown || {};
  setText(
    "ppWeeklyMix",
    `Resume ${mix.resume_analyses ?? 0} · Int ${mix.completed_interviews ?? 0} · Code ${mix.coding_submissions ?? 0} · Apt ${mix.aptitude_attempts ?? 0}`
  );

  document.querySelectorAll(".pp-week-btn").forEach((btn) => {
    const active = btn.getAttribute("data-week") === weekly.period;
    btn.classList.toggle("active", active);
    btn.classList.toggle("btn-primary", active);
    btn.classList.toggle("btn-outline-secondary", !active);
  });

  const days = Array.isArray(weekly.daily_breakdown)
    ? weekly.daily_breakdown
    : [];
  const hasAny = Number(weekly.total_activities || 0) > 0;
  toggleHidden("ppWeeklyChartWrap", !hasAny);
  toggleHidden("ppWeeklyEmpty", hasAny);

  if (hasAny) {
    const tokens = getThemeColors();
    renderChart("ppWeeklyChart", {
      type: "bar",
      data: {
        labels: days.map((d) => d.label || d.date),
        datasets: [
          {
            label: "Resume",
            data: days.map((d) => d.resume_analyses || 0),
            backgroundColor: OKABE_ITO.blue,
          },
          {
            label: "Interviews",
            data: days.map((d) => d.completed_interviews || 0),
            backgroundColor: OKABE_ITO.bluishGreen,
          },
          {
            label: "Coding",
            data: days.map((d) => d.coding_submissions || 0),
            backgroundColor: OKABE_ITO.orange,
          },
          {
            label: "Aptitude",
            data: days.map((d) => d.aptitude_attempts || 0),
            backgroundColor: OKABE_ITO.reddishPurple,
          },
        ],
      },
      options: {
        animation: isReducedMotion() ? false : undefined,
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: tokens.textColor } },
        },
        scales: {
          x: {
            stacked: true,
            ticks: { color: tokens.textColor },
            grid: { display: false },
          },
          y: {
            stacked: true,
            beginAtZero: true,
            ticks: { color: tokens.textColor, precision: 0 },
            grid: { color: tokens.gridColor },
          },
        },
      },
    });
  } else {
    destroyChart("ppWeeklyChart");
  }
}

function renderInsights(insights = []) {
  const el = document.getElementById("ppInsightsList");
  if (!el) return;
  const list = Array.isArray(insights) ? insights : [];
  if (list.length === 0) {
    el.innerHTML =
      '<div class="col-12"><div class="pp-empty-box">No insights available yet.</div></div>';
    return;
  }
  const severityClass = {
    positive: "pp-insight-positive",
    attention: "pp-insight-attention",
    warning: "pp-insight-warning",
    info: "pp-insight-info",
  };
  el.innerHTML = list
    .map((item) => {
      const cls = severityClass[item.severity] || "pp-insight-info";
      return `
        <div class="col-md-6">
          <article class="pp-insight-item ${cls} h-100">
            <div class="d-flex justify-content-between align-items-start gap-2 mb-1">
              <h3 class="h6 fw-bold mb-0">${escapeHtml(item.title || "Insight")}</h3>
              <span class="badge bg-light text-dark border flex-shrink-0">${escapeHtml(item.source || "records")}</span>
            </div>
            <p class="small mb-0">${escapeHtml(item.message || "")}</p>
          </article>
        </div>
      `;
    })
    .join("");
}

function renderTimeline(activities = [], categories = []) {
  const filtersEl = document.getElementById("ppTimelineFilters");
  if (filtersEl && Array.isArray(categories) && categories.length > 0) {
    filtersEl.innerHTML = categories
      .map((cat) => {
        const active = cat.key === currentState.category;
        const btnCls = active ? "btn-primary" : "btn-outline-secondary";
        return `<button type="button" class="btn btn-sm ${btnCls} pp-filter-pill pp-cat-btn" data-category="${escapeHtml(cat.key)}">${escapeHtml(cat.label)}</button>`;
      })
      .join("");
    filtersEl.querySelectorAll(".pp-cat-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        currentState.category = btn.getAttribute("data-category") || "all";
        loadOverview();
      });
    });
  }

  const listEl = document.getElementById("ppTimelineList");
  const rows = Array.isArray(activities) ? activities : [];
  toggleHidden("ppTimelineEmpty", rows.length > 0);
  if (listEl) {
    listEl.innerHTML = rows
      .map(
        (item) => `
          <div class="pp-timeline-row">
            <div class="d-flex flex-wrap justify-content-between align-items-start gap-2 mb-1">
              <div>
                <span class="badge bg-secondary-subtle text-secondary-emphasis border me-1">${escapeHtml(item.category_label || item.category || "Activity")}</span>
                <strong class="small">${escapeHtml(item.title || "Activity")}</strong>
              </div>
              <span class="pp-note pp-mono">${escapeHtml(item.display_date || item.event_date || "—")}</span>
            </div>
            ${item.description ? `<p class="pp-note mb-0">${escapeHtml(item.description)}</p>` : ""}
          </div>
        `
      )
      .join("");
  }
}

export function renderDashboard(data) {
  latestPayload = data;
  if (data.is_demo) {
    toggleHidden("ppDemoBanner", false);
    setText(
      "ppDemoBannerText",
      data.demo_notice ||
        "Demo mode displays synthetic sample data only. Real student records are isolated."
    );
  }
  renderOverview(data);
  renderWeekly(data.weekly || {});
  renderResume(data.resume || {});
  renderInterviews(data.interviews || {});
  renderCoding(data.coding || {});
  renderAptitude(data.aptitude || {});
  renderRoadmap(data.roadmap || {}, Boolean(data.is_demo));
  renderInsights(data.insights || []);
  renderTimeline(data.recent_activities || [], data.timeline_categories || []);
}

async function loadOverview() {
  const root = document.getElementById("placementProgressApp");
  if (!root) return;

  const endpoint =
    root.getAttribute("data-api-overview") ||
    "/api/v1/placement-progress/overview";
  const params = new URLSearchParams({
    range: currentState.dateRange,
    week: currentState.weekPeriod,
    category: currentState.category,
  });

  toggleHidden("ppErrorBanner", true);
  toggleHidden("ppLoadingState", false);
  toggleHidden("ppContent", true);

  try {
    const resp = await fetch(`${endpoint}?${params.toString()}`, {
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    });
    const body = await resp.json().catch(() => null);
    if (!resp.ok || !body || !body.success) {
      const msg =
        (body && body.error && body.error.message) ||
        (body && body.message) ||
        `Unable to load progress (HTTP ${resp.status}).`;
      throw new Error(msg);
    }
    toggleHidden("ppLoadingState", true);
    toggleHidden("ppContent", false);
    renderDashboard(body);
  } catch (err) {
    toggleHidden("ppLoadingState", true);
    toggleHidden("ppContent", true);
    toggleHidden("ppErrorBanner", false);
    setText(
      "ppErrorMessage",
      err && err.message
        ? err.message
        : "Could not load your placement progress right now."
    );
  }
}

async function syncBrowserRoadmap() {
  const root = document.getElementById("placementProgressApp");
  const btn = document.getElementById("ppSyncRoadmapBtn");
  const msgEl = document.getElementById("ppRoadmapSyncMsg");
  if (!root || !btn) return;

  const analysisId = btn.dataset.analysisId;
  if (!analysisId) return;

  const localIds = readLocalRoadmapTasks(analysisId);
  const syncUrl =
    root.getAttribute("data-api-roadmap-sync") ||
    "/api/v1/placement-progress/roadmap/sync";

  btn.disabled = true;
  if (msgEl) {
    msgEl.textContent = "Syncing browser roadmap checklist…";
    msgEl.classList.remove("d-none", "alert-danger", "alert-success");
    msgEl.classList.add("alert-info");
  }

  try {
    const resp = await apiFetch(syncUrl, {
      method: "POST",
      body: JSON.stringify({
        analysis_id: analysisId,
        completed_task_ids: localIds,
        replace: false,
      }),
    });
    const body = await resp.json().catch(() => null);
    if (!resp.ok || !body || !body.success) {
      const errMsg =
        (body && body.error && body.error.message) ||
        `Sync failed (HTTP ${resp.status}).`;
      throw new Error(errMsg);
    }
    if (msgEl) {
      msgEl.textContent = `Synced ${body.roadmap.completed_tasks}/${body.roadmap.total_tasks} tasks from your browser checklist.`;
      msgEl.classList.remove("alert-info", "alert-danger");
      msgEl.classList.add("alert-success");
    }
    await loadOverview();
  } catch (err) {
    if (msgEl) {
      msgEl.textContent =
        (err && err.message) || "Failed to sync browser checklist.";
      msgEl.classList.remove("alert-info", "alert-success");
      msgEl.classList.add("alert-danger");
    }
  } finally {
    btn.disabled = false;
  }
}

export function initPlacementProgress() {
  const root = document.getElementById("placementProgressApp");
  if (!root) return;

  currentState = {
    dateRange: root.getAttribute("data-initial-range") || "all",
    weekPeriod: root.getAttribute("data-initial-week") || "last_7_days",
    category: root.getAttribute("data-initial-category") || "all",
  };

  const rangeSelect = document.getElementById("ppDateRangeSelect");
  if (rangeSelect) {
    rangeSelect.addEventListener("change", () => {
      currentState.dateRange = rangeSelect.value || "all";
      loadOverview();
    });
  }

  document.querySelectorAll(".pp-week-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      currentState.weekPeriod =
        btn.getAttribute("data-week") || "last_7_days";
      loadOverview();
    });
  });

  const refreshBtn = document.getElementById("ppRefreshBtn");
  if (refreshBtn) refreshBtn.addEventListener("click", loadOverview);

  const retryBtn = document.getElementById("ppRetryBtn");
  if (retryBtn) retryBtn.addEventListener("click", loadOverview);

  const syncBtn = document.getElementById("ppSyncRoadmapBtn");
  if (syncBtn) syncBtn.addEventListener("click", syncBrowserRoadmap);

  window.addEventListener("themechange", () => {
    if (latestPayload) {
      renderDashboard(latestPayload);
    }
  });

  loadOverview();
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initPlacementProgress);
  } else {
    initPlacementProgress();
  }
}
