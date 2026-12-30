/**
 * Student Value Feedback Widget & Recommendation Reporting Module
 * ===============================================================
 * Powers compact thumbs-up / thumbs-down feedback widgets at meaningful
 * completion points and the shared "Report this recommendation" modal.
 *
 * Privacy & security:
 * - Never reads or attaches resume text, files, or AI prompts.
 * - Uses safe DOM builders (createElement / textContent) exclusively.
 * - Sends CSRF token on all state-changing requests.
 */

import { getCsrfToken } from "./utils.js";

const FOLLOW_UP_OPTIONS = {
  up: [
    ["clear_useful", "Clear and useful recommendations"],
    ["personalized_guidance", "Personalized preparation guidance"],
    ["skill_gap_clarity", "Better understanding of skill gaps"],
    ["time_saving", "Time-saving suggestions"],
    ["interview_prep", "Better interview preparation"],
    ["other", "Other"],
  ],
  down: [
    ["confusing", "Recommendation was confusing"],
    ["inaccurate", "Recommendation was inaccurate"],
    ["irrelevant", "Recommendation was irrelevant"],
    ["too_difficult", "Too difficult to implement"],
    ["missing_info", "Missing important information"],
    ["technical_problem", "Technical problem"],
    ["other", "Other"],
  ],
};

const DISMISS_STORAGE_PREFIX = "svf_dismissed_";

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

function getDismissKey(activityType, activityId) {
  return `${DISMISS_STORAGE_PREFIX}${activityType}_${activityId}`;
}

function isDismissed(activityType, activityId) {
  try {
    return typeof sessionStorage !== "undefined" &&
      sessionStorage.getItem(getDismissKey(activityType, activityId)) === "1";
  } catch {
    return false;
  }
}

function setDismissed(activityType, activityId, value) {
  try {
    if (typeof sessionStorage === "undefined") return;
    const key = getDismissKey(activityType, activityId);
    if (value) sessionStorage.setItem(key, "1");
    else sessionStorage.removeItem(key);
  } catch {
    // Ignore storage unavailability
  }
}

function authJsonHeaders() {
  const csrf = typeof getCsrfToken === "function" ? getCsrfToken() : "";
  const headers = {
    "Content-Type": "application/json",
    Accept: "application/json",
  };
  if (csrf) headers["X-CSRFToken"] = csrf;
  return headers;
}

/**
 * Mounts and manages an accessible feedback widget inside `root`.
 */
export function initFeedbackWidget(root) {
  if (!root || root.getAttribute("data-svf-initialized") === "true") return;
  root.setAttribute("data-svf-initialized", "true");

  const activityType = root.getAttribute("data-activity-type") || "";
  const activityId = root.getAttribute("data-activity-id") || "";
  const headingText = root.getAttribute("data-heading") || "Was this helpful?";
  const endpoint = root.getAttribute("data-endpoint") || "/api/v1/feedback";
  if (!activityType || !activityId) return;

  let selectedRating = null;
  let selectedCategory = null;
  let submittedId = null;
  let isSubmitting = false;

  const upBtn = root.querySelector('[data-rating="up"]');
  const downBtn = root.querySelector('[data-rating="down"]');
  const followupEl = root.querySelector("[data-svf-followup]");
  const promptEl = root.querySelector("[data-svf-followup-prompt]");
  const optionsWrap = root.querySelector("[data-svf-options]");
  const textInput = root.querySelector("[data-svf-comment]");
  const submitBtn = root.querySelector("[data-svf-submit]");
  const skipBtn = root.querySelector("[data-svf-skip]");
  const dismissBtn = root.querySelector("[data-svf-dismiss]");
  const statusEl = root.querySelector("[data-svf-status]");
  const reopenBtn = root.querySelector("[data-svf-reopen]");
  const bodyEl = root.querySelector("[data-svf-body]");
  const titleEl = root.querySelector("[data-svf-title]");

  if (titleEl && !titleEl.textContent.trim()) {
    titleEl.textContent = headingText;
  }

  function setStatus(msg, variant = "muted") {
    if (!statusEl) return;
    statusEl.textContent = msg;
    statusEl.className = `small mt-2 mb-0 ${
      variant === "error"
        ? "text-danger"
        : variant === "success"
          ? "text-success"
          : "text-body-secondary"
    }`;
    statusEl.setAttribute("role", variant === "error" ? "alert" : "status");
  }

  function renderCollapsed(label) {
    if (bodyEl) bodyEl.classList.add("d-none");
    if (reopenBtn) {
      reopenBtn.classList.remove("d-none");
      if (label) reopenBtn.textContent = label;
    }
  }

  function renderExpanded() {
    if (bodyEl) bodyEl.classList.remove("d-none");
    if (reopenBtn) reopenBtn.classList.add("d-none");
    setDismissed(activityType, activityId, false);
  }

  function renderFollowUpOptions(rating) {
    if (!optionsWrap || !promptEl || !followupEl) return;
    promptEl.textContent =
      rating === "up" ? "What helped you the most? (Optional)" : "What could we improve? (Optional)";
    while (optionsWrap.firstChild) optionsWrap.removeChild(optionsWrap.firstChild);
    const list = FOLLOW_UP_OPTIONS[rating] || [];
    list.forEach(([key, label]) => {
      const btn = makeEl("button", "svf-option-btn", {
        type: "button",
        "data-category": key,
        "aria-pressed": selectedCategory === key ? "true" : "false",
      });
      btn.textContent = label;
      btn.addEventListener("click", () => {
        selectedCategory = selectedCategory === key ? null : key;
        optionsWrap.querySelectorAll(".svf-option-btn").forEach((b) => {
          b.setAttribute(
            "aria-pressed",
            b.getAttribute("data-category") === selectedCategory ? "true" : "false"
          );
        });
      });
      optionsWrap.appendChild(btn);
    });
    followupEl.classList.remove("d-none");
  }

  function selectRating(rating) {
    if (selectedRating !== rating) {
      selectedCategory = null;
    }
    selectedRating = rating;
    if (upBtn) upBtn.setAttribute("aria-pressed", rating === "up" ? "true" : "false");
    if (downBtn) downBtn.setAttribute("aria-pressed", rating === "down" ? "true" : "false");
    renderFollowUpOptions(rating);
    if (submitBtn) submitBtn.disabled = false;
    setStatus("");
  }

  async function submitFeedback() {
    if (isSubmitting) return;
    if (!selectedRating) {
      setStatus("Please choose Yes or No before submitting.", "error");
      return;
    }
    isSubmitting = true;
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = "Saving...";
    }

    const payload = {
      activity_type: activityType,
      activity_id: activityId,
      rating: selectedRating,
      follow_up_category: selectedCategory,
      follow_up_text: textInput ? textInput.value.trim() : "",
    };

    try {
      const url = submittedId ? `${endpoint}/${encodeURIComponent(submittedId)}` : endpoint;
      const method = submittedId ? "PUT" : "POST";
      const resp = await fetch(url, {
        method,
        credentials: "same-origin",
        headers: authJsonHeaders(),
        body: JSON.stringify(payload),
      });
      const data = await resp.json().catch(() => null);
      if (!resp.ok || !data || !data.ok) {
        const msg =
          (data && data.error && data.error.message) ||
          (resp.status === 401
            ? "Please sign in to save your feedback."
            : "Could not save feedback. Please try again.");
        setStatus(msg, "error");
        if (submitBtn) submitBtn.disabled = false;
        return;
      }
      if (data.feedback && data.feedback.id) {
        submittedId = data.feedback.id;
      }
      setStatus("Thank you! Your feedback has been saved.", "success");
      if (followupEl) followupEl.classList.add("d-none");
      if (reopenBtn) {
        reopenBtn.textContent = "Edit feedback";
        reopenBtn.classList.remove("d-none");
      }
    } catch {
      setStatus("Network error while saving feedback. Please try again.", "error");
      if (submitBtn) submitBtn.disabled = false;
    } finally {
      isSubmitting = false;
      if (submitBtn) submitBtn.textContent = submittedId ? "Update Feedback" : "Submit Feedback";
    }
  }

  if (upBtn) upBtn.addEventListener("click", () => selectRating("up"));
  if (downBtn) downBtn.addEventListener("click", () => selectRating("down"));
  if (submitBtn) submitBtn.addEventListener("click", submitFeedback);
  if (skipBtn) {
    skipBtn.addEventListener("click", () => {
      if (followupEl) followupEl.classList.add("d-none");
      setStatus("Skipped optional follow-up.");
    });
  }
  if (dismissBtn) {
    dismissBtn.addEventListener("click", () => {
      setDismissed(activityType, activityId, true);
      renderCollapsed("Give feedback");
    });
  }
  if (reopenBtn) {
    reopenBtn.addEventListener("click", () => {
      renderExpanded();
      if (selectedRating) renderFollowUpOptions(selectedRating);
    });
  }

  if (isDismissed(activityType, activityId)) {
    renderCollapsed("Give feedback");
  }
}

/**
 * Wires all [data-svf-report-btn] triggers to the shared recommendation report modal.
 */
export function initRecommendationReporting() {
  const modalEl = document.getElementById("svfReportModal");
  if (!modalEl || modalEl.getAttribute("data-svf-report-init") === "true") return;
  modalEl.setAttribute("data-svf-report-init", "true");

  const form = document.getElementById("svfReportForm");
  const typeInput = document.getElementById("svfReportActivityType");
  const aidInput = document.getElementById("svfReportActivityId");
  const refInput = document.getElementById("svfReportRef");
  const catSelect = document.getElementById("svfReportCategory");
  const expInput = document.getElementById("svfReportExplanation");
  const statusEl = document.getElementById("svfReportStatus");
  const submitBtn = document.getElementById("svfReportSubmitBtn");
  let isSubmitting = false;

  function setStatus(msg, isError = false) {
    if (!statusEl) return;
    statusEl.textContent = msg;
    statusEl.className = `alert py-2 px-3 small mb-0 ${isError ? "alert-danger" : "alert-success"}`;
    statusEl.classList.toggle("d-none", !msg);
    statusEl.setAttribute("role", isError ? "alert" : "status");
  }

  document.addEventListener("click", (e) => {
    const trigger = e.target.closest("[data-svf-report-btn]");
    if (!trigger) return;
    e.preventDefault();
    if (typeInput) typeInput.value = trigger.getAttribute("data-activity-type") || "";
    if (aidInput) aidInput.value = trigger.getAttribute("data-activity-id") || "";
    if (refInput) refInput.value = trigger.getAttribute("data-recommendation-ref") || "general";
    if (catSelect) catSelect.value = "confusing";
    if (expInput) expInput.value = "";
    setStatus("");
    if (submitBtn) submitBtn.disabled = false;

    if (window.bootstrap && window.bootstrap.Modal) {
      window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
    } else {
      modalEl.classList.add("show");
      modalEl.style.display = "block";
    }
  });

  if (form) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (isSubmitting) return;
      isSubmitting = true;
      if (submitBtn) submitBtn.disabled = true;
      setStatus("");

      const payload = {
        activity_type: typeInput ? typeInput.value : "",
        activity_id: aidInput ? aidInput.value : "",
        recommendation_reference: refInput ? refInput.value : "",
        issue_category: catSelect ? catSelect.value : "other",
        explanation: expInput ? expInput.value.trim() : "",
      };

      try {
        const resp = await fetch("/api/v1/feedback/recommendation-report", {
          method: "POST",
          credentials: "same-origin",
          headers: authJsonHeaders(),
          body: JSON.stringify(payload),
        });
        const data = await resp.json().catch(() => null);
        if (!resp.ok || !data || !data.ok) {
          const msg =
            (data && data.error && data.error.message) ||
            (resp.status === 401
              ? "Please sign in to report a recommendation."
              : "Could not submit report. Please try again.");
          setStatus(msg, true);
          if (submitBtn) submitBtn.disabled = false;
          return;
        }
        setStatus("Report submitted. You can track its status in My Feedback.");
      } catch {
        setStatus("Network error while submitting report. Please try again.", true);
        if (submitBtn) submitBtn.disabled = false;
      } finally {
        isSubmitting = false;
      }
    });
  }
}

export function initAllFeedbackWidgets() {
  document.querySelectorAll("[data-svf-widget]").forEach((el) => {
    initFeedbackWidget(el);
  });
  initRecommendationReporting();
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAllFeedbackWidgets);
  } else {
    initAllFeedbackWidgets();
  }
}
