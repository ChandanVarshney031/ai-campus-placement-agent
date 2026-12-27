/**
 * Interview Confidence, Tone & Clarity Timeline Renderer (#2725)
 * ==============================================================
 * Renders an accessible inline SVG timeline of per-answer confidence, clarity,
 * and energy indicators across an interview session, complete with:
 * - Interactive tooltips (mouse hover, keyboard focus, click)
 * - Highlight callouts for strongest answer, weakest answer, and energy drops
 * - Explicit labels distinguishing deterministic signals vs AI-derived scores
 * - Narrative text alternative and toggleable accessible data table
 * - Minimum-answer threshold message when fewer than 3 answers exist
 */

import { escapeHtml } from "./utils.js";

export const MIN_TIMELINE_ANSWERS = 3;

const DEFAULT_WIDTH = 640;
const DEFAULT_HEIGHT = 230;
const DEFAULT_PADDING = { top: 24, right: 28, bottom: 38, left: 42 };

/**
 * Formats plain-text metadata for a single answer point tooltip and screen readers.
 * @param {Record<string, any>} point
 * @returns {string[]}
 */
export function buildTooltipLines(point) {
  if (!point || typeof point !== "object") {
    return [];
  }
  const lines = [
    `${point.label || "Q?"} (${point.question_type || "General"}) — Tone: ${point.tone_label || "Measured"}`,
    `Confidence: ${Number(point.confidence ?? 0)}% | Clarity: ${Number(point.clarity ?? 0)}% | Energy: ${Number(point.energy ?? 0)}%`,
    `Signals: ${point.signal_source_label || (point.ai_signals_used ? "Deterministic + AI-derived" : "Deterministic only")}`,
  ];
  const flags = [];
  if (point.is_strongest) flags.push("Strongest Answer");
  if (point.is_weakest) flags.push("Weakest Answer");
  if (point.is_energy_drop) {
    const delta = Number(point.energy_delta_from_prev);
    flags.push(
      Number.isFinite(delta) && delta < 0 ? `Energy Dropped (${delta} pts)` : "Energy Dropped"
    );
  }
  if (flags.length > 0) {
    lines.push(`Highlights: ${flags.join(", ")}`);
  }
  return lines;
}

function scoreToY(score, plotHeight, topPad) {
  const clamped = Math.max(0, Math.min(100, Number(score) || 0));
  return Math.round((topPad + plotHeight * (1 - clamped / 100)) * 10) / 10;
}

function buildPathD(coords) {
  if (!coords.length) return "";
  return coords
    .map((pt, idx) => `${idx === 0 ? "M" : "L"} ${pt.x},${pt.y}`)
    .join(" ");
}

/**
 * Computes pure chart geometry coordinates and polyline paths for each point.
 * @param {Array<Record<string, any>>} points
 * @param {number} [width]
 * @param {number} [height]
 * @param {{top: number, right: number, bottom: number, left: number}} [padding]
 */
export function buildTimelinePointsGeometry(
  points,
  width = DEFAULT_WIDTH,
  height = DEFAULT_HEIGHT,
  padding = DEFAULT_PADDING
) {
  const list = Array.isArray(points) ? points : [];
  const plotWidth = Math.max(100, width - padding.left - padding.right);
  const plotHeight = Math.max(80, height - padding.top - padding.bottom);
  const divisor = Math.max(1, list.length - 1);

  const mapped = list.map((point, index) => {
    const x =
      list.length === 1
        ? padding.left + plotWidth / 2
        : Math.round((padding.left + (plotWidth * index) / divisor) * 10) / 10;
    return {
      point,
      index,
      x,
      yConfidence: scoreToY(point.confidence, plotHeight, padding.top),
      yClarity: scoreToY(point.clarity, plotHeight, padding.top),
      yEnergy: scoreToY(point.energy, plotHeight, padding.top),
    };
  });

  return {
    width,
    height,
    padding,
    plotWidth,
    plotHeight,
    items: mapped,
    confidencePath: buildPathD(mapped.map((m) => ({ x: m.x, y: m.yConfidence }))),
    clarityPath: buildPathD(mapped.map((m) => ({ x: m.x, y: m.yClarity }))),
    energyPath: buildPathD(mapped.map((m) => ({ x: m.x, y: m.yEnergy }))),
  };
}

function buildTooltipHtml(point) {
  const provenanceBadge = point.ai_signals_used
    ? `<span class="badge bg-info-subtle text-info border border-info-subtle rounded-pill">Deterministic + AI-derived</span>`
    : `<span class="badge bg-secondary-subtle text-dark border border-secondary-subtle rounded-pill">Deterministic only</span>`;

  const highlightBadges = [];
  if (point.is_strongest) {
    highlightBadges.push(`<span class="badge bg-success rounded-pill">Strongest</span>`);
  }
  if (point.is_weakest) {
    highlightBadges.push(`<span class="badge bg-danger rounded-pill">Weakest</span>`);
  }
  if (point.is_energy_drop) {
    const delta = Number(point.energy_delta_from_prev);
    const label = Number.isFinite(delta) && delta < 0 ? `Energy Drop (${delta})` : "Energy Drop";
    highlightBadges.push(`<span class="badge bg-warning text-dark rounded-pill">${escapeHtml(label)}</span>`);
  }

  return `
    <div class="d-flex justify-content-between align-items-center gap-2 mb-1">
      <strong class="small">${escapeHtml(point.label || "")} &bull; ${escapeHtml(point.question_type || "General")}</strong>
      <span class="badge bg-light text-dark border rounded-pill">${escapeHtml(point.tone_label || "Measured")}</span>
    </div>
    ${point.question_preview ? `<div class="text-muted small mb-2">${escapeHtml(point.question_preview)}</div>` : ""}
    <div class="d-flex flex-wrap gap-2 small mb-2">
      <span><strong class="text-primary">Confidence:</strong> ${Number(point.confidence ?? 0)}%</span>
      <span><strong class="text-success">Clarity:</strong> ${Number(point.clarity ?? 0)}%</span>
      <span><strong class="text-warning-emphasis">Energy:</strong> ${Number(point.energy ?? 0)}%</span>
    </div>
    <div class="d-flex flex-wrap align-items-center gap-1 small">
      ${provenanceBadge}
      ${highlightBadges.join(" ")}
    </div>
  `;
}

function buildHighlightSummaryCards(timeline) {
  const strongest = timeline.strongest_answer;
  const weakest = timeline.weakest_answer;
  const drop = timeline.primary_energy_drop;

  const strongHtml = strongest
    ? `<div class="col-md-4"><div class="p-2 rounded-3 bg-success-subtle border border-success-subtle small h-100" id="timelineHighlightStrongest">
        <div class="fw-bold text-success"><i class="fa-solid fa-trophy me-1"></i>Strongest Answer</div>
        <div class="text-dark fw-semibold mt-1">${escapeHtml(strongest.label)} (${escapeHtml(strongest.question_type)})</div>
        <div class="text-secondary">Confidence ${strongest.confidence}% &bull; Clarity ${strongest.clarity}% &bull; ${escapeHtml(strongest.tone_label)}</div>
      </div></div>`
    : "";

  const weakHtml = weakest
    ? `<div class="col-md-4"><div class="p-2 rounded-3 bg-danger-subtle border border-danger-subtle small h-100" id="timelineHighlightWeakest">
        <div class="fw-bold text-danger"><i class="fa-solid fa-triangle-exclamation me-1"></i>Weakest Answer</div>
        <div class="text-dark fw-semibold mt-1">${escapeHtml(weakest.label)} (${escapeHtml(weakest.question_type)})</div>
        <div class="text-secondary">Confidence ${weakest.confidence}% &bull; Clarity ${weakest.clarity}% &bull; ${escapeHtml(weakest.tone_label)}</div>
      </div></div>`
    : "";

  const dropHtml = drop
    ? `<div class="col-md-4"><div class="p-2 rounded-3 bg-warning-subtle border border-warning-subtle small h-100" id="timelineHighlightEnergyDrop">
        <div class="fw-bold text-warning-emphasis"><i class="fa-solid fa-bolt me-1"></i>Energy Dropped</div>
        <div class="text-dark fw-semibold mt-1">At ${escapeHtml(drop.label)} (-${drop.drop_amount} pts from ${escapeHtml(drop.from_label)})</div>
        <div class="text-secondary">${escapeHtml(drop.reason || "")}</div>
      </div></div>`
    : `<div class="col-md-4"><div class="p-2 rounded-3 bg-light border small h-100" id="timelineHighlightEnergyDrop">
        <div class="fw-bold text-dark"><i class="fa-solid fa-battery-three-quarters text-success me-1"></i>Energy Stability</div>
        <div class="text-dark fw-semibold mt-1">No sharp energy drop detected</div>
        <div class="text-secondary">Delivery energy held steady across the session.</div>
      </div></div>`;

  return `<div class="row g-2 mb-3">${strongHtml}${weakHtml}${dropHtml}</div>`;
}

function buildAccessibleDataTableHtml(timeline) {
  const rows = (timeline.text_alternative && timeline.text_alternative.rows) || [];
  const bodyRows = rows
    .map(
      (row) => `
      <tr>
        <th scope="row" class="fw-semibold">${escapeHtml(row.label)}</th>
        <td>${escapeHtml(row.question_type)}</td>
        <td>${Number(row.confidence)}%</td>
        <td>${Number(row.clarity)}%</td>
        <td>${Number(row.energy)}%</td>
        <td><span class="badge bg-light text-dark border">${escapeHtml(row.tone_label)}</span></td>
        <td><span class="badge ${row.signal_source_label && row.signal_source_label.includes("AI") ? "bg-info-subtle text-info border border-info-subtle" : "bg-secondary-subtle text-dark border"}">${escapeHtml(row.signal_source_label || "Deterministic")}</span></td>
        <td>${escapeHtml(row.highlight || "Steady")}</td>
      </tr>`
    )
    .join("");

  return `
    <div id="confidenceTimelineTableWrapper" class="d-none mt-3" role="region" aria-label="Confidence and clarity timeline accessible data table">
      <div class="table-responsive">
        <table class="table table-sm table-striped align-middle mb-0" id="confidenceTimelineTextTable">
          <caption class="small text-muted">Per-answer confidence, clarity, delivery energy, tone, and signal provenance across the interview session.</caption>
          <thead class="table-light">
            <tr>
              <th scope="col">Answer</th>
              <th scope="col">Round</th>
              <th scope="col">Confidence</th>
              <th scope="col">Clarity</th>
              <th scope="col">Energy</th>
              <th scope="col">Tone</th>
              <th scope="col">Signals</th>
              <th scope="col">Highlight</th>
            </tr>
          </thead>
          <tbody>${bodyRows}</tbody>
        </table>
      </div>
    </div>
  `;
}

/**
 * Renders the Confidence, Tone & Clarity Timeline inside `containerEl`.
 * @param {HTMLElement | null} containerEl
 * @param {Record<string, any> | null} timelineData
 */
export function renderConfidenceTimeline(containerEl, timelineData) {
  if (!containerEl) return;

  const data = timelineData || {
    has_sufficient_data: false,
    min_answers_required: MIN_TIMELINE_ANSWERS,
    total_answers: 0,
    insufficient_data_message:
      "Answer at least 3 questions in this session to view your Confidence & Clarity Timeline (0 of 3 answered).",
    points: [],
  };

  const points = Array.isArray(data.points) ? data.points : [];
  if (!data.has_sufficient_data || points.length < MIN_TIMELINE_ANSWERS) {
    const emptyMsg =
      data.insufficient_data_message ||
      `Answer at least ${MIN_TIMELINE_ANSWERS} questions in this session to view your Confidence & Clarity Timeline (${points.length} of ${MIN_TIMELINE_ANSWERS} answered).`;
    containerEl.innerHTML = `
      <div id="confidenceTimelineEmptyState" class="alert alert-light border rounded-3 mb-0 d-flex align-items-center gap-3 py-3" role="status">
        <i class="fa-solid fa-chart-line text-primary fs-4 flex-shrink-0" aria-hidden="true"></i>
        <div class="small text-secondary mb-0">
          <strong class="text-dark d-block mb-1">Timeline unlocks after 3 answers</strong>
          <span>${escapeHtml(emptyMsg)}</span>
        </div>
      </div>
    `;
    return;
  }

  const geom = buildTimelinePointsGeometry(points);
  const gridLevels = [0, 25, 50, 75, 100];
  const gridLinesSvg = gridLevels
    .map((lvl) => {
      const y = scoreToY(lvl, geom.plotHeight, geom.padding.top);
      return `
        <line x1="${geom.padding.left}" y1="${y}" x2="${geom.width - geom.padding.right}" y2="${y}" stroke="#e2e8f0" stroke-dasharray="3 3" stroke-width="1" />
        <text x="${geom.padding.left - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="#64748b">${lvl}</text>
      `;
    })
    .join("");

  const pointsSvg = geom.items
    .map((item) => {
      const pt = item.point;
      const ariaDesc = buildTooltipLines(pt).join(". ");
      const ringSvg = pt.is_strongest
        ? `<circle cx="${item.x}" cy="${item.yConfidence}" r="9" fill="none" stroke="#16a34a" stroke-width="2" />`
        : pt.is_weakest
          ? `<circle cx="${item.x}" cy="${item.yConfidence}" r="9" fill="none" stroke="#dc2626" stroke-width="2" />`
          : pt.is_energy_drop
            ? `<circle cx="${item.x}" cy="${item.yEnergy}" r="8" fill="none" stroke="#d97706" stroke-width="2" stroke-dasharray="2 2" />`
            : "";

      return `
        <g class="confidence-timeline-point" role="button" tabindex="0" data-point-index="${item.index}" aria-label="${escapeHtml(ariaDesc)}">
          <title>${escapeHtml(ariaDesc)}</title>
          ${ringSvg}
          <circle cx="${item.x}" cy="${item.yClarity}" r="4.5" fill="#0d9488" stroke="#ffffff" stroke-width="1.5" />
          <circle cx="${item.x}" cy="${item.yEnergy}" r="4" fill="#d97706" stroke="#ffffff" stroke-width="1.5" />
          <circle cx="${item.x}" cy="${item.yConfidence}" r="5.5" fill="#2563eb" stroke="#ffffff" stroke-width="1.8" />
          <circle cx="${item.x}" cy="${item.yConfidence}" r="14" fill="transparent" />
          <text x="${item.x}" y="${geom.height - 12}" text-anchor="middle" font-size="11" font-weight="600" fill="#334155">${escapeHtml(pt.label || `Q${item.index + 1}`)}</text>
        </g>
      `;
    })
    .join("");

  const aiBadgeHtml = data.any_ai_signals
    ? `<span class="badge bg-info-subtle text-info border border-info-subtle rounded-pill px-2 py-1 small" title="Confidence and verbal clarity incorporate AI evaluation scores when present">
         <i class="fa-solid fa-wand-magic-sparkles me-1"></i>AI-derived: eval confidence &amp; clarity
       </span>`
    : "";

  const summaryText =
    (data.text_alternative && data.text_alternative.summary) ||
    `Confidence & Clarity Timeline across ${points.length} answers.`;

  containerEl.innerHTML = `
    <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-3">
      <div class="d-flex flex-wrap align-items-center gap-2 small">
        <span class="badge bg-primary-subtle text-primary border border-primary-subtle rounded-pill px-2 py-1">Confidence</span>
        <span class="badge bg-success-subtle text-success border border-success-subtle rounded-pill px-2 py-1">Clarity</span>
        <span class="badge bg-warning-subtle text-dark border border-warning-subtle rounded-pill px-2 py-1">Energy (Deterministic)</span>
        <span class="badge bg-secondary-subtle text-dark border rounded-pill px-2 py-1">Deterministic: tone, fillers, energy &amp; drops</span>
        ${aiBadgeHtml}
      </div>
      <button type="button" id="btnToggleTimelineTable" class="btn btn-sm btn-outline-secondary rounded-pill px-3" aria-expanded="false" aria-controls="confidenceTimelineTableWrapper">
        <i class="fa-solid fa-table me-1"></i> Show Text Table
      </button>
    </div>

    ${buildHighlightSummaryCards(data)}

    <div class="confidence-timeline-chart-wrap position-relative border rounded-3 bg-white p-2 mb-3">
      <svg id="confidenceTimelineSvg" class="w-100 d-block" viewBox="0 0 ${geom.width} ${geom.height}" role="img" aria-label="Interview confidence, clarity, and delivery energy timeline chart" aria-describedby="confidenceTimelineSummary">
        <title>Confidence, Clarity &amp; Delivery Energy Timeline</title>
        <desc>${escapeHtml(summaryText)}</desc>
        ${gridLinesSvg}
        <path d="${geom.energyPath}" fill="none" stroke="#d97706" stroke-width="2" stroke-dasharray="5 4" />
        <path d="${geom.clarityPath}" fill="none" stroke="#0d9488" stroke-width="2.4" />
        <path d="${geom.confidencePath}" fill="none" stroke="#2563eb" stroke-width="2.8" />
        ${pointsSvg}
      </svg>
      <div id="confidenceTimelineTooltip" class="confidence-timeline-tooltip shadow-sm rounded-3 border bg-white p-2 d-none" role="tooltip" aria-live="polite"></div>
    </div>

    <div id="confidenceTimelineSummary" class="p-3 bg-light rounded-3 border small text-secondary mb-0">
      <strong class="text-dark"><i class="fa-solid fa-file-lines text-primary me-1"></i> Chart Text Alternative:</strong>
      ${escapeHtml(summaryText)}
    </div>

    ${buildAccessibleDataTableHtml(data)}
  `;

  const tooltipEl = containerEl.querySelector("#confidenceTimelineTooltip");
  const svgEl = containerEl.querySelector("#confidenceTimelineSvg");
  const pointNodes = containerEl.querySelectorAll(".confidence-timeline-point");

  const showPointTooltip = (pointNode) => {
    const idx = Number(pointNode.getAttribute("data-point-index"));
    const pt = points[idx];
    if (!pt || !tooltipEl || !svgEl) return;

    tooltipEl.innerHTML = buildTooltipHtml(pt);
    tooltipEl.classList.remove("d-none");

    const geomItem = geom.items[idx];
    if (geomItem) {
      const pctX = Math.max(8, Math.min(68, (geomItem.x / geom.width) * 100));
      const pctY = Math.max(6, Math.min(58, (geomItem.yConfidence / geom.height) * 100));
      tooltipEl.style.left = `${pctX}%`;
      tooltipEl.style.top = `${pctY}%`;
    }
  };

  const hidePointTooltip = () => {
    if (tooltipEl) {
      tooltipEl.classList.add("d-none");
    }
  };

  pointNodes.forEach((node) => {
    node.addEventListener("mouseenter", () => showPointTooltip(node));
    node.addEventListener("focus", () => showPointTooltip(node));
    node.addEventListener("click", () => showPointTooltip(node));
    node.addEventListener("mouseleave", hidePointTooltip);
    node.addEventListener("blur", hidePointTooltip);
    node.addEventListener("keydown", (evt) => {
      if (evt.key === "Escape") {
        hidePointTooltip();
      } else if (evt.key === "Enter" || evt.key === " ") {
        evt.preventDefault();
        showPointTooltip(node);
      }
    });
  });

  const toggleBtn = containerEl.querySelector("#btnToggleTimelineTable");
  const tableWrap = containerEl.querySelector("#confidenceTimelineTableWrapper");
  if (toggleBtn && tableWrap) {
    toggleBtn.addEventListener("click", () => {
      const isHidden = tableWrap.classList.contains("d-none");
      tableWrap.classList.toggle("d-none", !isHidden);
      toggleBtn.setAttribute("aria-expanded", isHidden ? "true" : "false");
      toggleBtn.innerHTML = isHidden
        ? '<i class="fa-solid fa-eye-slash me-1"></i> Hide Text Table'
        : '<i class="fa-solid fa-table me-1"></i> Show Text Table';
    });
  }
}

/**
 * Bootstraps the timeline from server-rendered JSON on page load.
 */
export function initConfidenceTimelineFromDom() {
  if (typeof document === "undefined") return;
  const containerEl = document.getElementById("confidenceTimelineContainer");
  if (!containerEl) return;

  const dataScript = document.getElementById("confidenceTimelineData");
  let parsed = null;
  if (dataScript && dataScript.textContent) {
    try {
      parsed = JSON.parse(dataScript.textContent);
    } catch {
      parsed = null;
    }
  }
  renderConfidenceTimeline(containerEl, parsed);
}
