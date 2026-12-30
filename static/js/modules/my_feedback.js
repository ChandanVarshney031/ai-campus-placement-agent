/**
 * Student Feedback History & Management Module (static/js/modules/my_feedback.js)
 * ==============================================================================
 * Displays active feedback entries and confusing-recommendation report statuses
 * strictly for the signed-in student. Supports edit, rating flip, and delete
 * with server-side ownership enforcement and accessible loading/error states.
 */

import { getCsrfToken } from "./utils.js";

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
  const box = makeEl("div", "border rounded-3 p-3 text-center text-body-secondary", {
    role: "status",
    "data-svf-empty": "true",
  });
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

const FOLLOW_UP_LABELS = {
  up: {
    "": "None selected",
    clear_useful: "Clear and useful recommendations",
    personalized_guidance: "Personalized preparation guidance",
    skill_gap_clarity: "Better understanding of skill gaps",
    time_saving: "Time-saving suggestions",
    interview_prep: "Better interview preparation",
    other: "Other",
  },
  down: {
    "": "None selected",
    confusing: "Recommendation was confusing",
    inaccurate: "Recommendation was inaccurate",
    irrelevant: "Recommendation was irrelevant",
    too_difficult: "Too difficult to implement",
    missing_info: "Missing important information",
    technical_problem: "Technical problem",
    other: "Other",
  },
};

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

function formatDate(iso) {
  if (!iso) return "—";
  return String(iso).slice(0, 16).replace("T", " ");
}

function showBanner(elId, msg, isError = false) {
  const el = document.getElementById(elId);
  if (!el) return;
  el.textContent = msg;
  el.className = `alert py-2 px-3 small mb-3 ${isError ? "alert-danger" : "alert-success"}`;
  el.setAttribute("role", isError ? "alert" : "status");
  el.classList.toggle("d-none", !msg);
}

export function initMyFeedback() {
  const feedbackList = document.getElementById("svfMyFeedbackList");
  const reportsList = document.getElementById("svfMyReportsList");
  if (!feedbackList || !reportsList) return;

  const editModalEl = document.getElementById("svfEditModal");
  const editForm = document.getElementById("svfEditForm");
  const editIdInput = document.getElementById("svfEditId");
  const editUpBtn = document.getElementById("svfEditUpBtn");
  const editDownBtn = document.getElementById("svfEditDownBtn");
  const editCategory = document.getElementById("svfEditCategory");
  const editComment = document.getElementById("svfEditComment");
  const editStatus = document.getElementById("svfEditStatus");

  let editRating = "up";

  function populateEditCategories(rating, selected) {
    if (!editCategory) return;
    while (editCategory.firstChild) editCategory.removeChild(editCategory.firstChild);
    const map = FOLLOW_UP_LABELS[rating] || FOLLOW_UP_LABELS.up;
    Object.keys(map).forEach((key) => {
      const opt = makeEl("option", "", { value: key });
      opt.textContent = map[key];
      if ((selected || "") === key) opt.selected = true;
      editCategory.appendChild(opt);
    });
  }

  function setEditRating(rating, preserveCategory = null) {
    editRating = rating === "down" ? "down" : "up";
    if (editUpBtn) editUpBtn.setAttribute("aria-pressed", editRating === "up" ? "true" : "false");
    if (editDownBtn) editDownBtn.setAttribute("aria-pressed", editRating === "down" ? "true" : "false");
    populateEditCategories(editRating, preserveCategory);
  }

  function openEditModal(item) {
    if (!editModalEl) return;
    if (editIdInput) editIdInput.value = item.id;
    setEditRating(item.rating, item.follow_up_category || "");
    if (editComment) editComment.value = item.follow_up_text || "";
    if (editStatus) {
      editStatus.textContent = "";
      editStatus.classList.add("d-none");
    }
    if (window.bootstrap && window.bootstrap.Modal) {
      window.bootstrap.Modal.getOrCreateInstance(editModalEl).show();
    }
  }

  async function deleteFeedback(item) {
    if (!window.confirm("Delete this feedback entry? Deleted feedback is removed from analytics.")) {
      return;
    }
    try {
      const resp = await fetch(`/api/v1/feedback/${encodeURIComponent(item.id)}`, {
        method: "DELETE",
        credentials: "same-origin",
        headers: authHeaders(),
      });
      const data = await resp.json().catch(() => null);
      if (!resp.ok || !data || !data.ok) {
        showBanner("svfMyFeedbackAlert", (data && data.error && data.error.message) || "Failed to delete feedback.", true);
        return;
      }
      showBanner("svfMyFeedbackAlert", "Feedback deleted and excluded from analytics.");
      await loadFeedback();
    } catch {
      showBanner("svfMyFeedbackAlert", "Network error while deleting feedback.", true);
    }
  }

  async function deleteReport(item) {
    if (!window.confirm("Delete this recommendation report?")) {
      return;
    }
    try {
      const resp = await fetch(`/api/v1/feedback/reports/${encodeURIComponent(item.id)}`, {
        method: "DELETE",
        credentials: "same-origin",
        headers: authHeaders(),
      });
      const data = await resp.json().catch(() => null);
      if (!resp.ok || !data || !data.ok) {
        showBanner("svfMyReportsAlert", (data && data.error && data.error.message) || "Failed to delete report.", true);
        return;
      }
      showBanner("svfMyReportsAlert", "Recommendation report deleted.");
      await loadReports();
    } catch {
      showBanner("svfMyReportsAlert", "Network error while deleting report.", true);
    }
  }

  function renderFeedbackItems(items) {
    const countBadge = document.getElementById("svfMyFeedbackCount");
    if (countBadge) countBadge.textContent = String(items.length);

    if (items.length === 0) {
      showEmpty(feedbackList, "You have not submitted any activity feedback yet.", "No feedback yet");
      return;
    }

    const frag = document.createDocumentFragment();
    items.forEach((item) => {
      const row = makeEl("article", "border rounded-3 p-3 mb-2");
      const top = makeEl("div", "d-flex flex-wrap justify-content-between align-items-start gap-2 mb-2");
      const left = makeEl("div", "d-flex flex-wrap align-items-center gap-2");

      const badge = makeEl(
        "span",
        `badge rounded-pill ${item.rating === "up" ? "svf-badge-up" : "svf-badge-down"}`
      );
      badge.textContent = item.rating === "up" ? "Helpful (Yes)" : "Needs Work (No)";
      left.appendChild(badge);

      const title = makeEl("strong", "small");
      title.textContent = item.activity_label || item.activity_type;
      left.appendChild(title);

      top.appendChild(left);

      const actions = makeEl("div", "d-flex gap-2");
      const editBtn = makeEl("button", "btn btn-sm btn-outline-primary rounded-pill px-3", { type: "button" });
      editBtn.textContent = "Edit";
      editBtn.addEventListener("click", () => openEditModal(item));
      const delBtn = makeEl("button", "btn btn-sm btn-outline-danger rounded-pill px-3", { type: "button" });
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", () => deleteFeedback(item));
      actions.appendChild(editBtn);
      actions.appendChild(delBtn);
      top.appendChild(actions);
      row.appendChild(top);

      if (item.follow_up_category_label) {
        const cat = makeEl("div", "small text-body-secondary mb-1");
        cat.textContent = `Reason: ${item.follow_up_category_label}`;
        row.appendChild(cat);
      }
      if (item.follow_up_text) {
        const txt = makeEl("p", "small mb-2");
        txt.textContent = item.follow_up_text;
        row.appendChild(txt);
      }
      const meta = makeEl("div", "small text-body-secondary");
      meta.textContent = `Submitted: ${formatDate(item.created_at)} · Updated: ${formatDate(item.updated_at)}`;
      row.appendChild(meta);
      frag.appendChild(row);
    });
    replaceNode(feedbackList, frag);
  }

  function renderReportItems(items) {
    const countBadge = document.getElementById("svfMyReportsCount");
    if (countBadge) countBadge.textContent = String(items.length);

    if (items.length === 0) {
      showEmpty(reportsList, "You have not reported any confusing recommendations.", "No reports submitted");
      return;
    }

    const frag = document.createDocumentFragment();
    items.forEach((item) => {
      const row = makeEl("article", "border rounded-3 p-3 mb-2");
      const top = makeEl("div", "d-flex flex-wrap justify-content-between align-items-start gap-2 mb-2");
      const left = makeEl("div", "d-flex flex-wrap align-items-center gap-2");

      const statusBadge = makeEl("span", `badge rounded-pill svf-badge-${item.status}`);
      statusBadge.textContent = item.status_label || item.status;
      left.appendChild(statusBadge);

      const title = makeEl("strong", "small");
      title.textContent = `${item.activity_label || item.activity_type} · ${item.recommendation_reference}`;
      left.appendChild(title);
      top.appendChild(left);

      const delBtn = makeEl("button", "btn btn-sm btn-outline-danger rounded-pill px-3", { type: "button" });
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", () => deleteReport(item));
      top.appendChild(delBtn);
      row.appendChild(top);

      const cat = makeEl("div", "small text-body-secondary mb-1");
      cat.textContent = `Issue: ${item.issue_category_label || item.issue_category}`;
      row.appendChild(cat);

      if (item.explanation) {
        const exp = makeEl("p", "small mb-2");
        exp.textContent = item.explanation;
        row.appendChild(exp);
      }
      const meta = makeEl("div", "small text-body-secondary");
      meta.textContent = `Submitted: ${formatDate(item.created_at)} · Updated: ${formatDate(item.updated_at)}`;
      row.appendChild(meta);
      frag.appendChild(row);
    });
    replaceNode(reportsList, frag);
  }

  async function loadFeedback() {
    showLoading(feedbackList, "Loading your feedback...");
    try {
      const resp = await fetch("/api/v1/feedback/mine", { credentials: "same-origin" });
      const data = await resp.json().catch(() => null);
      if (!resp.ok || !data || !data.ok) {
        throw new Error((data && data.error && data.error.message) || "Unable to load feedback.");
      }
      renderFeedbackItems(data.items || []);
    } catch (err) {
      showError(feedbackList, err.message || "Unable to load feedback.", loadFeedback);
    }
  }

  async function loadReports() {
    showLoading(reportsList, "Loading your reports...");
    try {
      const resp = await fetch("/api/v1/feedback/reports/mine", { credentials: "same-origin" });
      const data = await resp.json().catch(() => null);
      if (!resp.ok || !data || !data.ok) {
        throw new Error((data && data.error && data.error.message) || "Unable to load reports.");
      }
      renderReportItems(data.items || []);
    } catch (err) {
      showError(reportsList, err.message || "Unable to load reports.", loadReports);
    }
  }

  if (editUpBtn) editUpBtn.addEventListener("click", () => setEditRating("up"));
  if (editDownBtn) editDownBtn.addEventListener("click", () => setEditRating("down"));

  if (editForm) {
    editForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const id = editIdInput ? editIdInput.value : "";
      if (!id) return;
      try {
        const resp = await fetch(`/api/v1/feedback/${encodeURIComponent(id)}`, {
          method: "PUT",
          credentials: "same-origin",
          headers: authHeaders(),
          body: JSON.stringify({
            rating: editRating,
            follow_up_category: editCategory ? editCategory.value || null : null,
            follow_up_text: editComment ? editComment.value.trim() : "",
          }),
        });
        const data = await resp.json().catch(() => null);
        if (!resp.ok || !data || !data.ok) {
          if (editStatus) {
            editStatus.textContent = (data && data.error && data.error.message) || "Could not update feedback.";
            editStatus.className = "small text-danger";
          }
          return;
        }
        if (editModalEl && window.bootstrap && window.bootstrap.Modal) {
          window.bootstrap.Modal.getOrCreateInstance(editModalEl).hide();
        }
        showBanner("svfMyFeedbackAlert", "Feedback updated.");
        await loadFeedback();
      } catch {
        if (editStatus) {
          editStatus.textContent = "Network error while saving changes.";
          editStatus.className = "small text-danger";
        }
      }
    });
  }

  loadFeedback();
  loadReports();
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initMyFeedback);
  } else {
    initMyFeedback();
  }
}
