/**
 * Admin Company Information Reports Review Module.
 *
 * Loads filtered reports, opens review detail modal, transitions report status,
 * and saves internal maintainer notes. Uses `createElement` + `textContent`
 * exclusively to prevent XSS from submitted explanations.
 */

const BASE_API = "/api/v1/admin/company-reports";

const STATUS_BADGE_CLASSES = {
  pending: "bg-warning-subtle text-warning-emphasis border border-warning-subtle",
  under_review: "bg-info-subtle text-info border border-info-subtle",
  resolved: "bg-success-subtle text-success border border-success-subtle",
  dismissed: "bg-secondary-subtle text-secondary border border-secondary-subtle",
};

const ALLOWED_TRANSITIONS = {
  pending: [
    ["under_review", "Mark Under Review", "btn-info"],
    ["resolved", "Mark Resolved", "btn-success"],
    ["dismissed", "Dismiss", "btn-outline-danger"],
  ],
  under_review: [
    ["resolved", "Mark Resolved", "btn-success"],
    ["dismissed", "Dismiss", "btn-outline-danger"],
    ["pending", "Return to Pending", "btn-outline-secondary"],
  ],
  resolved: [["under_review", "Reopen (Under Review)", "btn-outline-info"]],
  dismissed: [["under_review", "Reopen (Under Review)", "btn-outline-info"]],
};

function makeEl(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined && text !== null) el.textContent = String(text);
  return el;
}

function getCsrfToken() {
  return document.querySelector('meta[name="csrf-token"]')?.content || "";
}

function isSafeHttpUrl(raw) {
  if (!raw) return false;
  try {
    const parsed = new URL(raw);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

export function updateStatsCards(stats = {}) {
  const map = {
    "stat-total": stats.total ?? 0,
    "stat-pending": stats.pending ?? 0,
    "stat-under-review": stats.under_review ?? 0,
    "stat-resolved": stats.resolved ?? 0,
    "stat-dismissed": stats.dismissed ?? 0,
  };
  Object.entries(map).forEach(([id, val]) => {
    const el = document.getElementById(id);
    if (el) el.textContent = String(val);
  });
}

export function renderReportsTable(tbody, reports, onOpenDetail) {
  if (!tbody) return;
  if (!Array.isArray(reports) || reports.length === 0) {
    const tr = makeEl("tr");
    const td = makeEl("td", "text-center text-muted py-4", "No company reports match the current filters.");
    td.colSpan = 6;
    tr.appendChild(td);
    tbody.replaceChildren(tr);
    return;
  }

  const rows = reports.map((report) => {
    const tr = makeEl("tr");
    tr.dataset.reportId = report.id;

    const tdCompany = makeEl("td", "fw-semibold", report.company_name || report.company_id);
    const tdCategory = makeEl("td", "", report.issue_category_label || report.issue_category);
    const tdExplanation = makeEl(
      "td",
      "company-report-explanation-cell text-muted",
      report.explanation || "No additional explanation provided.",
    );
    const tdDate = makeEl("td", "text-nowrap", (report.created_at || "").slice(0, 10) || "—");

    const tdStatus = makeEl("td");
    const badge = makeEl(
      "span",
      `badge rounded-pill ${STATUS_BADGE_CLASSES[report.status] || "bg-secondary-subtle text-secondary"}`,
      report.status_label || report.status,
    );
    tdStatus.appendChild(badge);

    const tdAction = makeEl("td", "text-end");
    const btn = makeEl("button", "btn btn-sm btn-outline-primary rounded-pill px-3", "Review");
    btn.type = "button";
    btn.addEventListener("click", () => onOpenDetail(report.id));
    tdAction.appendChild(btn);

    tr.append(tdCompany, tdCategory, tdExplanation, tdDate, tdStatus, tdAction);
    return tr;
  });

  tbody.replaceChildren(...rows);
}

export function initAdminCompanyReports({ fetchImpl = (...args) => globalThis.fetch(...args) } = {}) {
  const tbody = document.getElementById("companyReportsTableBody");
  const filterForm = document.getElementById("companyReportsFilterForm");
  const statusFilter = document.getElementById("filterReportStatus");
  const categoryFilter = document.getElementById("filterReportCategory");
  const companyFilter = document.getElementById("filterReportCompany");
  const banner = document.getElementById("adminReportsAlert");
  const modalEl = document.getElementById("adminReportDetailModal");
  const notesInput = document.getElementById("adminReportNotesInput");
  const saveNotesBtn = document.getElementById("btnSaveReportNotes");
  const actionsWrap = document.getElementById("adminReportStatusActions");
  const historyList = document.getElementById("adminReportHistoryList");
  const detailErr = document.getElementById("adminReportDetailError");

  if (!tbody) return null;

  let activeReportId = null;
  const bsModal =
    modalEl && window.bootstrap?.Modal ? window.bootstrap.Modal.getOrCreateInstance(modalEl) : null;

  const setBanner = (msg, kind = "danger") => {
    if (!banner) return;
    if (!msg) {
      banner.classList.add("d-none");
      banner.textContent = "";
      return;
    }
    banner.className = `alert alert-${kind}`;
    banner.textContent = String(msg);
  };

  const setDetailError = (msg) => {
    if (!detailErr) return;
    if (!msg) {
      detailErr.classList.add("d-none");
      detailErr.textContent = "";
    } else {
      detailErr.classList.remove("d-none");
      detailErr.textContent = String(msg);
    }
  };

  const populateDetailModal = (report) => {
    activeReportId = report.id;
    const setText = (id, text) => {
      const el = document.getElementById(id);
      if (el) el.textContent = String(text ?? "—");
    };
    setText("detailCompanyName", report.company_name || report.company_id);
    setText("detailCategory", report.issue_category_label || report.issue_category);
    setText("detailSubmittedAt", (report.created_at || "").replace("T", " ").slice(0, 19) || "—");
    setText("detailStudentId", report.student_id || "—");
    setText("detailExplanation", report.explanation || "No additional explanation provided.");
    setText(
      "detailReviewedMeta",
      report.reviewed_by
        ? `${report.reviewed_by} (${(report.reviewed_at || "").replace("T", " ").slice(0, 19)})`
        : "Not reviewed yet",
    );

    const statusBadge = document.getElementById("detailStatusBadge");
    if (statusBadge) {
      statusBadge.textContent = report.status_label || report.status;
      statusBadge.className = `badge rounded-pill ${STATUS_BADGE_CLASSES[report.status] || "bg-secondary"}`;
    }

    const refWrap = document.getElementById("detailReferenceUrl");
    if (refWrap) {
      if (isSafeHttpUrl(report.reference_url)) {
        const link = makeEl("a", "text-break", report.reference_url);
        link.href = report.reference_url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        refWrap.replaceChildren(link);
      } else {
        refWrap.textContent = "None provided";
      }
    }

    if (notesInput) notesInput.value = report.maintainer_notes || "";

    if (actionsWrap) {
      const options = ALLOWED_TRANSITIONS[report.status] || [];
      actionsWrap.replaceChildren(
        ...options.map(([nextStatus, label, btnClass]) => {
          const btn = makeEl("button", `btn btn-sm ${btnClass} rounded-pill px-3`, label);
          btn.type = "button";
          btn.addEventListener("click", () => handleStatusChange(nextStatus));
          return btn;
        }),
      );
    }

    if (historyList) {
      const hist = Array.isArray(report.status_history) ? report.status_history : [];
      if (hist.length === 0) {
        historyList.replaceChildren(makeEl("li", "list-group-item small text-muted", "No transitions recorded."));
      } else {
        historyList.replaceChildren(
          ...hist.map((entry) => {
            const fromTxt = entry.previous_status_label ? `${entry.previous_status_label} → ` : "";
            return makeEl(
              "li",
              "list-group-item small px-0 py-1",
              `${fromTxt}${entry.new_status_label} by ${entry.changed_by} (${(entry.changed_at || "").slice(0, 19).replace("T", " ")})`,
            );
          }),
        );
      }
    }
  };

  const loadReports = async () => {
    setBanner("");
    const params = new URLSearchParams();
    if (statusFilter?.value && statusFilter.value !== "all") params.set("status", statusFilter.value);
    if (categoryFilter?.value && categoryFilter.value !== "all") params.set("category", categoryFilter.value);
    if (companyFilter?.value?.trim()) params.set("company", companyFilter.value.trim());

    try {
      const res = await fetchImpl(`${BASE_API}?${params.toString()}`);
      const data = await res.json();
      if (!res.ok || !data?.success) {
        setBanner(data?.error || "Unable to load company information reports.");
        return;
      }
      updateStatsCards(data.stats);
      renderReportsTable(tbody, data.reports, openDetail);
    } catch {
      setBanner("Network error while loading company reports.");
    }
  };

  const openDetail = async (reportId) => {
    setDetailError("");
    try {
      const res = await fetchImpl(`${BASE_API}/${encodeURIComponent(reportId)}`);
      const data = await res.json();
      if (!res.ok || !data?.success) {
        setBanner(data?.error || "Could not load report details.");
        return;
      }
      populateDetailModal(data.report);
      if (bsModal) bsModal.show();
      else if (modalEl) {
        modalEl.classList.add("show", "d-block");
        modalEl.setAttribute("aria-hidden", "false");
      }
    } catch {
      setBanner("Network error while loading report details.");
    }
  };

  const handleStatusChange = async (newStatus) => {
    if (!activeReportId) return;
    setDetailError("");
    try {
      const headers = { "Content-Type": "application/json" };
      const csrf = getCsrfToken();
      if (csrf) headers["X-CSRFToken"] = csrf;
      const res = await fetchImpl(`${BASE_API}/${encodeURIComponent(activeReportId)}/status`, {
        method: "PATCH",
        headers,
        body: JSON.stringify({
          status: newStatus,
          maintainer_notes: notesInput ? notesInput.value : undefined,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data?.success) {
        setDetailError(data?.error || "Could not update report status.");
        return;
      }
      populateDetailModal(data.report);
      if (data.stats) updateStatsCards(data.stats);
      await loadReports();
    } catch {
      setDetailError("Network error while updating report status.");
    }
  };

  const handleSaveNotes = async () => {
    if (!activeReportId || !notesInput) return;
    setDetailError("");
    if (saveNotesBtn) saveNotesBtn.disabled = true;
    try {
      const headers = { "Content-Type": "application/json" };
      const csrf = getCsrfToken();
      if (csrf) headers["X-CSRFToken"] = csrf;
      const res = await fetchImpl(`${BASE_API}/${encodeURIComponent(activeReportId)}/notes`, {
        method: "PATCH",
        headers,
        body: JSON.stringify({ maintainer_notes: notesInput.value }),
      });
      const data = await res.json();
      if (!res.ok || !data?.success) {
        setDetailError(data?.error || "Could not save maintainer notes.");
        return;
      }
      populateDetailModal(data.report);
      setBanner("Internal maintainer notes saved.", "success");
    } catch {
      setDetailError("Network error while saving notes.");
    } finally {
      if (saveNotesBtn) saveNotesBtn.disabled = false;
    }
  };

  if (filterForm) {
    filterForm.addEventListener("submit", (e) => {
      e.preventDefault();
      loadReports();
    });
  }
  statusFilter?.addEventListener("change", loadReports);
  categoryFilter?.addEventListener("change", loadReports);
  saveNotesBtn?.addEventListener("click", handleSaveNotes);

  // Wire initial server-rendered review buttons.
  tbody.querySelectorAll("[data-review-report-id]").forEach((btn) => {
    btn.addEventListener("click", () => openDetail(btn.getAttribute("data-review-report-id")));
  });

  return { loadReports, openDetail, handleStatusChange, handleSaveNotes };
}

if (typeof document !== "undefined") {
  initAdminCompanyReports();
}
