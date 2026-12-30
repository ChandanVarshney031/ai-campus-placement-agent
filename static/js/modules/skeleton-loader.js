/**
 * Centralized Skeleton Loading System (static/js/modules/skeleton-loader.js)
 * =========================================================================
 * Reusable, accessible, theme-aware skeleton placeholders, error states with
 * retry controls, empty states, and AbortController-backed request guarding.
 *
 * Security: Uses safe DOM construction (document.createElement / textContent)
 * exclusively — never assigns raw or untrusted HTML via innerHTML.
 */

const DEFAULT_LABELS = {
  dashboard: "Loading dashboard...",
  "resume-analysis": "Loading resume analysis...",
  "job-listing": "Loading job recommendations...",
  "mock-interview": "Loading interview content...",
  "skill-gap": "Loading skill-gap analysis...",
  table: "Loading records...",
  card: "Loading content...",
  "stat-card": "Loading summary metrics...",
  list: "Loading list items...",
  profile: "Loading details...",
};

const TYPE_ALIASES = {
  dashboard: "dashboard",
  resume: "resume-analysis",
  "resume-analysis": "resume-analysis",
  resume_analysis: "resume-analysis",
  jobs: "job-listing",
  "job-listing": "job-listing",
  job_listing: "job-listing",
  interview: "mock-interview",
  "mock-interview": "mock-interview",
  mock_interview: "mock-interview",
  "skill-gap": "skill-gap",
  skill_gap: "skill-gap",
  table: "table",
  card: "card",
  stat: "stat-card",
  stats: "stat-card",
  "stat-card": "stat-card",
  stat_card: "stat-card",
  list: "list",
  profile: "profile",
  content: "profile",
};

const SKELETON_TYPES = Object.freeze([
  "dashboard",
  "resume-analysis",
  "job-listing",
  "mock-interview",
  "skill-gap",
  "table",
  "card",
  "stat-card",
  "list",
  "profile",
]);

function resolveContainer(target) {
  if (!target || typeof document === "undefined") return null;
  if (typeof target === "string") {
    return document.querySelector(target);
  }
  return target && target.nodeType === 1 ? target : null;
}

function normalizeType(type) {
  const key = String(type || "card").trim().toLowerCase();
  return TYPE_ALIASES[key] || "card";
}

function prefersReducedMotion() {
  if (typeof document !== "undefined") {
    const html = document.documentElement;
    if (
      html &&
      (html.classList.contains("reduced-motion") ||
        html.getAttribute("data-reduced-motion") === "true")
    ) {
      return true;
    }
  }
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }
  return false;
}

function clampInt(value, fallback, min, max) {
  const parsed = Number.parseInt(value, 10);
  if (!Number.isFinite(parsed)) return fallback;
  return Math.max(min, Math.min(max, parsed));
}

function el(tag, className, attrs) {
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

function shape(extraClasses, animated) {
  const animClass = animated ? "skeleton-shimmer" : "skeleton-static";
  return el("span", `${extraClasses} ${animClass}`.trim(), {
    "aria-hidden": "true",
  });
}

function makeSrStatus(label) {
  const node = el("span", "skeleton-sr-only", {
    role: "status",
    "aria-live": "polite",
  });
  node.textContent = label;
  return node;
}

function buildStatCardsGrid(count, animated) {
  const row = el("div", "row g-3", { "aria-hidden": "true" });
  const colClass =
    count >= 6
      ? "col-6 col-md-4 col-xl-2"
      : count === 4
        ? "col-6 col-lg-3"
        : count === 3
          ? "col-12 col-md-4"
          : "col-6 col-md-4";
  for (let i = 0; i < count; i += 1) {
    const col = el("div", colClass);
    const card = el("div", "skeleton-stat-card");
    card.appendChild(shape("skeleton-line skeleton-line-sm skeleton-w-50", animated));
    card.appendChild(shape("skeleton-block skeleton-stat-value", animated));
    card.appendChild(shape("skeleton-line skeleton-line-sm skeleton-w-70", animated));
    col.appendChild(card);
    row.appendChild(col);
  }
  return row;
}

function buildGenericCard(opts, animated) {
  const card = el("div", "skeleton-card", { "aria-hidden": "true" });
  if (opts.showHeader !== false) {
    const header = el("div", "skeleton-card-header");
    const left = el("div", "d-flex align-items-center gap-2 flex-grow-1");
    left.appendChild(shape("skeleton-circle skeleton-avatar-sm", animated));
    const titleWrap = el("div", "flex-grow-1");
    titleWrap.appendChild(shape("skeleton-line skeleton-line-lg skeleton-w-60", animated));
    titleWrap.appendChild(shape("skeleton-line skeleton-line-sm skeleton-w-40", animated));
    left.appendChild(titleWrap);
    header.appendChild(left);
    header.appendChild(shape("skeleton-badge", animated));
    card.appendChild(header);
  }
  card.appendChild(shape("skeleton-line skeleton-w-100", animated));
  card.appendChild(shape("skeleton-line skeleton-w-90", animated));
  card.appendChild(shape("skeleton-line skeleton-w-75", animated));
  if (opts.showFooter !== false) {
    const footer = el("div", "skeleton-card-footer");
    footer.appendChild(shape("skeleton-line skeleton-line-sm skeleton-w-35 mb-0", animated));
    footer.appendChild(shape("skeleton-button skeleton-button-sm", animated));
    card.appendChild(footer);
  }
  return card;
}

function buildDashboardSkeleton(opts, animated) {
  const wrap = el("div", "skeleton-dashboard", { "aria-hidden": "true" });

  // Heading & welcome summary
  const heading = el("div", "mb-4");
  heading.appendChild(shape("skeleton-title skeleton-w-40", animated));
  heading.appendChild(shape("skeleton-line skeleton-w-60", animated));
  wrap.appendChild(heading);

  // KPI cards
  const statsCount = clampInt(opts.count, 6, 1, 8);
  const statsWrap = el("div", "mb-4");
  statsWrap.appendChild(buildStatCardsGrid(statsCount, animated));
  wrap.appendChild(statsWrap);

  // Primary chart + summary row
  const chartsRow = el("div", "row g-3 mb-4");
  const mainCol = el("div", "col-12 col-lg-8");
  const mainCard = el("div", "skeleton-card");
  mainCard.appendChild(shape("skeleton-line skeleton-line-lg skeleton-w-40 mb-3", animated));
  mainCard.appendChild(shape("skeleton-chart", animated));
  mainCol.appendChild(mainCard);

  const sideCol = el("div", "col-12 col-lg-4");
  const sideCard = el("div", "skeleton-card");
  sideCard.appendChild(shape("skeleton-line skeleton-line-lg skeleton-w-50 mb-3", animated));
  for (let i = 0; i < 4; i += 1) {
    const barRow = el("div", "mb-3");
    barRow.appendChild(shape("skeleton-line skeleton-line-sm skeleton-w-70", animated));
    barRow.appendChild(shape("skeleton-progress", animated));
    sideCard.appendChild(barRow);
  }
  sideCol.appendChild(sideCard);

  chartsRow.appendChild(mainCol);
  chartsRow.appendChild(sideCol);
  wrap.appendChild(chartsRow);

  // Secondary activity / roadmap / jobs row
  const bottomRow = el("div", "row g-3");
  for (let i = 0; i < 2; i += 1) {
    const col = el("div", "col-12 col-lg-6");
    col.appendChild(buildGenericCard({ showHeader: true, showFooter: false }, animated));
    bottomRow.appendChild(col);
  }
  wrap.appendChild(bottomRow);
  return wrap;
}

function buildResumeAnalysisSkeleton(opts, animated) {
  const wrap = el("div", "skeleton-resume-analysis", { "aria-hidden": "true" });

  // Score overview card
  const scoreCard = el("div", "skeleton-card mb-3");
  const scoreRow = el("div", "d-flex flex-wrap align-items-center gap-3");
  scoreRow.appendChild(shape("skeleton-score-ring", animated));
  const scoreMeta = el("div", "flex-grow-1");
  scoreMeta.appendChild(shape("skeleton-title skeleton-w-50", animated));
  scoreMeta.appendChild(shape("skeleton-line skeleton-w-85", animated));
  scoreMeta.appendChild(shape("skeleton-progress skeleton-w-75", animated));
  scoreRow.appendChild(scoreMeta);
  scoreCard.appendChild(scoreRow);
  wrap.appendChild(scoreCard);

  // Matched keywords & missing skills columns
  const kwRow = el("div", "row g-3 mb-3");
  for (let i = 0; i < 2; i += 1) {
    const col = el("div", "col-12 col-md-6");
    const card = el("div", "skeleton-card");
    card.appendChild(shape("skeleton-line skeleton-line-lg skeleton-w-50 mb-3", animated));
    const chips = el("div", "d-flex flex-wrap gap-2");
    for (let j = 0; j < 5; j += 1) {
      chips.appendChild(shape("skeleton-badge", animated));
    }
    card.appendChild(chips);
    col.appendChild(card);
    kwRow.appendChild(col);
  }
  wrap.appendChild(kwRow);

  // Section breakdown & recommendations
  const secCount = clampInt(opts.rows, 2, 1, 6);
  for (let i = 0; i < secCount; i += 1) {
    const secCard = el("div", "skeleton-card mb-3");
    secCard.appendChild(shape("skeleton-line skeleton-line-lg skeleton-w-40 mb-2", animated));
    secCard.appendChild(shape("skeleton-line skeleton-w-100", animated));
    secCard.appendChild(shape("skeleton-line skeleton-w-85", animated));
    wrap.appendChild(secCard);
  }
  return wrap;
}

function buildJobListingSkeleton(opts, animated) {
  const count = clampInt(opts.count, 4, 1, 12);
  const isList = opts.layout === "list";
  const wrap = el("div", isList ? "skeleton-job-list" : "row g-3 skeleton-job-grid", {
    "aria-hidden": "true",
  });

  for (let i = 0; i < count; i += 1) {
    const card = el("div", "skeleton-card");
    const head = el("div", "skeleton-card-header");
    const identity = el("div", "d-flex align-items-center gap-2 flex-grow-1");
    identity.appendChild(shape("skeleton-block skeleton-avatar-md flex-shrink-0", animated));
    const titles = el("div", "flex-grow-1");
    titles.appendChild(shape("skeleton-line skeleton-line-lg skeleton-w-70", animated));
    titles.appendChild(shape("skeleton-line skeleton-line-sm skeleton-w-40 mb-0", animated));
    identity.appendChild(titles);
    head.appendChild(identity);
    head.appendChild(shape("skeleton-badge skeleton-badge-lg", animated));
    card.appendChild(head);

    const meta = el("div", "d-flex flex-wrap gap-2 mb-3");
    meta.appendChild(shape("skeleton-badge", animated));
    meta.appendChild(shape("skeleton-badge", animated));
    meta.appendChild(shape("skeleton-badge", animated));
    card.appendChild(meta);

    card.appendChild(shape("skeleton-line skeleton-w-100", animated));
    card.appendChild(shape("skeleton-line skeleton-w-85", animated));

    const footer = el("div", "skeleton-card-footer");
    footer.appendChild(shape("skeleton-line skeleton-line-sm skeleton-w-35 mb-0", animated));
    footer.appendChild(shape("skeleton-button skeleton-button-sm", animated));
    card.appendChild(footer);

    if (isList) {
      card.classList.add("mb-3");
      wrap.appendChild(card);
    } else {
      const col = el("div", "col-12 col-lg-6");
      col.appendChild(card);
      wrap.appendChild(col);
    }
  }
  return wrap;
}

function buildMockInterviewSkeleton(opts, animated) {
  const wrap = el("div", "skeleton-card skeleton-mock-interview", {
    "aria-hidden": "true",
  });
  const top = el("div", "d-flex flex-wrap justify-content-between align-items-center gap-2 mb-3");
  top.appendChild(shape("skeleton-title skeleton-w-40 mb-0", animated));
  top.appendChild(shape("skeleton-badge skeleton-badge-lg", animated));
  wrap.appendChild(top);

  wrap.appendChild(shape("skeleton-progress mb-3", animated));

  const qMeta = el("div", "d-flex flex-wrap gap-2 mb-2");
  qMeta.appendChild(shape("skeleton-badge", animated));
  qMeta.appendChild(shape("skeleton-badge", animated));
  wrap.appendChild(qMeta);

  wrap.appendChild(shape("skeleton-line skeleton-line-lg skeleton-w-90", animated));
  wrap.appendChild(shape("skeleton-line skeleton-w-75 mb-3", animated));
  if (opts.includeInput !== false) {
    wrap.appendChild(shape("skeleton-textarea mb-3", animated));
    const actions = el("div", "d-flex flex-wrap justify-content-between gap-2");
    actions.appendChild(shape("skeleton-button skeleton-button-sm", animated));
    actions.appendChild(shape("skeleton-button", animated));
    wrap.appendChild(actions);
  }
  return wrap;
}

function buildSkillGapSkeleton(opts, animated) {
  const wrap = el("div", "skeleton-skill-gap", { "aria-hidden": "true" });

  // Summary strip
  const summary = el("div", "skeleton-card mb-3");
  const sTop = el("div", "d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2");
  sTop.appendChild(shape("skeleton-title skeleton-w-40 mb-0", animated));
  sTop.appendChild(shape("skeleton-badge skeleton-badge-lg", animated));
  summary.appendChild(sTop);
  summary.appendChild(shape("skeleton-line skeleton-w-85 mb-2", animated));
  summary.appendChild(shape("skeleton-progress skeleton-w-100", animated));
  wrap.appendChild(summary);

  // Skill rows / roadmap items
  const rows = clampInt(opts.rows, 4, 1, 10);
  const widths = ["skeleton-w-85", "skeleton-w-70", "skeleton-w-90", "skeleton-w-60"];
  for (let i = 0; i < rows; i += 1) {
    const item = el("div", "skeleton-list-item");
    item.appendChild(shape("skeleton-badge", animated));
    const body = el("div", "flex-grow-1");
    body.appendChild(shape(`skeleton-line ${widths[i % widths.length]}`, animated));
    body.appendChild(shape("skeleton-progress skeleton-w-50", animated));
    item.appendChild(body);
    item.appendChild(shape("skeleton-badge", animated));
    wrap.appendChild(item);
  }
  return wrap;
}

function buildTableRowsFragment(rows, cols, animated, markRoot = false) {
  const frag = document.createDocumentFragment();
  const widths = ["skeleton-w-75", "skeleton-w-60", "skeleton-w-50", "skeleton-w-85", "skeleton-w-40"];
  for (let r = 0; r < rows; r += 1) {
    const attrs = { "aria-hidden": "true" };
    if (markRoot) {
      attrs["data-skeleton-root"] = "true";
    }
    const tr = el("tr", "skeleton-table-row", attrs);
    for (let c = 0; c < cols; c += 1) {
      const td = el("td", "skeleton-table-cell");
      const w = widths[(r + c) % widths.length];
      td.appendChild(shape(`skeleton-line mb-0 ${w}`, animated));
      tr.appendChild(td);
    }
    frag.appendChild(tr);
  }
  return frag;
}

function buildTableSkeleton(opts, animated) {
  const rows = clampInt(opts.rows, 5, 1, 20);
  const cols = clampInt(opts.cols, 6, 1, 12);
  const wrapper = el("div", "skeleton-table-wrapper", { "aria-hidden": "true" });
  const table = el("table", "skeleton-table");

  const thead = el("thead");
  const hRow = el("tr");
  for (let c = 0; c < cols; c += 1) {
    const th = el("th");
    th.appendChild(shape("skeleton-line skeleton-line-sm skeleton-w-70 mb-0", animated));
    hRow.appendChild(th);
  }
  thead.appendChild(hRow);
  table.appendChild(thead);

  const tbody = el("tbody");
  tbody.appendChild(buildTableRowsFragment(rows, cols, animated));
  table.appendChild(tbody);

  wrapper.appendChild(table);
  return wrapper;
}

function buildListSkeleton(opts, animated) {
  const rows = clampInt(opts.rows !== undefined ? opts.rows : opts.count, 4, 1, 15);
  const wrap = el("div", "skeleton-list", { "aria-hidden": "true" });
  for (let i = 0; i < rows; i += 1) {
    const item = el("div", "skeleton-list-item");
    item.appendChild(shape("skeleton-circle skeleton-avatar-sm", animated));
    const body = el("div", "flex-grow-1");
    body.appendChild(shape("skeleton-line skeleton-w-60", animated));
    body.appendChild(shape("skeleton-line skeleton-line-sm skeleton-w-90 mb-0", animated));
    item.appendChild(body);
    wrap.appendChild(item);
  }
  return wrap;
}

function buildProfileSkeleton(opts, animated) {
  const wrap = el("div", "skeleton-card skeleton-profile", { "aria-hidden": "true" });
  const head = el("div", "d-flex flex-wrap align-items-center gap-3 mb-4");
  head.appendChild(shape("skeleton-circle skeleton-avatar-lg", animated));
  const meta = el("div", "flex-grow-1");
  meta.appendChild(shape("skeleton-title skeleton-w-50", animated));
  meta.appendChild(shape("skeleton-line skeleton-w-75", animated));
  const badges = el("div", "d-flex flex-wrap gap-2");
  badges.appendChild(shape("skeleton-badge", animated));
  badges.appendChild(shape("skeleton-badge", animated));
  meta.appendChild(badges);
  head.appendChild(meta);
  wrap.appendChild(head);

  const sections = clampInt(opts.rows, 3, 1, 6);
  for (let i = 0; i < sections; i += 1) {
    const sec = el("div", "mb-3");
    sec.appendChild(shape("skeleton-line skeleton-line-sm skeleton-w-35", animated));
    sec.appendChild(shape("skeleton-line skeleton-w-100", animated));
    sec.appendChild(shape("skeleton-line skeleton-w-85 mb-0", animated));
    wrap.appendChild(sec);
  }
  return wrap;
}

function buildCardsGrid(opts, animated) {
  const count = clampInt(opts.count, 1, 1, 12);
  if (count === 1) {
    return buildGenericCard(opts, animated);
  }
  const row = el("div", "row g-3", { "aria-hidden": "true" });
  const colClass = count >= 3 ? "col-12 col-md-6 col-xl-4" : "col-12 col-md-6";
  for (let i = 0; i < count; i += 1) {
    const col = el("div", colClass);
    col.appendChild(buildGenericCard(opts, animated));
    row.appendChild(col);
  }
  return row;
}

function buildSkeletonNode(type, opts, animated) {
  switch (type) {
    case "dashboard":
      return buildDashboardSkeleton(opts, animated);
    case "resume-analysis":
      return buildResumeAnalysisSkeleton(opts, animated);
    case "job-listing":
      return buildJobListingSkeleton(opts, animated);
    case "mock-interview":
      return buildMockInterviewSkeleton(opts, animated);
    case "skill-gap":
      return buildSkillGapSkeleton(opts, animated);
    case "table":
      return buildTableSkeleton(opts, animated);
    case "stat-card":
      return buildStatCardsGrid(clampInt(opts.count, 4, 1, 8), animated);
    case "list":
      return buildListSkeleton(opts, animated);
    case "profile":
      return buildProfileSkeleton(opts, animated);
    case "card":
    default:
      return buildCardsGrid(opts, animated);
  }
}

function removeSkeletonNodes(container) {
  container
    .querySelectorAll("[data-skeleton-root], [data-skeleton-error], [data-skeleton-empty]")
    .forEach((node) => node.remove());
}

function restorePreservedChildren(container) {
  Array.from(container.children).forEach((child) => {
    if (child.getAttribute && child.getAttribute("data-skeleton-hidden") === "true") {
      child.removeAttribute("data-skeleton-hidden");
      child.classList.remove("d-none");
    }
  });
}

function hideExistingChildren(container) {
  Array.from(container.children).forEach((child) => {
    if (
      !child.hasAttribute("data-skeleton-root") &&
      !child.hasAttribute("data-skeleton-error") &&
      !child.hasAttribute("data-skeleton-empty") &&
      !child.classList.contains("d-none")
    ) {
      child.setAttribute("data-skeleton-hidden", "true");
      child.classList.add("d-none");
    }
  });
}

function clearAllChildren(container) {
  while (container.firstChild) {
    container.removeChild(container.firstChild);
  }
}

/**
 * Shows an accessible skeleton placeholder inside `container`.
 * Calling show() repeatedly replaces the active skeleton without duplicating DOM nodes.
 */
function show(target, type = "card", options = {}) {
  const container = resolveContainer(target);
  if (!container) return null;

  const opts = options || {};
  const normalizedType = normalizeType(type);
  const animated = opts.animated !== false && !prefersReducedMotion();
  const label = opts.label || DEFAULT_LABELS[normalizedType] || "Loading...";

  // Clear previous skeleton/error/empty nodes so repeated calls never duplicate.
  removeSkeletonNodes(container);

  const isTbody = container.tagName === "TBODY";
  if (isTbody || opts.tableBodyMode) {
    const rows = clampInt(opts.rows, 5, 1, 20);
    const cols = clampInt(opts.cols, 6, 1, 12);
    if (opts.preserveContent) {
      hideExistingChildren(container);
    } else {
      clearAllChildren(container);
    }
    const statusRow = el("tr", "skeleton-sr-only", {
      "data-skeleton-root": "true",
      role: "status",
      "aria-live": "polite",
    });
    const statusCell = el("td", "", { colspan: String(cols) });
    statusCell.textContent = label;
    statusRow.appendChild(statusCell);
    container.appendChild(statusRow);
    container.appendChild(buildTableRowsFragment(rows, cols, animated, true));
    container.setAttribute("aria-busy", "true");
    container.setAttribute("data-skeleton-active", "true");
    container.setAttribute("data-skeleton-type", "table");
    return statusRow;
  }

  if (opts.preserveContent) {
    hideExistingChildren(container);
  } else {
    clearAllChildren(container);
  }

  const root = el("div", `skeleton-root${animated ? "" : " skeleton-static"}`, {
    "data-skeleton-root": "true",
    "data-skeleton-type": normalizedType,
  });
  if (opts.width) {
    root.style.maxWidth = String(opts.width);
  }
  root.appendChild(makeSrStatus(label));
  root.appendChild(buildSkeletonNode(normalizedType, opts, animated));

  container.appendChild(root);
  container.setAttribute("aria-busy", "true");
  container.setAttribute("data-skeleton-active", "true");
  container.setAttribute("data-skeleton-type", normalizedType);
  return root;
}

/**
 * Hides any active skeleton, error, or empty overlay and restores preserved content.
 */
function hide(target) {
  const container = resolveContainer(target);
  if (!container) return;
  removeSkeletonNodes(container);
  restorePreservedChildren(container);
  container.removeAttribute("aria-busy");
  container.removeAttribute("data-skeleton-active");
  container.removeAttribute("data-skeleton-type");
}

/**
 * Safely clears loading state and replaces container contents with a DOM Node,
 * DocumentFragment, array of Nodes, or plain text string.
 */
function replace(target, content) {
  const container = resolveContainer(target);
  if (!container) return;
  removeSkeletonNodes(container);
  container.removeAttribute("aria-busy");
  container.removeAttribute("data-skeleton-active");
  container.removeAttribute("data-skeleton-type");

  clearAllChildren(container);
  if (content === null || content === undefined) return;
  if (Array.isArray(content)) {
    content.forEach((item) => {
      if (item && item.nodeType) {
        container.appendChild(item);
      } else if (item !== null && item !== undefined) {
        container.appendChild(document.createTextNode(String(item)));
      }
    });
    return;
  }
  if (content.nodeType) {
    container.appendChild(content);
    return;
  }
  container.appendChild(document.createTextNode(String(content)));
}

/**
 * Removes any active skeleton and renders an accessible error alert with optional retry.
 */
function showError(target, message, retryCallback, options = {}) {
  const container = resolveContainer(target);
  if (!container) return null;

  const opts = options || {};
  removeSkeletonNodes(container);
  container.removeAttribute("aria-busy");
  container.removeAttribute("data-skeleton-active");
  container.removeAttribute("data-skeleton-type");

  if (opts.preserveContent) {
    hideExistingChildren(container);
  } else {
    clearAllChildren(container);
  }

  const safeMsg =
    message && String(message).trim()
      ? String(message).trim()
      : "Unable to load content. Please try again.";

  const panel = el("div", "skeleton-error-state", {
    role: "alert",
    "aria-live": "assertive",
    "data-skeleton-error": "true",
  });

  const icon = el("i", "fa-solid fa-triangle-exclamation skeleton-state-icon", {
    "aria-hidden": "true",
  });
  panel.appendChild(icon);

  if (opts.title) {
    const title = el("div", "skeleton-state-title");
    title.textContent = String(opts.title);
    panel.appendChild(title);
  }

  const msgEl = el("p", "skeleton-state-message mb-3");
  msgEl.textContent = safeMsg;
  panel.appendChild(msgEl);

  const actions = el("div", "skeleton-state-actions");
  if (typeof retryCallback === "function") {
    const retryBtn = el("button", "btn btn-sm btn-outline-danger rounded-pill px-3", {
      type: "button",
      "data-skeleton-retry": "true",
    });
    retryBtn.textContent = opts.retryLabel || "Try again";
    retryBtn.addEventListener("click", () => {
      retryBtn.disabled = true;
      retryCallback();
    });
    actions.appendChild(retryBtn);
  }

  if (opts.backUrl) {
    const backLink = el("a", "btn btn-sm btn-outline-secondary rounded-pill px-3", {
      href: String(opts.backUrl),
    });
    backLink.textContent = opts.backLabel || "Go back";
    actions.appendChild(backLink);
  }

  if (actions.childNodes.length > 0) {
    panel.appendChild(actions);
  }

  if (container.tagName === "TBODY" || opts.tableBodyMode) {
    const cols = clampInt(opts.cols, 6, 1, 12);
    const tr = el("tr", "", { "data-skeleton-error": "true" });
    const td = el("td", "p-2 border-0", { colspan: String(cols) });
    td.appendChild(panel);
    tr.appendChild(td);
    container.appendChild(tr);
    return tr;
  }

  container.appendChild(panel);
  return panel;
}

/**
 * Removes any active skeleton and renders a calm empty state for zero-record results.
 */
function showEmpty(target, message, options = {}) {
  const container = resolveContainer(target);
  if (!container) return null;

  const opts = options || {};
  removeSkeletonNodes(container);
  container.removeAttribute("aria-busy");
  container.removeAttribute("data-skeleton-active");
  container.removeAttribute("data-skeleton-type");

  if (opts.preserveContent) {
    hideExistingChildren(container);
  } else {
    clearAllChildren(container);
  }

  const panel = el("div", "skeleton-empty-state", {
    role: "status",
    "aria-live": "polite",
    "data-skeleton-empty": "true",
  });

  const iconClass = opts.iconClass || "fa-regular fa-folder-open";
  panel.appendChild(
    el("i", `${iconClass} skeleton-state-icon`, { "aria-hidden": "true" })
  );

  if (opts.title) {
    const title = el("div", "skeleton-state-title");
    title.textContent = String(opts.title);
    panel.appendChild(title);
  }

  const msgEl = el("p", "skeleton-state-message mb-0");
  msgEl.textContent =
    message && String(message).trim()
      ? String(message).trim()
      : "No records found.";
  panel.appendChild(msgEl);

  if (opts.actionLabel && (typeof opts.actionCallback === "function" || opts.actionUrl)) {
    const actions = el("div", "skeleton-state-actions mt-3");
    if (typeof opts.actionCallback === "function") {
      const btn = el("button", "btn btn-sm btn-outline-primary rounded-pill px-3", {
        type: "button",
      });
      btn.textContent = String(opts.actionLabel);
      btn.addEventListener("click", opts.actionCallback);
      actions.appendChild(btn);
    } else {
      const link = el("a", "btn btn-sm btn-outline-primary rounded-pill px-3", {
        href: String(opts.actionUrl),
      });
      link.textContent = String(opts.actionLabel);
      actions.appendChild(link);
    }
    panel.appendChild(actions);
  }

  if (container.tagName === "TBODY" || opts.tableBodyMode) {
    const cols = clampInt(opts.cols, 6, 1, 12);
    const tr = el("tr", "", { "data-skeleton-empty": "true" });
    const td = el("td", "p-2 border-0", { colspan: String(cols) });
    td.appendChild(panel);
    tr.appendChild(td);
    container.appendChild(tr);
    return tr;
  }

  container.appendChild(panel);
  return panel;
}

/**
 * Checks whether a container is currently displaying an active skeleton.
 */
function isLoading(target) {
  const container = resolveContainer(target);
  if (!container) return false;
  return (
    container.getAttribute("aria-busy") === "true" &&
    container.getAttribute("data-skeleton-active") === "true"
  );
}

/**
 * Creates an AbortController-backed guard so rapid switches cancel stale requests
 * and never let outdated responses overwrite newer UI states.
 */
function createRequestGuard() {
  let controller = null;
  let seq = 0;

  return {
    next() {
      if (controller && typeof controller.abort === "function") {
        controller.abort();
      }
      seq += 1;
      const requestId = seq;
      controller =
        typeof AbortController !== "undefined" ? new AbortController() : null;
      return {
        id: requestId,
        signal: controller ? controller.signal : undefined,
        isCurrent() {
          return requestId === seq;
        },
      };
    },
    abort() {
      seq += 1;
      if (controller && typeof controller.abort === "function") {
        controller.abort();
      }
      controller = null;
    },
    isCurrent(requestId) {
      return requestId === seq;
    },
    get signal() {
      return controller ? controller.signal : undefined;
    },
  };
}

export const SkeletonLoader = Object.freeze({
  TYPES: SKELETON_TYPES,
  show,
  hide,
  replace,
  showError,
  showEmpty,
  isLoading,
  createRequestGuard,
});

if (typeof window !== "undefined") {
  window.SkeletonLoader = SkeletonLoader;
}

export default SkeletonLoader;
