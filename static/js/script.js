/**
 * Frontend Bootstrap (static/js/script.js)
 * =========================================
 * Application bootstrap and backwards-compatibility module.
 * Modular feature code has been extracted to static/js/modules/:
 * - utils.js: CSRF helpers, escaping, toasts, clipboard helpers
 * - theme.js: Dark/light mode theme management
 * - common.js: Shared UI widgets (back-to-top, accessibility, session timeout, drawer)
 * - analysis.js: Resume upload, character counters, progress pipeline
 * - dashboard.js: Visualizations, skill gaps, roadmaps, walkthrough
 * - interview.js: Mock interview simulator, voice coach, timers, drafts
 * - bookmarks.js: Coding and interview question bookmarks
 * - tracker.js: Company explorer and checklists
 * - streaks.js: Preparation streaks and activity tracking
 * - auth.js: Password toggle and strength meter
 * - self_intro.js: Self-introduction pitch studio
 * - project_deep_dive.js: Architecture defense simulator
 * - cover_letter.js: Tailored cover letter studio
 */

import { getCsrfToken, escapeHtml, showToast, copyToClipboard, extractPlainText, writeToClipboard, announceCopyStatus, copyWithFeedback } from "./modules/utils.js";
import { getPreferredTheme, setTheme, updateThemeIcon, initThemeToggle } from "./modules/theme.js";
import { initCommon, initBackToTop, initAccessibility, initRecentAnalysesDrawer, initSessionTimeout, clearAllInterviewDrafts, initInterviewDraftLogoutCleanup } from "./modules/common.js";
import { initKeyboardShortcuts, openShortcutsModal, closeShortcutsModal } from "./modules/keyboard_shortcuts.js";
import { initChartAccessibility, toggleChartTableView } from "./modules/chart_accessibility.js";
import { initFormUpload, initCharacterCounters, initCircularProgress } from "./modules/analysis.js";
import { initDashboard, initSkillGapFilter, initRoleSkillGapSelector, initRoadmapTracker, initRoadmapExport, initProgressTracker, initOutreachGenerator, initCopySuggestions, initRoleBasedPrep, initSkillsComparisonChart, initResumeKeywordHighlighter, initSectionFeedback, initUserWalkthrough } from "./modules/dashboard.js";
import { initMockInterview } from "./modules/interview.js";
import { initCodingBookmarks, initInterviewBookmarks } from "./modules/bookmarks.js";
import { initCompanyExplorer } from "./modules/tracker.js";
import { initStreakTracker } from "./modules/streaks.js";
import { initPasswordToggle, initPasswordStrengthIndicator } from "./modules/auth.js";
import { OKABE_ITO, createAccessiblePattern, getChartThemeTokens } from "./modules/chart_palette.js";
import { initSelfIntroductionStudio } from "./modules/self_intro.js";
import { initProjectDeepDive } from "./modules/project_deep_dive.js";
import { initTailoredCoverLetterStudio } from "./modules/cover_letter.js";

// Re-export for module consumers
export {
  getCsrfToken,
  escapeHtml,
  showToast,
  copyToClipboard,
  extractPlainText,
  writeToClipboard,
  announceCopyStatus,
  copyWithFeedback,
  initThemeToggle,
  getPreferredTheme,
  setTheme,
  updateThemeIcon,
  initCommon,
  initBackToTop,
  initAccessibility,
  initRecentAnalysesDrawer,
  initSessionTimeout,
  clearAllInterviewDrafts,
  initInterviewDraftLogoutCleanup,
  initKeyboardShortcuts,
  openShortcutsModal,
  closeShortcutsModal,
  initFormUpload,
  initCharacterCounters,
  initCircularProgress,
  initDashboard,
  initSkillGapFilter,
  initRoleSkillGapSelector,
  initRoadmapTracker,
  initRoadmapExport,
  initProgressTracker,
  initOutreachGenerator,
  initCopySuggestions,
  initRoleBasedPrep,
  initSkillsComparisonChart,
  initResumeKeywordHighlighter,
  initSectionFeedback,
  initUserWalkthrough,
  initMockInterview,
  initCodingBookmarks,
  initInterviewBookmarks,
  initCompanyExplorer,
  initStreakTracker,
  initPasswordToggle,
  initPasswordStrengthIndicator,
  initSelfIntroductionStudio,
  initProjectDeepDive,
  initTailoredCoverLetterStudio,
  initChartAccessibility,
  toggleChartTableView
};

// Expose public API on window for backwards compatibility with inline templates
if (typeof window !== "undefined") {
  window.getCsrfToken = getCsrfToken;
  window.escapeHtml = escapeHtml;
  window.showToast = showToast;
  window.copyToClipboard = copyToClipboard;
  window.clearAllInterviewDrafts = clearAllInterviewDrafts;
  window.initChartAccessibility = initChartAccessibility;
  window.toggleChartTableView = toggleChartTableView;
}
document.addEventListener("DOMContentLoaded", () => {
  const modeUploadRadio = document.getElementById("modeUploadFile");
  const modePasteRadio = document.getElementById("modePasteText");
  const uploadPanel = document.getElementById("uploadResumePanel");
  const pastePanel = document.getElementById("pasteResumePanel");
  const fileInput = document.getElementById("resumeFileInput");
  const pastedTextarea = document.getElementById("pastedResumeTextarea");
  const charCounter = document.getElementById("pastedCharCounter");

  const previewBtn = document.getElementById("btnPreviewSections");
  const previewCard = document.getElementById("detectedSectionsPreviewCard");
  const previewAlert = document.getElementById("previewAlertBox");
  const formatBadge = document.getElementById("detectedFormatBadge");
  const warningsBox = document.getElementById("sectionDetectionWarnings");
  const analysisForm = document.getElementById("resumeAnalysisForm");
  const correctedSectionsHidden = document.getElementById("correctedSectionsJson");

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  function showPreviewAlert(type, message) {
    if (!previewAlert) return;
    previewAlert.className = `alert alert-${type}`;
    previewAlert.textContent = message;
  }

  function syncInputMode() {
    const isPaste = Boolean(modePasteRadio && modePasteRadio.checked);
    if (uploadPanel) uploadPanel.classList.toggle("d-none", isPaste);
    if (pastePanel) pastePanel.classList.toggle("d-none", !isPaste);
    if (isPaste && fileInput) {
      fileInput.value = "";
    }
    if (!isPaste && pastedTextarea) {
      pastedTextarea.value = "";
      updateCharCounter();
    }
  }

  function updateCharCounter() {
    if (!pastedTextarea || !charCounter) return;
    const maxLen = parseInt(pastedTextarea.getAttribute("maxlength") || "15000", 10);
    const currentLen = pastedTextarea.value.length;
    charCounter.textContent = `${currentLen.toLocaleString()} / ${maxLen.toLocaleString()} characters`;
    charCounter.classList.toggle("text-danger", currentLen >= maxLen);
  }

  if (modeUploadRadio) modeUploadRadio.addEventListener("change", syncInputMode);
  if (modePasteRadio) modePasteRadio.addEventListener("change", syncInputMode);
  if (pastedTextarea) pastedTextarea.addEventListener("input", updateCharCounter);

  if (previewBtn) {
    previewBtn.addEventListener("click", async () => {
      const formData = new FormData();
      const isPaste = Boolean(modePasteRadio && modePasteRadio.checked);

      if (isPaste) {
        formData.append("pasted_resume_text", pastedTextarea ? pastedTextarea.value : "");
      } else if (fileInput && fileInput.files && fileInput.files[0]) {
        formData.append("resume_file", fileInput.files[0]);
      } else {
        showPreviewAlert("warning", "Please select a PDF/DOCX file or paste your resume text first.");
        return;
      }

      previewBtn.disabled = true;
      const origLabel = previewBtn.textContent;
      previewBtn.textContent = "Parsing Sections...";

      try {
        const resp = await fetch("/api/resume/preview", {
          method: "POST",
          headers: {
            ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
          },
          body: formData,
        });
        const data = await resp.json();

        if (!resp.ok || !data.success) {
          showPreviewAlert("danger", data.message || "Could not parse resume sections.");
          return;
        }

        if (previewAlert) previewAlert.classList.add("d-none");
        if (previewCard) previewCard.classList.remove("d-none");

        if (formatBadge) {
          formatBadge.textContent = data.is_linkedin_pdf
            ? "LinkedIn 'Save to PDF' Detected"
            : "Standard Resume Layout";
        }

        if (warningsBox) {
          if (Array.isArray(data.warnings) && data.warnings.length > 0) {
            warningsBox.textContent = data.warnings.join(" ");
            warningsBox.classList.remove("d-none");
          } else {
            warningsBox.classList.add("d-none");
          }
        }

        const sections = data.sections || {};
        document.querySelectorAll(".preview-section-field").forEach((field) => {
          const secKey = field.dataset.section;
          field.value = sections[secKey] || "";
        });

        previewCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
      } catch (err) {
        showPreviewAlert("danger", "Network error while previewing resume sections.");
      } finally {
        previewBtn.disabled = false;
        previewBtn.textContent = origLabel;
      }
    });
  }

  // Serialize edited preview sections before submitting /analyze
  if (analysisForm) {
    analysisForm.addEventListener("submit", () => {
      if (!previewCard || previewCard.classList.contains("d-none") || !correctedSectionsHidden) {
        return;
      }
      const editedSections = {};
      document.querySelectorAll(".preview-section-field").forEach((field) => {
        editedSections[field.dataset.section] = field.value || "";
      });
      correctedSectionsHidden.value = JSON.stringify(editedSections);
    });
  }
});
// Bootstrap on DOMContentLoaded
document.addEventListener("DOMContentLoaded", () => {
  const statusBanner = document.getElementById("aiRetryStatusBanner");
  const statusTitle = document.getElementById("aiRetryStatusTitle");
  const statusMessage = document.getElementById("aiRetryStatusMessage");
  const cooldownBadge = document.getElementById("aiRetryCooldownBadge");

  function escapeHtml(value) {
    const div = document.createElement("div");
    div.textContent = value == null ? "" : String(value);
    return div.innerHTML;
  }

  function showAiBanner(type, title, message, badgeText = "") {
    if (!statusBanner) return;
    statusBanner.className = `alert alert-${type} d-flex align-items-center justify-content-between mb-4`;
    statusTitle.textContent = title;
    statusMessage.textContent = ` ${message}`;
    if (badgeText) {
      cooldownBadge.textContent = badgeText;
      cooldownBadge.classList.remove("d-none");
    } else {
      cooldownBadge.classList.add("d-none");
    }
  }

  function renderSectionHtml(section, data) {
    if (section === "skill_gaps" && Array.isArray(data)) {
      const rows = data
        .map(
          (gap) => `
          <tr>
            <td><strong>${escapeHtml(gap.skill)}</strong></td>
            <td><span class="badge bg-danger">${escapeHtml(gap.priority || gap.importance || "High")}</span></td>
            <td>${escapeHtml(gap.learning_time || "1-2 weeks")}</td>
            <td>
              <div>${escapeHtml(gap.learning_resource || "")}</div>
              <small class="text-muted">Project: ${escapeHtml(gap.project_suggestion || "")}</small>
            </td>
          </tr>`
        )
        .join("");
      return `
        <div class="table-responsive">
          <table class="table table-hover align-middle">
            <thead>
              <tr>
                <th>Missing Skill</th>
                <th>Priority</th>
                <th>Est. Time</th>
                <th>Recommended Resource & Project</th>
              </tr>
            </thead>
            <tbody>${rows}</tbody>
          </table>
        </div>`;
    }

    if (section === "roadmap" && Array.isArray(data)) {
      const items = data
        .map(
          (week, idx) => `
          <div class="accordion-item">
            <h2 class="accordion-header">
              <button class="accordion-button ${idx === 0 ? "" : "collapsed"}" type="button" data-bs-toggle="collapse" data-bs-target="#weekCollapseRetry${idx}">
                ${escapeHtml(week.week || `Week ${idx + 1}`)} (${escapeHtml(week.estimated_hours || 10)} hrs)
              </button>
            </h2>
            <div id="weekCollapseRetry${idx}" class="accordion-collapse collapse ${idx === 0 ? "show" : ""}">
              <div class="accordion-body">
                <p><strong>Topics:</strong> ${escapeHtml((week.topics || []).join(", "))}</p>
                <p><strong>Coding Practice:</strong> ${escapeHtml((week.coding_practice || []).join(", "))}</p>
                <p class="mb-0"><strong>Revision:</strong> ${escapeHtml((week.revision_tasks || []).join(", "))}</p>
              </div>
            </div>
          </div>`
        )
        .join("");
      return `<div class="accordion" id="roadmapAccordionRetry">${items}</div>`;
    }

    if (section === "interview_questions" && Array.isArray(data)) {
      const list = data
        .map((q) => {
          const category = typeof q === "object" && q !== null ? q.category || "Interview" : "Interview";
          const question = typeof q === "object" && q !== null ? q.question || "" : String(q);
          return `
            <li class="list-group-item">
              <span class="badge bg-secondary me-2">${escapeHtml(category)}</span>
              ${escapeHtml(question)}
            </li>`;
        })
        .join("");
      return `<ul class="list-group list-group-flush">${list}</ul>`;
    }

    return `<pre class="mb-0 small">${escapeHtml(JSON.stringify(data, null, 2))}</pre>`;
  }

  document.addEventListener("DOMContentLoaded", () => {
    const selectedRatings = {};

    function getCsrfToken() {
      const meta = document.querySelector('meta[name="csrf-token"]');
      return meta ? meta.getAttribute("content") : "";
    }

    async function sendAnonymousFeedback(sectionName, rating, reason, statusEl) {
      try {
        const response = await fetch("/api/feedback/section", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
          },
          // Strictly send ONLY section_name, rating, and optional short reason
          body: JSON.stringify({
            section_name: sectionName,
            rating,
            reason: reason || "",
          }),
        });
        const data = await response.json();
        if (!statusEl) return;

        statusEl.classList.remove("d-none", "text-danger", "text-success");
        if (!response.ok || !data.success) {
          statusEl.classList.add("text-danger");
          statusEl.textContent = data.message || "Could not record feedback.";
          return;
        }

        statusEl.classList.add("text-success");
        statusEl.textContent =
          "Anonymous rating saved (section, rating & prompt version only).";
      } catch (err) {
        if (statusEl) {
          statusEl.classList.remove("d-none", "text-success");
          statusEl.classList.add("text-danger");
          statusEl.textContent = "Network error while saving feedback.";
        }
      }
    }

    document.addEventListener("click", async (event) => {
      const thumbBtn = event.target.closest(".btn-section-thumb");
      if (thumbBtn) {
        const section = thumbBtn.dataset.section;
        const rating = thumbBtn.dataset.rating;
        selectedRatings[section] = rating;

        const widget = thumbBtn.closest(".section-feedback-widget");
        if (widget) {
          widget.querySelectorAll(".btn-section-thumb").forEach((btn) => {
            btn.classList.remove("active");
          });
          thumbBtn.classList.add("active");
        }

        const reasonBox = document.getElementById(`feedback-reason-box-${section}`);
        if (reasonBox) {
          reasonBox.classList.remove("d-none");
        }

        const statusEl = document.getElementById(`feedback-status-${section}`);
        await sendAnonymousFeedback(section, rating, "", statusEl);
        return;
      }

      const submitReasonBtn = event.target.closest(".btn-submit-section-feedback");
      if (submitReasonBtn) {
        const section = submitReasonBtn.dataset.section;
        const rating = selectedRatings[section];
        if (!rating) return;

        const reasonInput = document.getElementById(`feedback-reason-input-${section}`);
        const statusEl = document.getElementById(`feedback-status-${section}`);
        const reasonText = reasonInput ? reasonInput.value.trim() : "";

        submitReasonBtn.disabled = true;
        await sendAnonymousFeedback(section, rating, reasonText, statusEl);
        submitReasonBtn.disabled = false;
      }
    });
  });
  document.addEventListener("click", async (event) => {
    const btn = event.target.closest(".retry-section-btn");
    if (!btn) return;

    const analysisId = btn.dataset.analysisId;
    const section = btn.dataset.section;
    const sectionLabel = btn.dataset.sectionLabel || section;
    const contentContainer = document.getElementById(`section-content-${section}`);
    const card = document.getElementById(`section-card-${section}`);
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    const csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";

    btn.disabled = true;
    const originalText = btn.textContent;
    btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1" role="status"></span> Replaying...';

    const aiRetryMeta = document.getElementById("aiRetryRecordMeta");
    const aiRetryStatusBadge = document.getElementById("aiRetryRecordStatusBadge");
    if (aiRetryMeta) aiRetryMeta.classList.remove("d-none");
    if (aiRetryStatusBadge) {
      aiRetryStatusBadge.textContent = "Replaying...";
      aiRetryStatusBadge.className = "badge bg-info text-white rounded-pill me-1";
    }

    showAiBanner(
      "info",
      "New AI Request Initiated:",
      `Sending a targeted Gemini AI request to regenerate "${sectionLabel}". Other report sections remain untouched.`,
      "AI Request In Progress"
    );

    try {
      const response = await fetch(`/api/analysis/${encodeURIComponent(analysisId)}/retry-section`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(csrfToken ? { "X-CSRFToken": csrfToken } : {}),
        },
        body: JSON.stringify({ section }),
      });

      const payload = await response.json();

      if (response.status === 429) {
        const waitSeconds = payload.retry_after_seconds || 60;
        const hint = payload.retry_after_hint || `try again in ${waitSeconds} seconds`;
        showAiBanner(
          "warning",
          "AI Rate Limit Reached:",
          `No new AI request can be sent right now. Please ${hint}.`,
          `Retry in ${waitSeconds}s`
        );
        btn.disabled = false;
        btn.textContent = originalText;
        return;
      }

      if (!response.ok || !payload.success) {
        const retryHint = payload.retry_after_hint
          ? ` ${payload.retry_after_hint}`
          : " You may retry this section again shortly.";
        showAiBanner(
          "danger",
          "Section Retry Unsuccessful:",
          `${payload.message || "Could not regenerate section."}${retryHint}`,
          "Retry Available"
        );
        if (aiRetryStatusBadge) {
          aiRetryStatusBadge.textContent = "Pending Retry";
          aiRetryStatusBadge.className = "badge bg-warning text-dark rounded-pill me-1";
        }
        btn.disabled = false;
        btn.textContent = originalText;
        return;
      }

      if (contentContainer) {
        contentContainer.innerHTML = renderSectionHtml(section, payload.data);
      }
      if (card) {
        const badge = card.querySelector(".card-header .badge");
        if (badge) {
          badge.className = "badge bg-success";
          badge.textContent = "Recovered";
        }
      }

      if (aiRetryStatusBadge) {
        aiRetryStatusBadge.textContent = "Succeeded";
        aiRetryStatusBadge.className = "badge bg-success text-white rounded-pill me-1";
      }

      const aiNotice =
        (payload.ai_request && payload.ai_request.notice) ||
        `Regenerated "${sectionLabel}" via a new Gemini AI request.`;
      const nextCallGuidance =
        (payload.rate_limit && payload.rate_limit.guidance) ||
        "You may make another AI request immediately.";

      showAiBanner(
        "success",
        "AI Request Completed:",
        `${aiNotice} ${nextCallGuidance}`,
        `Quota: ${payload.rate_limit?.quota || "Active"}`
      );
    } catch (err) {
      showAiBanner(
        "danger",
        "Network Error:",
        "Unable to reach the server to complete the AI request. Existing sections are safe; you may retry immediately.",
        "Retry Available"
      );
      if (aiRetryStatusBadge) {
        aiRetryStatusBadge.textContent = "Failed (Safe Record Stored)";
        aiRetryStatusBadge.className = "badge bg-danger text-white rounded-pill me-1";
      }
      btn.disabled = false;
      btn.textContent = originalText;
    }
  });
});

/**
 * Clear all interview draft answers from browser storage (#475).
 * Used upon user logout, session end, or account reset.
 */
function clearAllInterviewDrafts() {
  try {
    const keysToRemove = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith("interview_draft_")) {
        keysToRemove.push(k);
      }
    }
    keysToRemove.forEach((k) => localStorage.removeItem(k));
  } catch (err) {
    console.warn("Unable to clear interview drafts from localStorage:", err);
  }
}
window.clearAllInterviewDrafts = clearAllInterviewDrafts;

function initInterviewDraftLogoutCleanup() {
  if (document.cookie.includes("interview_drafts_cleared=1")) {
    clearAllInterviewDrafts();
    document.cookie = "interview_drafts_cleared=; Max-Age=0; path=/;";
  }
  document.addEventListener("click", (e) => {
    const logoutTarget = e.target.closest('a[href*="/logout"], form[action*="/logout"] button, #logoutLink, .btn-logout, [data-action="logout"]');
    if (logoutTarget) {
      clearAllInterviewDrafts();
    }
  });
  document.addEventListener("submit", (e) => {
    const formAction = e.target.getAttribute("action") || "";
    if (formAction.includes("/logout")) {
      clearAllInterviewDrafts();
    }
  });
  if (window.location.pathname.includes("/logout") || window.location.pathname.includes("/login")) {
    clearAllInterviewDrafts();
  }
}

/**
 * Resolves preferred color scheme based on stored user choice,
 * defaulting to the system preference (prefers-color-scheme) (#158).
 */
function getPreferredTheme() {
  try {
    const sessPref = sessionStorage.getItem("themePreference");
    if (sessPref === "dark" || sessPref === "light") {
      return sessPref;
    }
    if (sessPref === "system") {
      return (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
    }
  } catch (e) {
    // Ignore storage errors
  }
  const storedTheme = localStorage.getItem("theme");
  if (storedTheme === "dark" || storedTheme === "light") {
    return storedTheme;
  }
  if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    return "dark";
  }
  return "light";
}

function setTheme(theme) {
  document.documentElement.setAttribute("data-bs-theme", theme);
  document.documentElement.style.colorScheme = theme;
  const toggleBtns = document.querySelectorAll(".theme-toggle-btn");
  toggleBtns.forEach((btn) => updateThemeIcon(btn, theme));
}

function initThemeToggle() {
  const currentTheme = getPreferredTheme();
  setTheme(currentTheme);

  const toggleBtns = document.querySelectorAll(".theme-toggle-btn");
  toggleBtns.forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      const activeTheme = document.documentElement.getAttribute("data-bs-theme") || "light";
      const newTheme = activeTheme === "dark" ? "light" : "dark";
      localStorage.setItem("theme", newTheme);
      try { sessionStorage.setItem("themePreference", newTheme); } catch (err) {}
      setTheme(newTheme);
    });
  });

  // Listen to live system preference changes when user hasn't explicitly stored a choice
  if (window.matchMedia) {
    try {
      const mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
      const handleSystemChange = (e) => {
        if (!localStorage.getItem("theme")) {
          setTheme(e.matches ? "dark" : "light");
        }
      };
      if (typeof mediaQuery.addEventListener === "function") {
        mediaQuery.addEventListener("change", handleSystemChange);
      } else if (typeof mediaQuery.addListener === "function") {
        mediaQuery.addListener(handleSystemChange);
      }
    } catch (mqErr) {
      console.debug("matchMedia listener not supported:", mqErr);
    }
  }
}

function updateThemeIcon(btn, theme) {
  if (theme === "dark") {
    btn.innerHTML = '<i class="fa-solid fa-sun text-warning"></i>';
    btn.title = "Switch to Light Mode";
  } else {
    btn.innerHTML = '<i class="fa-solid fa-moon text-secondary"></i>';
    btn.title = "Switch to Dark Mode";
  }
}

/**
 * Filter and search controls for the Skill Gap assessment table on the dashboard
 */
function initSkillGapFilter() {
  const searchInput = document.getElementById("skillSearchInput");
  const priorityFilter = document.getElementById("skillPriorityFilter");
  const table = document.getElementById("skillGapTable");
  const countBadge = document.getElementById("skillFilterCount");
  const emptyState = document.getElementById("skillGapEmptyState");

  if (!table || !searchInput || !priorityFilter) return;

  function applyFilter() {
    const rows = table.querySelectorAll("tbody tr.skill-gap-row");
    const totalRows = rows.length;
    const q = searchInput.value.toLowerCase().trim();
    const p = priorityFilter.value;
    let visibleCount = 0;

    rows.forEach((row) => {
      const skillName = (row.getAttribute("data-skill") || "").toLowerCase();
      const priority = (row.getAttribute("data-priority") || "").toLowerCase();
      const fullText = row.innerText.toLowerCase();

      const matchesSearch = !q || skillName.includes(q) || fullText.includes(q);
      const matchesPriority = p === "ALL" || priority === p.toLowerCase();

      if (matchesSearch && matchesPriority) {
        row.style.display = "";
        visibleCount++;
      } else {
        row.style.display = "none";
      }
    });

    if (emptyState) {
      if (visibleCount === 0 && totalRows > 0) {
        emptyState.classList.remove("d-none");
      } else {
        emptyState.classList.add("d-none");
      }
    }

    if (countBadge) {
      if (q || p !== "ALL") {
        countBadge.innerText = `Showing ${visibleCount} of ${totalRows} Skills`;
      } else {
        countBadge.innerText = `${totalRows} Skills`;
      }
    }
  }

  // Bind listener safely
  searchInput.oninput = applyFilter;
  priorityFilter.onchange = applyFilter;

  searchInput.onkeydown = (e) => {
    if (e.key === "Escape" && searchInput.value) {
      searchInput.value = "";
      applyFilter();
    }
  };
}

/**
 * Role-targeted Skill Gap Selector (#495)
 * Dynamically switches benchmark target role without full page reload,
 * updating role match score, readiness verdict, matched competencies,
 * and missing skills with their suggested topics to learn.
 */
function initRoleSkillGapSelector() {
  const roleSelector = document.getElementById("roleGapSelector");
  if (!roleSelector) return;

  const container = document.getElementById("dashboardContainer");
  const analysisId = (container && container.getAttribute("data-analysis-id")) ||
    (window.location.pathname.split("/")[2] || "");

  roleSelector.addEventListener("change", async function () {
    const selectedRoleId = this.value;
    if (!selectedRoleId) return;

    // Elements to update
    const scoreBadge = document.getElementById("roleMatchScore");
    const readinessBadge = document.getElementById("roleReadinessBadge");
    const matchedRatio = document.getElementById("roleMatchedRatio");
    const descText = document.getElementById("roleBenchmarkDesc");
    const matchedCount = document.getElementById("roleMatchedSkillsCount");
    const matchedList = document.getElementById("roleMatchedSkillsList");
    const tableBody = document.querySelector("#skillGapTable tbody");
    const countBadge = document.getElementById("skillFilterCount");

    if (scoreBadge) {
      scoreBadge.innerHTML = '<span class="spinner-border spinner-border-sm text-primary" role="status"></span>';
    }

    try {
      let data = null;
      if (analysisId) {
        const resp = await fetch(`/api/analysis/${encodeURIComponent(analysisId)}/role-skill-gap?role=${encodeURIComponent(selectedRoleId)}`);
        if (resp.ok) {
          data = await resp.json();
        }
      }
      if (!data) {
        // Fallback to general analyze endpoint
        const resp = await fetch("/api/skill-gap/analyze", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ role_id: selectedRoleId, analysis_id: analysisId }),
        });
        if (resp.ok) {
          data = await resp.json();
        }
      }

      if (!data || (!data.success && data.status !== "success")) {
        throw new Error((data && data.error) ? data.error : "Failed to load role skill gap data");
      }

      const roleData = data.data || data;

      // 1. Update Match Score
      if (scoreBadge) {
        scoreBadge.textContent = `${roleData.match_percentage}%`;
      }

      // 2. Update Readiness Badge
      if (readinessBadge) {
        readinessBadge.textContent = roleData.readiness_verdict || "Targeted Prep";
        readinessBadge.className = "badge border " + (
          roleData.match_percentage >= 80 ? "bg-success-subtle text-success" :
            (roleData.match_percentage >= 55 ? "bg-primary-subtle text-primary" : "bg-warning-subtle text-warning")
        );
      }

      // 3. Update Ratio & Description
      if (matchedRatio) {
        matchedRatio.textContent = `${(roleData.matched_skills || []).length} / ${(roleData.total_required || 0) + (roleData.total_nice_to_have || 0)}`;
      }
      if (descText && roleData.role_description) {
        descText.textContent = roleData.role_description;
      }

      // 4. Update Matched Skills List
      if (matchedList && roleData.matched_skills) {
        if (matchedCount) matchedCount.textContent = roleData.matched_skills.length;
        if (roleData.matched_skills.length === 0) {
          matchedList.innerHTML = '<span class="text-muted small fst-italic">No matched competencies detected for this role yet.</span>';
        } else {
          matchedList.innerHTML = roleData.matched_skills.map((m) => {
            return `<span class="badge bg-success-subtle text-success border border-success-subtle rounded-pill px-3 py-1 small">
              <i class="fa-solid fa-check small me-1"></i>${escapeHtml(m.skill)}
              <span class="opacity-75 ms-1 fw-normal" style="font-size: 0.75rem;">(${escapeHtml(m.type || "Required")})</span>
            </span>`;
          }).join(" ");
        }
      }

      // 5. Update Missing Skills Table Rows with Suggested Topics
      if (tableBody && roleData.missing_skills) {
        const missing = roleData.missing_skills;
        if (countBadge) {
          countBadge.textContent = `${missing.length} Skills`;
        }

        if (missing.length === 0) {
          tableBody.innerHTML = `
            <tr id="skillGapNoItemsInitial">
              <td colspan="6" class="text-center py-5">
                <div class="empty-state-container p-4">
                  <i class="fa-solid fa-circle-check fa-3x text-success mb-3 d-block"></i>
                  <h5 class="fw-bold text-dark mb-1">No Skill Gaps Identified</h5>
                  <p class="text-secondary small mb-3">Your resume matches all required competencies for this target role! Explore the interview prep or practice DSA coding problems below.</p>
                </div>
              </td>
            </tr>
          `;
        } else {
          const rowsHtml = missing.map((gap) => {
            const reqBadge = gap.is_required
              ? '<span class="badge bg-danger-subtle text-danger border border-danger-subtle ms-1" style="font-size: 0.7rem;">Required</span>'
              : '<span class="badge bg-secondary-subtle text-secondary border ms-1" style="font-size: 0.7rem;">Nice-to-Have</span>';

            const topicsHtml = Array.isArray(gap.suggested_topics) && gap.suggested_topics.length > 0
              ? `<div class="small fw-semibold text-dark mb-1"><i class="fa-solid fa-graduation-cap text-primary me-1"></i> Suggested Topics to Learn:</div>
                 <ul class="mb-0 ps-3 small text-secondary">
                   ${gap.suggested_topics.map(t => `<li class="mb-1">${escapeHtml(t)}</li>`).join("")}
                 </ul>`
              : `<span class="text-secondary small">${escapeHtml(gap.learning_resource || "Core technical documentation & practice")}</span>`;

            const projectSuggestion = gap.project_suggestion || "";
            const copyBtn = projectSuggestion
              ? `<button type="button" class="btn btn-sm btn-outline-secondary rounded-pill py-0 px-2 flex-shrink-0 btn-copy-suggestion" data-copy-text="${escapeHtml(projectSuggestion)}" title="Copy mini project suggestion" aria-label="Copy mini project suggestion">
                   <i class="fa-regular fa-copy small"></i>
                 </button>`
              : "";

            let portfolioIdeasHtml = "";
            if (Array.isArray(gap.portfolio_project_ideas) && gap.portfolio_project_ideas.length > 0) {
              const projCards = gap.portfolio_project_ideas.map((proj) => {
                const diffBadgeClass = proj.difficulty === 'Beginner' ? 'bg-success-subtle text-success border border-success-subtle' :
                  (proj.difficulty === 'Intermediate' ? 'bg-primary-subtle text-primary border border-primary-subtle' : 'bg-warning-subtle text-warning-emphasis border border-warning-subtle');
                const techBadges = (proj.tech_stack || []).map((t) => {
                  const isLeveraged = (proj.existing_skills_leveraged || []).includes(t);
                  const isTarget = (proj.primary_missing_skill || '').toLowerCase() === t.toLowerCase();
                  if (isLeveraged) {
                    return `<span class="badge bg-success-subtle text-success border border-success-subtle" style="font-size:0.68rem;" title="Builds on your existing competency!"><i class="fa-solid fa-check me-1"></i>${escapeHtml(t)} (Your Skill)</span>`;
                  } else if (isTarget) {
                    return `<span class="badge bg-primary-subtle text-primary border border-primary-subtle" style="font-size:0.68rem;"><i class="fa-solid fa-star me-1"></i>${escapeHtml(t)} (Target Skill)</span>`;
                  }
                  return `<span class="badge bg-light text-dark border" style="font-size:0.68rem;">${escapeHtml(t)}</span>`;
                }).join(" ");

                const checklistItems = (proj.feature_checklist || []).map(f => `
                  <li class="text-secondary mb-1 d-flex align-items-baseline gap-1">
                    <i class="fa-regular fa-square-check text-success flex-shrink-0" style="font-size:0.72rem;"></i>
                    <span>${escapeHtml(f)}</span>
                  </li>
                `).join("");

                return `
                  <div class="p-2 bg-white rounded border portfolio-project-card shadow-xs mb-2">
                    <div class="d-flex justify-content-between align-items-start gap-1 flex-wrap mb-1">
                      <span class="fw-bold text-dark small">${escapeHtml(proj.title)}</span>
                      <div class="d-flex align-items-center gap-1">
                        <span class="badge ${diffBadgeClass}" style="font-size:0.68rem;">${escapeHtml(proj.difficulty)}</span>
                        <span class="badge bg-light text-secondary border" style="font-size:0.68rem;"><i class="fa-regular fa-clock me-1"></i>${escapeHtml(proj.estimated_duration || '2 weeks')}</span>
                      </div>
                    </div>
                    <div class="text-secondary small mb-2" style="font-size:0.78rem;">
                      <i class="fa-solid fa-bullseye text-primary me-1"></i><strong>Goal:</strong> ${escapeHtml(proj.goal)}
                    </div>
                    <div class="mb-2">
                      <span class="text-muted small fw-semibold d-block mb-1" style="font-size:0.72rem;">Suggested Tech Stack:</span>
                      <div class="d-flex flex-wrap gap-1">${techBadges}</div>
                    </div>
                    <div class="mb-2">
                      <span class="text-muted small fw-semibold d-block mb-1" style="font-size:0.72rem;">Feature Checklist:</span>
                      <ul class="list-unstyled mb-0 ps-1" style="font-size:0.75rem;">${checklistItems}</ul>
                    </div>
                    <div class="p-2 rounded bg-light border">
                      <div class="d-flex justify-content-between align-items-center mb-1">
                        <span class="text-dark small fw-semibold" style="font-size:0.72rem;"><i class="fa-solid fa-file-lines text-primary me-1"></i>Resume Bullet Template:</span>
                        <button type="button" class="btn btn-xs btn-outline-primary rounded-pill py-0 px-2 btn-copy-suggestion btn-copy-bullet-template"
                          data-copy-text="${escapeHtml(proj.resume_bullet_template || '')}" title="Copy resume bullet template" aria-label="Copy resume bullet template" style="font-size:0.68rem;">
                          <i class="fa-regular fa-copy me-1"></i>Copy Template
                        </button>
                      </div>
                      <div class="font-monospace text-dark p-2 rounded bg-white border resume-bullet-template-box" style="font-size:0.75rem; white-space:pre-wrap;">${escapeHtml(proj.resume_bullet_template || '')}</div>
                    </div>
                  </div>
                `;
              }).join("");

              const cleanSkillId = (gap.skill || '').replace(/[^a-zA-Z0-9]/g, '_');
              portfolioIdeasHtml = `
                <div class="mt-2">
                  <button type="button" class="btn btn-xs btn-outline-primary rounded-pill py-0 px-2 d-inline-flex align-items-center gap-1 btn-toggle-portfolio-projects"
                    data-bs-toggle="collapse" data-bs-target="#portfolioProjectsCollapse_dyn_${cleanSkillId}" aria-expanded="false" style="font-size:0.72rem;">
                    <i class="fa-solid fa-layer-group text-primary"></i>
                    <span>${gap.portfolio_project_ideas.length} Portfolio Project Ideas</span>
                    <i class="fa-solid fa-chevron-down ms-1" style="font-size:0.65rem;"></i>
                  </button>
                  <div class="collapse mt-2" id="portfolioProjectsCollapse_dyn_${cleanSkillId}">
                    <div class="d-flex flex-column gap-2 p-2 rounded bg-light-subtle border">
                      ${projCards}
                    </div>
                  </div>
                </div>
              `;
            }

            return `
              <tr class="skill-gap-row" data-skill="${escapeHtml((gap.skill || "").toLowerCase())}" data-priority="${escapeHtml(gap.priority || "Medium")}">
                <td>
                  <b class="text-primary">${escapeHtml(gap.skill)}</b>
                  ${reqBadge}
                </td>
                <td><span class="badge bg-light text-dark border">${escapeHtml(gap.importance || "High")}</span></td>
                <td>${escapeHtml(gap.learning_time || "2-3 weeks")}</td>
                <td>${topicsHtml}</td>
                <td>
                  <div class="d-flex align-items-center justify-content-between gap-1">
                    <span class="small text-muted">${escapeHtml(projectSuggestion)}</span>
                    ${copyBtn}
                  </div>
                  ${portfolioIdeasHtml}
                </td>
                <td>
                  <span class="badge badge-pill-priority priority-${escapeHtml((gap.priority || "medium").toLowerCase())}">
                    ${escapeHtml(gap.priority || "Medium")}
                  </span>
                </td>
              </tr>
            `;
          }).join("");

          tableBody.innerHTML = rowsHtml + `
            <tr id="skillGapEmptyState" class="d-none">
              <td colspan="6" class="text-center py-5">
                <div class="empty-state-container p-4">
                  <i class="fa-solid fa-filter-circle-xmark fa-3x mb-3 text-secondary d-block"></i>
                  <h5 class="fw-bold text-dark mb-1">No Matching Skills Found</h5>
                  <p class="text-secondary small mb-3">No identified missing skills matched your current keyword search or priority filter.</p>
                </div>
              </td>
            </tr>
          `;
        }

        // Re-attach filter listeners
        initSkillGapFilter();
      }

      // Update URL query param without full page reload
      const newUrl = new URL(window.location.href);
      newUrl.searchParams.set("role", selectedRoleId);
      window.history.replaceState({}, "", newUrl.toString());

      // 6. Update Role Preparation Difficulty Estimate (#604)
      const diffBadge = document.getElementById("roleDifficultyBadge");
      const weeksBadge = document.getElementById("rolePracticeWeeksBadge");
      const diffExpl = document.getElementById("roleDifficultyExplanation");
      if (diffBadge || weeksBadge || diffExpl) {
        try {
          const diffResp = await fetch("/api/role-difficulty-estimate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ analysis_id: analysisId, role_id: selectedRoleId })
          });
          const diffJson = await diffResp.json();
          if (diffJson.success && diffJson.difficulty) {
            const diff = diffJson.difficulty;
            if (diffBadge) {
              diffBadge.textContent = diff.difficulty_tier;
              diffBadge.className = "badge rounded-pill px-3 py-1 border " +
                (diff.difficulty_tier === "Easy" ? "bg-success text-white" : (diff.difficulty_tier === "Moderate" ? "bg-warning text-dark" : "bg-danger text-white"));
            }
            if (weeksBadge) {
              weeksBadge.textContent = `~${diff.estimated_weeks} Practice Weeks`;
            }
            if (diffExpl) {
              diffExpl.textContent = diff.explanation;
            }
          }
        } catch (e) {
          console.debug("Difficulty estimate update error", e);
        }
      }

    } catch (err) {
      console.error("Error switching target role benchmark:", err);
      if (scoreBadge) scoreBadge.textContent = "Error";
    }
  });
}

/**
 * Tracks interactive checklist tasks on the 6-Week Learning Roadmap
 * and persists completed task IDs in localStorage per analysis session.
 * Displays overall Preparation Progress Overview with total, completed, pending, and percentage.
 */
function initRoadmapTracker() {
  const container = document.getElementById("dashboardContainer");
  if (!container) return;

  const analysisId = container.getAttribute("data-analysis-id");
  if (!analysisId) return;

  const storageKey = `roadmap_tasks_${analysisId}`;
  let completedTasks = new Set();
  try {
    const saved = localStorage.getItem(storageKey);
    if (saved) {
      completedTasks = new Set(JSON.parse(saved));
    }
  } catch (e) {
    console.warn("Could not load roadmap progress from localStorage:", e);
  }

  const allCheckboxes = document.querySelectorAll(".roadmap-task-check");
  const weekCards = document.querySelectorAll(".week-card");
  const overallLabel = document.getElementById("overallRoadmapProgressLabel");
  const overallBar = document.getElementById("overallRoadmapProgressBar");
  const totalTasksEl = document.getElementById("totalRoadmapTasks");
  const completedTasksEl = document.getElementById("completedRoadmapTasks");
  const pendingTasksEl = document.getElementById("pendingRoadmapTasks");
  const completionPercentageEl = document.getElementById("roadmapCompletionPercentage");
  const completedInline = document.getElementById("completedTasksInline");
  const totalInline = document.getElementById("totalTasksInline");
  const percentInline = document.getElementById("progressPercentInline");
  const statusBadge = document.getElementById("roadmapProgressStatusBadge");
  const btnReset = document.getElementById("btnResetRoadmapProgress");

  function updateVisuals() {
    const totalAll = allCheckboxes.length;
    let checkedAll = 0;

    weekCards.forEach((card) => {
      const checksInWeek = card.querySelectorAll(".roadmap-task-check");
      let checkedInWeek = 0;
      checksInWeek.forEach((cb) => {
        if (cb.checked) checkedInWeek++;
      });

      const pct = checksInWeek.length > 0 ? Math.round((checkedInWeek / checksInWeek.length) * 100) : 0;
      const bar = card.querySelector(".week-progress-bar");
      const label = card.querySelector(".week-progress-label");
      if (bar) bar.style.width = `${pct}%`;
      if (label) label.innerText = `${pct}%`;

      checkedAll += checkedInWeek;
    });

    const pendingAll = Math.max(0, totalAll - checkedAll);
    const overallPct = totalAll > 0 ? Math.round((checkedAll / totalAll) * 100) : 0;

    if (totalTasksEl) totalTasksEl.innerText = totalAll;
    if (completedTasksEl) completedTasksEl.innerText = checkedAll;
    if (pendingTasksEl) pendingTasksEl.innerText = pendingAll;

    if (overallLabel) overallLabel.innerText = `${overallPct}%`;
    if (completionPercentageEl) completionPercentageEl.innerText = `${overallPct}% Completed`;

    if (overallBar) {
      overallBar.style.width = `${overallPct}%`;
      overallBar.setAttribute("aria-valuenow", overallPct);
    }

    if (completedInline) completedInline.innerText = checkedAll;
    if (totalInline) totalInline.innerText = totalAll;
    if (percentInline) percentInline.innerText = `${overallPct}%`;

    if (statusBadge) {
      if (totalAll === 0) {
        statusBadge.className = "badge bg-secondary-subtle text-secondary border border-secondary-subtle px-3 py-2 rounded-pill fw-bold";
        statusBadge.innerHTML = '<i class="fa-solid fa-circle-info me-1"></i> No Tasks';
      } else if (overallPct === 100) {
        statusBadge.className = "badge bg-success-subtle text-success border border-success-subtle px-3 py-2 rounded-pill fw-bold";
        statusBadge.innerHTML = '<i class="fa-solid fa-circle-check me-1"></i> Completed (100%)';
      } else if (overallPct >= 50) {
        statusBadge.className = "badge bg-primary-subtle text-primary border border-primary-subtle px-3 py-2 rounded-pill fw-bold";
        statusBadge.innerHTML = `<i class="fa-solid fa-chart-line me-1"></i> Over Halfway (${overallPct}%)`;
      } else if (overallPct > 0) {
        statusBadge.className = "badge bg-info-subtle text-info border border-info-subtle px-3 py-2 rounded-pill fw-bold";
        statusBadge.innerHTML = `<i class="fa-solid fa-play me-1"></i> In Progress (${overallPct}%)`;
      } else {
        statusBadge.className = "badge bg-secondary-subtle text-secondary border border-secondary-subtle px-3 py-2 rounded-pill fw-bold";
        statusBadge.innerHTML = '<i class="fa-solid fa-clock me-1"></i> Not Started (0%)';
      }
    }
  }

  allCheckboxes.forEach((cb) => {
    const taskId = cb.getAttribute("data-task-id");
    if (taskId && completedTasks.has(taskId)) {
      cb.checked = true;
      const span = cb.parentElement?.querySelector("span");
      if (span) span.style.textDecoration = "line-through";
    }

    cb.addEventListener("change", () => {
      const span = cb.parentElement?.querySelector("span");
      if (cb.checked) {
        if (taskId) completedTasks.add(taskId);
        if (span) span.style.textDecoration = "line-through";
      } else {
        if (taskId) completedTasks.delete(taskId);
        if (span) span.style.textDecoration = "none";
      }

      try {
        localStorage.setItem(storageKey, JSON.stringify(Array.from(completedTasks)));
      } catch (e) {
        console.warn("Failed saving roadmap task progress to localStorage:", e);
      }

      updateVisuals();
    });
  });

  if (btnReset) {
    btnReset.addEventListener("click", () => {
      completedTasks.clear();
      try {
        localStorage.removeItem(storageKey);
      } catch (e) {
        console.warn("Failed saving roadmap task progress to localStorage:", e);
      }
      allCheckboxes.forEach((cb) => {
        cb.checked = false;
        const span = cb.parentElement?.querySelector("span");
        if (span) span.style.textDecoration = "none";
      });
      updateVisuals();
    });
  }

  updateVisuals();
  initLearningResourceProgressTracking();
}

/**
 * Initializes interactive progress tracking for curated learning resources (#885).
 * Allows marking resources as not_started, started, or done, synchronizing with backend.
 */
function initLearningResourceProgressTracking() {
  document.addEventListener("click", async (e) => {
    const actionLink = e.target.closest(".resource-progress-action");
    if (!actionLink) return;

    e.preventDefault();
    const resourceId = actionLink.getAttribute("data-resource-id");
    const newStatus = actionLink.getAttribute("data-status");
    const skillName = actionLink.getAttribute("data-skill") || "";

    if (!resourceId || !newStatus) return;

    // Find parent container and toggle button
    const container = actionLink.closest(".resource-entry-card") || actionLink.closest(".roadmap-resource-item");
    const btn = container ? container.querySelector(".resource-progress-btn") : null;

    // Update UI immediately (optimistic UI)
    const updateButtonUI = (targetBtn, status) => {
      if (!targetBtn) return;
      targetBtn.classList.remove("btn-success", "btn-primary", "btn-outline-secondary");
      const textSpan = targetBtn.querySelector(".status-text");
      if (status === "done") {
        targetBtn.classList.add("btn-success");
        if (textSpan) textSpan.innerText = "✓ Done";
      } else if (status === "started") {
        targetBtn.classList.add("btn-primary");
        if (textSpan) textSpan.innerText = "⏳ Started";
      } else {
        targetBtn.classList.add("btn-outline-secondary");
        if (textSpan) textSpan.innerText = "○ To Do";
      }
    };

    const prevClasses = btn ? btn.className : "";
    const prevText = btn && btn.querySelector(".status-text") ? btn.querySelector(".status-text").innerText : "";

    // Synchronize across all cards for the same resource on the page
    document.querySelectorAll(`[data-resource-id="${resourceId}"] .resource-progress-btn`).forEach((b) => {
      updateButtonUI(b, newStatus);
    });

    try {
      const res = await fetch("/api/learning-resources/progress", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Requested-With": "XMLHttpRequest",
        },
        body: JSON.stringify({
          resource_id: resourceId,
          status: newStatus,
          skill_name: skillName,
        }),
      });

      if (!res.ok) {
        throw new Error(`HTTP error ${res.status}`);
      }
    } catch (err) {
      console.warn("Failed saving learning resource progress:", err);
      // Revert if error
      document.querySelectorAll(`[data-resource-id="${resourceId}"] .resource-progress-btn`).forEach((b) => {
        b.className = prevClasses;
        const s = b.querySelector(".status-text");
        if (s) s.innerText = prevText;
      });
    }
  });
}

function initCompanyExplorer() {
  const btn = document.getElementById("btnExploreCompany");
  const select = document.getElementById("companySelect");
  const modalEl = document.getElementById("companyModal");
  const modalBody = document.getElementById("companyModalBody");
  if (!btn || !select || !modalEl) return;

  btn.addEventListener("click", async () => {
    const company = select.value;
    if (!company || company === "General") {
      alert("Please select a specific company (e.g. Google, Microsoft, Amazon) to explore its hiring guide.");
      return;
    }
    const bsModal = new bootstrap.Modal(modalEl);
    modalBody.innerHTML = '<div class="text-center py-4"><span class="spinner-border text-primary" role="status"></span></div>';
    bsModal.show();

    try {
      const res = await fetch(`/api/company/${encodeURIComponent(company)}`);
      if (res.status === 401) {
        const nextUrl = encodeURIComponent(window.location.pathname + window.location.search);
        modalBody.innerHTML = `<div class="alert alert-info mb-0"><h6 class="fw-bold mb-1">Sign in required</h6><p class="small mb-2">Please sign in to view the hiring guide for <strong>${escapeHtml(company)}</strong>.</p><a href="/login?next=${nextUrl}" class="btn btn-sm btn-primary">Sign in</a></div>`;
        return;
      }
      const data = await res.json();
      if (data.success && data.details) {
        const d = data.details;

        const escapeHtml = (str) => {
          if (!str) return "";
          return String(str).replace(/[&<>"']/g, (m) => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#039;"
          })[m]);
        };

        const lastUpdated = d.last_updated_display || d.last_updated || "Date unconfirmed";
        const sourceName = d.source_name || "Campus Placement Archives";
        const sourceUrl = d.source_url;
        const isVerified = Boolean(d.is_verified || d.verification_status === "verified");
        const isOutdated = Boolean(d.is_outdated);

        // Verification Badge
        const verificationBadgeHtml = isVerified
          ? `<span class="badge bg-success-subtle text-success border border-success-subtle px-2 py-1"><i class="fa-solid fa-circle-check me-1"></i>Verified Hiring Guide</span>`
          : `<span class="badge bg-secondary-subtle text-secondary border border-secondary-subtle px-2 py-1"><i class="fa-solid fa-compass me-1"></i>General Preparation Guide</span>`;

        // Last Updated / Freshness Badge
        const freshnessBadgeHtml = isOutdated
          ? `<span class="badge bg-warning-subtle text-warning border border-warning-subtle px-2 py-1"><i class="fa-solid fa-clock-rotate-left me-1"></i>Last Updated: ${escapeHtml(lastUpdated)}</span>`
          : `<span class="badge bg-primary-subtle text-primary border border-primary-subtle px-2 py-1"><i class="fa-solid fa-calendar-check me-1"></i>Last Updated: ${escapeHtml(lastUpdated)}</span>`;

        // Source Link with external security attributes
        const sourceLinkHtml = (sourceUrl && (sourceUrl.startsWith("http://") || sourceUrl.startsWith("https://")))
          ? `<a href="${escapeHtml(sourceUrl)}" target="_blank" rel="noopener noreferrer" class="btn btn-sm btn-outline-primary rounded-pill px-3 py-1 text-decoration-none"><i class="fa-solid fa-arrow-up-right-from-square me-1"></i>Official Source Link</a>`
          : `<span class="badge bg-light text-muted border py-1 px-2"><i class="fa-solid fa-link-slash me-1"></i>Source Link Unavailable</span>`;

        // Outdated Warning Banner
        const outdatedWarningHtml = isOutdated
          ? `<div class="alert alert-warning border-warning-subtle d-flex align-items-start gap-2 p-3 rounded-3 mb-3">
               <i class="fa-solid fa-triangle-exclamation text-warning fs-5 mt-1"></i>
               <div class="small">
                 <strong>Notice: Verification Recommended for Current Season</strong>
                 <p class="mb-0 text-muted">${escapeHtml(d.outdated_warning || "This company hiring guide was last updated over a year ago. Hiring rounds, patterns, and eligibility may differ for the current recruitment season. Please verify with the official career portal before applying.")}</p>
               </div>
             </div>`
          : "";

        // Source Information Strip
        const sourceStripHtml = `
          <div class="p-3 bg-light rounded-3 border mb-3">
            <div class="d-flex flex-wrap justify-content-between align-items-center gap-2">
              <div>
                <span class="small text-muted d-block text-uppercase fw-semibold" style="font-size: 0.72rem; letter-spacing: 0.5px;">Information Source</span>
                <span class="small fw-bold text-dark"><i class="fa-solid fa-building-columns text-primary me-1"></i>${escapeHtml(sourceName)}</span>
                ${d.verified_by ? `<span class="small text-muted d-block" style="font-size: 0.75rem;">Verified by: ${escapeHtml(d.verified_by)}</span>` : ""}
              </div>
              <div>
                ${sourceLinkHtml}
              </div>
            </div>
          </div>
        `;

        // Section 1: Verified Information
        const eligibilityHtml = d.eligibility
          ? `<div class="mb-3">
               <h6 class="fw-bold small text-dark mb-1"><i class="fa-solid fa-user-graduate text-success me-2"></i>Eligibility Criteria:</h6>
               <p class="small text-secondary mb-0 bg-white p-2 rounded border border-light-subtle">${escapeHtml(d.eligibility)}</p>
             </div>`
          : `<div class="mb-3">
               <h6 class="fw-bold small text-dark mb-1"><i class="fa-solid fa-user-graduate text-success me-2"></i>Eligibility Criteria:</h6>
               <p class="small text-muted fst-italic mb-0 bg-white p-2 rounded border border-light-subtle">Eligibility criteria not officially specified. Consult your college placement cell for current cutoffs.</p>
             </div>`;

        const hiringProcessHtml = `
          <div class="mb-3">
            <h6 class="fw-bold small text-dark mb-1"><i class="fa-solid fa-list-check text-success me-2"></i>Hiring Process:</h6>
            <p class="small text-secondary mb-0 bg-white p-2 rounded border border-light-subtle">${escapeHtml(d.hiring_process || "Hiring process stages currently undergoing season update.")}</p>
          </div>
        `;

        const technicalRoundsHtml = `
          <div class="mb-3">
            <h6 class="fw-bold small text-dark mb-1"><i class="fa-solid fa-laptop-code text-success me-2"></i>Technical Rounds:</h6>
            <p class="small text-secondary mb-0 bg-white p-2 rounded border border-light-subtle">${escapeHtml(d.technical_rounds || "Technical round details currently being updated.")}</p>
          </div>
        `;

        const hrRoundsHtml = d.hr_rounds
          ? `<div class="mb-3">
               <h6 class="fw-bold small text-dark mb-1"><i class="fa-solid fa-handshake text-success me-2"></i>HR & Cultural Evaluation:</h6>
               <p class="small text-secondary mb-0 bg-white p-2 rounded border border-light-subtle">${escapeHtml(d.hr_rounds)}</p>
             </div>`
          : "";

        const assessmentSuggestUrl = `/companies/suggest?type=update&company_name=${encodeURIComponent(data.company)}`;
        const fmtCount = (v) => (v !== null && v !== undefined) ? escapeHtml(String(v)) : `<span class="text-muted fst-italic">Unknown</span>`;
        const fmtDur = (v) => (v !== null && v !== undefined) ? `${escapeHtml(String(v))} min` : `<span class="text-muted fst-italic">Unknown</span>`;
        const fmtBoolFlag = (v, trueCls) => {
          if (v === true) return `<span class="badge ${trueCls}">Yes</span>`;
          if (v === false) return `<span class="badge bg-success-subtle text-success border border-success-subtle">No</span>`;
          return `<span class="text-muted fst-italic">Unknown</span>`;
        };
        const assessmentPatternHtml = (d.assessment && Array.isArray(d.assessment.sections) && d.assessment.sections.length)
          ? `<div class="mb-3" data-assessment-pattern-box>
               <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-1">
                 <h6 class="fw-bold small text-dark mb-0"><i class="fa-solid fa-table-list text-primary me-2"></i>Online Assessment Pattern:</h6>
                 <span class="badge bg-info-subtle text-info border border-info-subtle small">Last verified: ${escapeHtml(d.assessment.last_verified || "Date unconfirmed")}</span>
               </div>
               <div class="table-responsive bg-white rounded border mb-1">
                 <table class="table table-sm align-middle mb-0" style="font-size: 0.78rem;">
                   <thead class="table-light">
                     <tr><th>Section</th><th>Questions</th><th>Duration</th><th>Neg. Marking</th><th>Sec. Cutoff</th><th>Notes</th></tr>
                   </thead>
                   <tbody>
                     ${d.assessment.sections.map((sec) => `
                       <tr>
                         <td class="fw-semibold text-dark">${escapeHtml(sec.name)}</td>
                         <td>${fmtCount(sec.question_count)}</td>
                         <td>${fmtDur(sec.duration_minutes)}</td>
                         <td>${fmtBoolFlag(sec.negative_marking, "bg-danger-subtle text-danger border border-danger-subtle")}</td>
                         <td>${fmtBoolFlag(sec.sectional_cutoff, "bg-warning-subtle text-dark border border-warning-subtle")}</td>
                         <td class="text-muted">${sec.notes ? escapeHtml(sec.notes) : "—"}</td>
                       </tr>
                     `).join("")}
                   </tbody>
                 </table>
               </div>
               <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 small text-muted" style="font-size: 0.75rem;">
                 <span>${d.assessment.source_url ? `Source: <a href="${escapeHtml(d.assessment.source_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(d.assessment.source_name || "Official Source")}</a>` : `Source: ${escapeHtml(d.assessment.source_name || "Official Source")}`}</span>
                 <a href="${assessmentSuggestUrl}" class="fw-semibold text-decoration-none"><i class="fa-solid fa-pen-to-square me-1"></i>Submit corrections</a>
               </div>
             </div>`
          : `<div class="mb-3" data-assessment-pattern-box>
               <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 p-2 rounded border bg-white small">
                 <span class="text-muted">Online assessment pattern details not available yet.</span>
                 <a href="${assessmentSuggestUrl}" class="fw-semibold text-decoration-none"><i class="fa-solid fa-pen-to-square me-1"></i>Submit corrections</a>
               </div>
             </div>`;

        // Section 2: General Preparation Suggestions
        const frequentTopicsHtml = Array.isArray(d.frequent_topics) && d.frequent_topics.length
          ? `<div class="mb-3">
               <h6 class="fw-bold small text-dark mb-1"><i class="fa-solid fa-tags text-info me-2"></i>Frequent Topics (Aggregated Student Experiences):</h6>
               <div class="d-flex flex-wrap gap-1">${d.frequent_topics.map(t => `<span class="badge bg-light text-dark border">${escapeHtml(t)}</span>`).join(" ")}</div>
             </div>`
          : "";

        const requiredSkillsHtml = Array.isArray(d.required_skills) && d.required_skills.length
          ? `<div class="mb-3">
               <h6 class="fw-bold small text-dark mb-1"><i class="fa-solid fa-code text-info me-2"></i>Recommended Preparation Skills:</h6>
               <div class="d-flex flex-wrap gap-1">${d.required_skills.map(s => `<span class="badge bg-primary-subtle text-primary border border-primary-subtle">${escapeHtml(s)}</span>`).join(" ")}</div>
             </div>`
          : "";

        const prepTipsHtml = d.prep_tips
          ? `<div class="mb-2">
               <h6 class="fw-bold small text-dark mb-1"><i class="fa-solid fa-lightbulb text-warning me-2"></i>Preparation Tips & Strategies:</h6>
               <div class="alert alert-light border small text-dark mb-0">${escapeHtml(d.prep_tips)}</div>
             </div>`
          : "";

        modalBody.innerHTML = `
          <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">
            <h4 class="fw-bold text-primary mb-0">${escapeHtml(data.company)}</h4>
            <div class="d-flex flex-wrap gap-1 align-items-center">
              ${verificationBadgeHtml}
              ${freshnessBadgeHtml}
            </div>
          </div>
          <p class="text-secondary small mb-3">${escapeHtml(d.overview || "")}</p>

          ${outdatedWarningHtml}
          ${sourceStripHtml}

          <!-- Verified Information Card -->
          <div class="card border border-success-subtle rounded-3 mb-3 bg-success-subtle bg-opacity-10 p-3">
            <div class="d-flex align-items-center gap-2 mb-2 pb-2 border-bottom border-success-subtle">
              <span class="badge bg-success text-white"><i class="fa-solid fa-shield-halved me-1"></i>Verified</span>
              <h6 class="fw-bold mb-0 text-success">Confirmed Hiring Criteria & Process</h6>
            </div>
            ${eligibilityHtml}
            ${hiringProcessHtml}
            ${technicalRoundsHtml}
            ${hrRoundsHtml}
            ${assessmentPatternHtml}
          </div>

          <!-- General Preparation Suggestions Card -->
          <div class="card border border-info-subtle rounded-3 mb-2 bg-info-subtle bg-opacity-10 p-3">
            <div class="d-flex align-items-center gap-2 mb-1 pb-2 border-bottom border-info-subtle">
              <span class="badge bg-info text-white"><i class="fa-solid fa-lightbulb me-1"></i>Guidance</span>
              <h6 class="fw-bold mb-0 text-info">General Preparation Suggestions</h6>
            </div>
            <p class="small text-muted fst-italic mb-3" style="font-size: 0.78rem;">
              <i class="fa-solid fa-circle-info me-1"></i>Note: Preparation tips and frequent topics represent aggregated interview experiences and community-guided suggestions; company assessment patterns may evolve per recruitment cycle.
            </p>
            ${frequentTopicsHtml}
            ${requiredSkillsHtml}
            ${prepTipsHtml}
          </div>

          <!-- Download 1-Page Cheat Sheet Action Strip (#433) -->
          <div class="d-flex justify-content-between align-items-center p-3 bg-light rounded-3 border mt-3">
            <div>
              <span class="small fw-bold text-dark d-block"><i class="fa-solid fa-file-pdf text-success me-1"></i>Printable 1-Page Cheat Sheet</span>
              <span class="small text-muted" style="font-size: 0.75rem;">Company overview, interview rounds, frequent topics, and skill gaps formatted for revision on the go.</span>
            </div>
            <a href="/company/${encodeURIComponent(data.company)}/cheat-sheet" class="btn btn-sm btn-success rounded-pill px-3 py-1.5 text-decoration-none">
              <i class="fa-solid fa-download me-1"></i>Download Cheat Sheet
            </a>
          </div>

          <!-- Company Eligibility Calculator (#603) -->
          <div class="card border border-primary-subtle rounded-3 mt-3 p-3 bg-body" id="companyEligibilityCalculatorCard">
            <div class="d-flex justify-content-between align-items-center mb-2 pb-2 border-bottom">
              <h6 class="fw-bold mb-0 text-primary">
                <i class="fa-solid fa-calculator me-1"></i> Eligibility Calculator
              </h6>
              <span class="badge bg-secondary-subtle text-secondary border rounded-pill small">Private Profile</span>
            </div>
            <p class="small text-muted mb-3" style="font-size: 0.8rem;">
              Compare your academic scores against verified requirements. Unknown or unconfirmed rules are marked clearly as uncertain.
            </p>
            <div class="row g-2 mb-3">
              <div class="col-sm-4">
                <label class="form-label small fw-semibold text-secondary mb-1">Your CGPA:</label>
                <input type="number" step="0.01" min="0" max="10" class="form-control form-control-sm" id="calcCgpaInput" placeholder="e.g. 7.5">
              </div>
              <div class="col-sm-4">
                <label class="form-label small fw-semibold text-secondary mb-1">Active Backlogs:</label>
                <input type="number" min="0" max="20" class="form-control form-control-sm" id="calcBacklogsInput" placeholder="e.g. 0">
              </div>
              <div class="col-sm-4">
                <label class="form-label small fw-semibold text-secondary mb-1">Branch / Degree:</label>
                <input type="text" class="form-control form-control-sm" id="calcBranchInput" placeholder="e.g. CSE / IT">
              </div>
            </div>
            <div class="d-flex justify-content-end mb-2">
              <button type="button" class="btn btn-sm btn-primary rounded-pill px-3" id="btnCalculateEligibility">
                <i class="fa-solid fa-arrows-rotate me-1"></i> Check Eligibility
              </button>
            </div>
            <div id="eligibilityResultsContainer" class="d-none mt-2">
              <div class="alert alert-light border rounded-3 p-3 mb-2" id="eligibilityStatusAlert">
                <div class="d-flex justify-content-between align-items-center mb-1">
                  <strong id="eligibilityStatusTitle">Eligibility Status</strong>
                  <span class="badge" id="eligibilityStatusBadge">Eligible</span>
                </div>
                <div id="eligibilityEvaluationsList" class="d-flex flex-column gap-1 small mt-2"></div>
              </div>
            </div>
          </div>
        `;

        // Attach event listener for company eligibility calculator
        const btnCalc = modalBody.querySelector("#btnCalculateEligibility");
        if (btnCalc) {
          btnCalc.addEventListener("click", async () => {
            const cgpaInput = modalBody.querySelector("#calcCgpaInput");
            const backlogsInput = modalBody.querySelector("#calcBacklogsInput");
            const branchInput = modalBody.querySelector("#calcBranchInput");
            const resultsBox = modalBody.querySelector("#eligibilityResultsContainer");
            const badgeEl = modalBody.querySelector("#eligibilityStatusBadge");
            const titleEl = modalBody.querySelector("#eligibilityStatusTitle");
            const listEl = modalBody.querySelector("#eligibilityEvaluationsList");

            const payload = {
              cgpa: cgpaInput && cgpaInput.value ? parseFloat(cgpaInput.value) : null,
              backlogs: backlogsInput && backlogsInput.value !== "" ? parseInt(backlogsInput.value, 10) : null,
              branch: branchInput && branchInput.value ? branchInput.value.trim() : null
            };

            btnCalc.disabled = true;
            try {
              const elResp = await fetch(`/api/company/${encodeURIComponent(company)}/eligibility`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
              });
              const elData = await elResp.json();
              if (elData.success && elData.eligibility) {
                const el = elData.eligibility;
                if (resultsBox) resultsBox.classList.remove("d-none");
                if (titleEl) titleEl.textContent = `${company} Eligibility: ${el.overall_status}`;
                if (badgeEl) {
                  badgeEl.textContent = el.overall_status;
                  badgeEl.className = "badge rounded-pill px-3 py-1 " +
                    (el.overall_status === "Eligible" ? "bg-success" : (el.overall_status === "Not Eligible" ? "bg-danger" : "bg-warning text-dark"));
                }
                if (listEl) {
                  listEl.innerHTML = el.evaluations.map(ev => `
                    <div class="p-2 rounded border bg-white">
                      <div class="d-flex justify-content-between align-items-center">
                        <strong>${escapeHtml(ev.criteria)}</strong>
                        <span class="badge ${ev.status === 'Met' ? 'bg-success-subtle text-success' : (ev.status === 'Unmet' ? 'bg-danger-subtle text-danger' : 'bg-warning-subtle text-warning-emphasis')} border rounded-pill">${escapeHtml(ev.status)}</span>
                      </div>
                      <div class="text-secondary">${escapeHtml(ev.explanation)}</div>
                    </div>
                  `).join("");
                }
              }
            } catch (calcErr) {
              console.error("Eligibility check error", calcErr);
            } finally {
              btnCalc.disabled = false;
            }
          });
        }
      } else {
        modalBody.innerHTML = `<div class="alert alert-warning">No details found for ${company}.</div>`;
      }
    } catch (err) {
      modalBody.innerHTML = '<div class="alert alert-danger">Error loading company details.</div>';
    }
  });
}

/**
 * Handlers for landing page upload forms & progress panel animations
 */
function initFormUpload() {
  const uploadForm = document.getElementById("analysisForm");
  if (!uploadForm) return;

  const fileInput = document.getElementById("resumeInput");
  const uploadArea = document.getElementById("uploadArea");
  const progressOverlay = document.getElementById("progressOverlay");
  const fileFeedbackBadge = document.getElementById("fileFeedbackBadge");
  const fileFeedbackBadgeText = document.getElementById("fileFeedbackBadgeText");
  const uploadTypeErrorAlert = document.getElementById("uploadTypeErrorAlert");
  const uploadTypeErrorMessage = document.getElementById("uploadTypeErrorMessage");
  const btnRemoveFile = document.getElementById("btnRemoveFile");
  const uploadIcon = document.getElementById("uploadIcon");
  const uploadPromptText = document.getElementById("uploadPromptText");
  const uploadSubText = document.getElementById("uploadSubText");

  const previewCard = document.getElementById("resumePreviewCard");
  const previewFileName = document.getElementById("previewFileName");
  const previewFileSize = document.getElementById("previewFileSize");
  const previewFileType = document.getElementById("previewFileType");
  const previewFileIcon = document.getElementById("previewFileIcon");
  const resumeEmptyNotice = document.getElementById("resumeEmptyNotice");
  const btnChangeResumeFile = document.getElementById("btnChangeResumeFile");
  const btnDiscardResumePreview = document.getElementById("btnDiscardResumePreview");
  const fileSelectionAnnouncer = document.getElementById("fileSelectionAnnouncer");

  // Format file size nicely
  const formatFileSize = (bytes) => {
    if (bytes === 0) return "0 Bytes";
    const k = 1024;
    const sizes = ["Bytes", "KB", "MB", "GB"];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + " " + sizes[i];
  };

  // Helper to validate and display feedback for chosen resume file
  const handleSelectedFile = (file) => {
    if (!file) {
      resetUploadArea();
      return;
    }

    const fileName = file.name || "";
    const lowerName = fileName.toLowerCase();
    const isPdf = lowerName.endsWith(".pdf");
    const isDocx = lowerName.endsWith(".docx");

    // Hide any previous error
    if (uploadTypeErrorAlert) {
      uploadTypeErrorAlert.classList.add("d-none");
    }

    if (!isPdf && !isDocx) {
      // Show explicit unsupported error alert
      if (uploadTypeErrorAlert && uploadTypeErrorMessage) {
        uploadTypeErrorMessage.textContent = `Unsupported file type "${fileName.split('.').pop() || 'unknown'}". Only .pdf and .docx resume files are supported.`;
        uploadTypeErrorAlert.classList.remove("d-none");
      }
      if (fileSelectionAnnouncer && uploadTypeErrorMessage) {
        fileSelectionAnnouncer.textContent = `Upload error: ${uploadTypeErrorMessage.textContent}`;
      }
      uploadArea.classList.add("border-danger");
      uploadArea.style.backgroundColor = "#fff8f8";
      // Clear input
      if (fileInput) fileInput.value = "";
      if (fileFeedbackBadge) fileFeedbackBadge.classList.add("d-none");
      if (previewCard) previewCard.classList.add("d-none");
      if (resumeEmptyNotice) resumeEmptyNotice.classList.remove("d-none");
      return false;
    }

    // Check for empty file (0 bytes)
    if (file.size === 0) {
      if (uploadTypeErrorAlert && uploadTypeErrorMessage) {
        uploadTypeErrorMessage.textContent = "The uploaded file is empty. Please upload a valid resume.";
        uploadTypeErrorAlert.classList.remove("d-none");
      }
      if (fileSelectionAnnouncer && uploadTypeErrorMessage) {
        fileSelectionAnnouncer.textContent = `Upload error: ${uploadTypeErrorMessage.textContent}`;
      }
      uploadArea.classList.add("border-danger");
      uploadArea.style.backgroundColor = "#fff8f8";
      if (fileInput) fileInput.value = "";
      if (fileFeedbackBadge) fileFeedbackBadge.classList.add("d-none");
      if (previewCard) previewCard.classList.add("d-none");
      if (resumeEmptyNotice) resumeEmptyNotice.classList.remove("d-none");
      return false;
    }

    // Check for oversized file (> 5 MB)
    const maxUploadBytes = 5 * 1024 * 1024;
    if (file.size > maxUploadBytes) {
      if (uploadTypeErrorAlert && uploadTypeErrorMessage) {
        uploadTypeErrorMessage.textContent = `The uploaded file exceeds the maximum allowed size of 5 MB (${formatFileSize(file.size)}). Please upload a smaller file.`;
        uploadTypeErrorAlert.classList.remove("d-none");
      }
      if (fileSelectionAnnouncer && uploadTypeErrorMessage) {
        fileSelectionAnnouncer.textContent = `Upload error: ${uploadTypeErrorMessage.textContent}`;
      }
      uploadArea.classList.add("border-danger");
      uploadArea.style.backgroundColor = "#fff8f8";
      if (fileInput) fileInput.value = "";
      if (fileFeedbackBadge) fileFeedbackBadge.classList.add("d-none");
      if (previewCard) previewCard.classList.add("d-none");
      if (resumeEmptyNotice) resumeEmptyNotice.classList.remove("d-none");
      return false;
    }

    // Success styling and visual feedback badge
    uploadArea.classList.remove("border-danger");
    uploadArea.style.borderColor = "var(--primary-blue)";
    uploadArea.style.backgroundColor = "var(--secondary-light)";

    const iconClass = isDocx ? "fa-file-word text-primary" : "fa-file-pdf text-danger";
    if (uploadIcon) {
      uploadIcon.className = `fa-solid ${iconClass} upload-icon`;
    }

    if (uploadPromptText) {
      uploadPromptText.innerHTML = `Ready for analysis: <b>${escapeHtml(fileName)}</b>`;
    }

    if (uploadSubText) {
      uploadSubText.textContent = `File size: ${formatFileSize(file.size)}`;
    }

    if (fileFeedbackBadge && fileFeedbackBadgeText) {
      fileFeedbackBadgeText.innerHTML = `<i class="fa-solid ${iconClass} me-1"></i> ${escapeHtml(fileName)} (${formatFileSize(file.size)})`;
      fileFeedbackBadge.classList.remove("d-none");
    }

    if (fileSelectionAnnouncer) {
      fileSelectionAnnouncer.textContent = `Resume file ${fileName} selected successfully (${formatFileSize(file.size)}). Ready for analysis.`;
    }

    // Populate Resume Preview Card (#133)
    if (previewCard) {
      if (previewFileName) previewFileName.textContent = fileName;
      if (previewFileSize) previewFileSize.textContent = formatFileSize(file.size);
      if (previewFileType) previewFileType.textContent = isDocx ? "Word Document (.docx)" : "PDF Document (.pdf)";
      if (previewFileIcon) previewFileIcon.className = `fa-solid ${iconClass}`;
      previewCard.classList.remove("d-none");
    }
    if (resumeEmptyNotice) {
      resumeEmptyNotice.classList.add("d-none");
    }

    return true;
  };

  // Helper to reset upload area to clean default state
  const resetUploadArea = () => {
    if (fileInput) fileInput.value = "";
    if (uploadArea) {
      uploadArea.style.borderColor = "var(--border-color)";
      uploadArea.style.backgroundColor = "#ffffff";
      uploadArea.classList.remove("border-danger", "dragover-active");
    }
    if (uploadIcon) {
      uploadIcon.className = "fa-solid fa-cloud-arrow-up upload-icon";
    }
    if (uploadPromptText) {
      uploadPromptText.textContent = "Drag and drop your resume here, or click to browse";
    }
    if (uploadSubText) {
      uploadSubText.textContent = "Supports .pdf and .docx documents (max 10MB)";
    }
    if (fileFeedbackBadge) {
      fileFeedbackBadge.classList.add("d-none");
    }
    if (uploadTypeErrorAlert) {
      uploadTypeErrorAlert.classList.add("d-none");
    }
    if (previewCard) {
      previewCard.classList.add("d-none");
    }
    if (resumeEmptyNotice) {
      resumeEmptyNotice.classList.remove("d-none");
    }
    if (fileSelectionAnnouncer) {
      fileSelectionAnnouncer.textContent = "Resume file selection cleared.";
    }
  };

  // Highlight upload area on drag events and file change
  if (uploadArea && fileInput) {
    uploadArea.addEventListener("click", (e) => {
      // Don't trigger browse if clicking the remove button
      if (e.target.closest("#btnRemoveFile")) return;
      fileInput.click();
    });

    if (btnRemoveFile) {
      btnRemoveFile.addEventListener("click", (e) => {
        e.stopPropagation();
        resetUploadArea();
      });
    }

    fileInput.addEventListener("change", () => {
      if (fileInput.files.length > 0) {
        handleSelectedFile(fileInput.files[0]);
      } else {
        resetUploadArea();
      }
    });

    if (btnChangeResumeFile) {
      btnChangeResumeFile.addEventListener("click", () => {
        fileInput.click();
      });
    }

    if (btnDiscardResumePreview) {
      btnDiscardResumePreview.addEventListener("click", () => {
        resetUploadArea();
      });
    }

    ["dragenter", "dragover"].forEach(eventName => {
      uploadArea.addEventListener(eventName, (e) => {
        e.preventDefault();
        e.stopPropagation();
        uploadArea.classList.add("dragover-active");
        uploadArea.style.borderColor = "var(--primary-blue)";
        uploadArea.style.backgroundColor = "var(--secondary-light)";
      }, false);
    });

    ["dragleave"].forEach(eventName => {
      uploadArea.addEventListener(eventName, (e) => {
        e.preventDefault();
        e.stopPropagation();
        uploadArea.classList.remove("dragover-active");
        if (fileInput.files.length === 0) {
          uploadArea.style.borderColor = "var(--border-color)";
          uploadArea.style.backgroundColor = "#ffffff";
        }
      }, false);
    });

    uploadArea.addEventListener("drop", (e) => {
      e.preventDefault();
      e.stopPropagation();
      uploadArea.classList.remove("dragover-active");
      const dt = e.dataTransfer;
      const files = dt.files;
      if (files.length > 0) {
        const file = files[0];
        fileInput.files = files;
        handleSelectedFile(file);
      }
    });
  }

  const progressTitle = document.getElementById("progressTitle");
  const progressSubtitle = document.getElementById("progressSubtitle");
  const analysisProgressBar = document.getElementById("analysisProgressBar");
  const progressSpinner = document.getElementById("progressSpinner");
  const progressSuccessIcon = document.getElementById("progressSuccessIcon");
  const progressErrorIcon = document.getElementById("progressErrorIcon");
  const progressErrorAlert = document.getElementById("progressErrorAlert");
  const progressErrorMessage = document.getElementById("progressErrorMessage");
  const progressErrorStepName = document.getElementById("progressErrorStepName");
  const btnCloseProgressError = document.getElementById("btnCloseProgressError");
  const btnRetryAnalysis = document.getElementById("btnRetryAnalysis");
  const btnSubmitAnalysis = document.getElementById("btnSubmitAnalysis");
  const submitBtnSpan = document.getElementById("submitBtnSpan");
  const submitBtnIcon = document.getElementById("submitBtnIcon");
  const btnCancelAnalysis = document.getElementById("btnCancelAnalysis");
  const streamedSectionsContainer = document.getElementById("streamedSectionsContainer");
  const streamedSectionsCounter = document.getElementById("streamedSectionsCounter");
  const streamedSectionsCards = document.getElementById("streamedSectionsCards");
  const btnViewPartialDashboard = document.getElementById("btnViewPartialDashboard");

  let currentTaskId = null;
  let currentAnalysisId = null;
  let cancelUrl = null;
  const receivedSections = new Map();

  let isAnalysisRunning = false;

  function enableSubmitButton() {
    isAnalysisRunning = false;
    if (btnSubmitAnalysis) {
      btnSubmitAnalysis.disabled = false;
      btnSubmitAnalysis.classList.remove("disabled");
      btnSubmitAnalysis.removeAttribute("aria-disabled");
    }
    if (submitBtnSpan) submitBtnSpan.textContent = "Analyze Readiness";
    if (submitBtnIcon) submitBtnIcon.className = "fa-solid fa-wand-magic-sparkles me-2";
  }

  function disableSubmitButton() {
    isAnalysisRunning = true;
    if (btnSubmitAnalysis) {
      btnSubmitAnalysis.disabled = true;
      btnSubmitAnalysis.classList.add("disabled");
      btnSubmitAnalysis.setAttribute("aria-disabled", "true");
    }
    if (submitBtnSpan) submitBtnSpan.textContent = "Analyzing...";
    if (submitBtnIcon) submitBtnIcon.className = "spinner-border spinner-border-sm me-2";
  }

  if (btnCloseProgressError) {
    btnCloseProgressError.addEventListener("click", () => {
      if (progressOverlay) {
        progressOverlay.classList.add("d-none");
        progressOverlay.removeAttribute("data-state");
      }
      if (progressSpinner) progressSpinner.classList.remove("d-none");
      if (progressSuccessIcon) progressSuccessIcon.classList.add("d-none");
      if (progressErrorIcon) progressErrorIcon.classList.add("d-none");
      if (progressErrorAlert) progressErrorAlert.classList.add("d-none");
      enableSubmitButton();
    });
  }

  if (btnRetryAnalysis) {
    btnRetryAnalysis.addEventListener("click", () => {
      if (progressOverlay) progressOverlay.classList.add("d-none");
      if (progressSpinner) progressSpinner.classList.remove("d-none");
      if (progressErrorAlert) progressErrorAlert.classList.add("d-none");
      enableSubmitButton();
      if (uploadForm) {
        uploadForm.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
      }
    });
  }

  // Handle Cancel Button Action (#465, #764)
  if (btnCancelAnalysis) {
    btnCancelAnalysis.addEventListener("click", () => {
      if (!currentTaskId) return;
      btnCancelAnalysis.disabled = true;
      btnCancelAnalysis.classList.add("disabled");
      btnCancelAnalysis.innerHTML = '<span class="spinner-border spinner-border-sm me-1" role="status"></span> Cancelling...';

      const targetCancelUrl = cancelUrl || `/api/analysis/cancel/${currentTaskId}`;
      fetch(targetCancelUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task_id: currentTaskId }),
      })
        .then((res) => res.json())
        .then((data) => {
          if (progressTitle) progressTitle.textContent = "Analysis Cancelled";
          if (progressSubtitle) {
            progressSubtitle.textContent =
              receivedSections.size > 0
                ? `Cancelled by user. ${receivedSections.size} generated section(s) have been kept below.`
                : "Analysis was cancelled. You can adjust your inputs and try again.";
          }
          if (progressSpinner) progressSpinner.classList.add("d-none");
          if (progressErrorIcon) progressErrorIcon.classList.remove("d-none");
          if (btnViewPartialDashboard && currentAnalysisId && receivedSections.size > 0) {
            btnViewPartialDashboard.href = `/dashboard/${currentAnalysisId}`;
            btnViewPartialDashboard.classList.remove("d-none");
          }
          enableSubmitButton();
        })
        .catch((err) => {
          console.warn("Cancel request failed:", err);
          enableSubmitButton();
        });
    });
  }

  // Render streamed section card incrementally as each completes (#764)
  function renderStreamedSection(secName, secData) {
    if (!secName || receivedSections.has(secName)) return;
    receivedSections.set(secName, secData);

    if (streamedSectionsContainer) {
      streamedSectionsContainer.classList.remove("d-none");
    }
    if (streamedSectionsCounter) {
      streamedSectionsCounter.textContent = `${receivedSections.size} ready`;
    }

    if (!streamedSectionsCards) return;

    const card = document.createElement("div");
    card.className = "card border-0 shadow-sm p-3 bg-light rounded-3 text-start mb-2";
    card.id = `streamedCard_${secName}`;

    let title = secName.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
    let badgeHtml = '<span class="badge bg-success-subtle text-success border border-success-subtle rounded-pill small"><i class="fa-solid fa-check me-1"></i> Ready</span>';
    let contentHtml = "";

    if (secName === "resume_analysis") {
      title = "Resume Analysis & ATS";
      const score = secData.ats_score || (secData.ats_breakdown && secData.ats_breakdown.total_score) || 75;
      const strengthsCount = Array.isArray(secData.strengths) ? secData.strengths.length : 0;
      const safeSummary = escapeHtml(secData.summary || secData.overall_feedback || "Analysis completed.");
      contentHtml = `
        <div class="d-flex align-items-center justify-content-between mb-1">
          <span class="small fw-semibold text-dark">ATS Score: <strong>${escapeHtml(score)}/100</strong></span>
          <span class="small text-muted">${strengthsCount} strengths identified</span>
        </div>
        <p class="small text-secondary mb-0 text-truncate" title="${safeSummary}">${safeSummary}</p>
      `;
    } else if (secName === "job_match") {
      title = "Job Description Match";
      const matchPct = secData.match_percentage || 0;
      const matchedCount = Array.isArray(secData.matched_skills) ? secData.matched_skills.length : 0;
      const missingCount = Array.isArray(secData.missing_skills) ? secData.missing_skills.length : 0;
      contentHtml = `
        <div class="d-flex align-items-center justify-content-between mb-1">
          <span class="small fw-semibold text-dark">Role Match: <strong>${matchPct}%</strong></span>
          <span class="small text-muted">${matchedCount} matched, ${missingCount} gaps</span>
        </div>
      `;
    } else if (secName === "skill_gap") {
      title = "Skill Gap Assessment";
      const gapsCount = Array.isArray(secData) ? secData.length : 0;
      contentHtml = `
        <span class="small fw-semibold text-dark">${gapsCount} prioritized skill gaps identified with resources</span>
      `;
    } else if (secName === "learning_roadmap") {
      title = "6-Week Preparation Roadmap";
      const weeksCount = Array.isArray(secData) ? secData.length : 6;
      contentHtml = `
        <span class="small fw-semibold text-dark">${weeksCount}-week structured preparation roadmap with coding tasks</span>
      `;
    } else if (secName === "interview_questions") {
      title = "Company Interview Questions";
      const hrCount = secData.hr ? secData.hr.length : 0;
      const techCount = secData.technical ? secData.technical.length : 0;
      const behCount = secData.behavioral ? secData.behavioral.length : 0;
      contentHtml = `
        <span class="small fw-semibold text-dark">${hrCount + techCount + behCount} customized interview questions (Technical, HR, Behavioral) generated</span>
      `;
    } else {
      contentHtml = `<p class="small text-secondary mb-0">${escapeHtml(typeof secData === "string" ? secData : "Section generated.")}</p>`;
    }

    card.innerHTML = `
      <div class="d-flex align-items-center justify-content-between mb-1">
        <strong class="small text-primary"><i class="fa-solid fa-file-lines me-1"></i> ${escapeHtml(title)}</strong>
        ${badgeHtml}
      </div>
      ${contentHtml}
    `;

    streamedSectionsCards.appendChild(card);
    streamedSectionsCards.scrollTop = streamedSectionsCards.scrollHeight;
  }

  const stepOrder = ["step1", "step2", "step3", "step4", "step5", "step6"];
  const stepNamesMap = {
    "step1": "Reading resume",
    "step2": "Checking format",
    "step3": "Matching job description",
    "step4": "Finding skill gaps",
    "step5": "Building roadmap",
    "step6": "Preparing interview questions"
  };

  function resetProgressPanel() {
    if (streamedSectionsCards) streamedSectionsCards.innerHTML = "";
    if (streamedSectionsContainer) streamedSectionsContainer.classList.add("d-none");
    if (streamedSectionsCounter) streamedSectionsCounter.textContent = "0 ready";
    if (btnViewPartialDashboard) btnViewPartialDashboard.classList.add("d-none");
    if (btnCancelAnalysis) {
      btnCancelAnalysis.disabled = false;
      btnCancelAnalysis.classList.remove("disabled");
      btnCancelAnalysis.innerHTML = '<i class="fa-solid fa-ban me-1"></i> Cancel Analysis';
    }
    receivedSections.clear();

    if (progressOverlay) progressOverlay.removeAttribute("data-state");
    if (progressSpinner) progressSpinner.classList.remove("d-none");
    if (progressSuccessIcon) progressSuccessIcon.classList.add("d-none");
    if (progressErrorIcon) progressErrorIcon.classList.add("d-none");
    if (progressErrorAlert) progressErrorAlert.classList.add("d-none");
    if (progressTitle) progressTitle.textContent = "Coordinating AI Agents";
    if (progressSubtitle) progressSubtitle.textContent = "Orchestrating multi-agent analysis in progress...";
    const progressAnnouncer = document.getElementById("progressLiveAnnouncer");
    const stagesBar = document.getElementById("analysisStagesBar");
    if (window.StagedProgress) {
      window.StagedProgress.updateStageBar(stagesBar, "reading_file", "in_progress");
      if (progressAnnouncer) {
        window.StagedProgress.announceStatus(progressAnnouncer, {
          status: "in_progress",
          stageKey: "reading_file",
          stepName: "Reading resume",
          lastAnnouncementKey: "",
        });
      }
    } else if (progressAnnouncer) {
      progressAnnouncer.setAttribute("aria-live", "polite");
      progressAnnouncer.textContent = "Stage 1 of 4: Reading file. Multi-agent placement analysis started.";
    }
    if (analysisProgressBar) {
      analysisProgressBar.style.width = "5%";
      analysisProgressBar.setAttribute("aria-valuenow", "5");
      analysisProgressBar.className = "progress-bar progress-bar-striped progress-bar-animated bg-primary";
    }

    stepOrder.forEach((stepId, idx) => {
      const el = document.getElementById(stepId);
      if (el) {
        el.className = "progress-step text-muted";
        const ind = el.querySelector(".step-indicator");
        if (ind) {
          ind.textContent = String(idx + 1);
          ind.setAttribute("aria-label", `Step ${idx + 1}: ${stepNamesMap[stepId]} (Pending)`);
        }
      }
    });
  }

  function startPolling(statusUrl, onMilestone, onError) {
    if (!statusUrl) return;
    let pollCount = 0;
    const maxPolls = 120; // 2 minutes max
    const pollInterval = setInterval(async () => {
      pollCount++;
      try {
        const res = await fetch(statusUrl);
        if (!res.ok) throw new Error("Status check failed");
        const statusData = await res.json();

        if (statusData.milestones && statusData.milestones.length > 0) {
          const latest = statusData.milestones[statusData.milestones.length - 1];
          onMilestone(latest);
        }

        if (statusData.status === "completed") {
          clearInterval(pollInterval);
          onMilestone({
            status: "completed",
            step: "completed",
            current_step_name: "Completed",
            completed_steps: statusData.completed_steps || [],
            progress: 100,
            redirect_url: statusData.redirect_url,
            message: "Multi-agent placement analysis complete! Redirecting..."
          });
        } else if (statusData.status === "error") {
          clearInterval(pollInterval);
          const failedStep = statusData.failed_step || statusData.current_step_name;
          onError(statusData.error_message || "Analysis pipeline encountered an error.", failedStep);
        } else if (pollCount >= maxPolls) {
          clearInterval(pollInterval);
          onError("Analysis pipeline timed out. Please try again.");
        }
      } catch (err) {
        if (pollCount >= maxPolls) {
          clearInterval(pollInterval);
          onError("Failed to poll analysis status: " + err.message);
        }
      }
    }, 1000);
  }

  // Multi-Company Matrix Mode Controls
  const batchModeSwitch = document.getElementById("batchModeSwitch");
  const singleCompanyContainer = document.getElementById("singleCompanyContainer");
  const batchCompanyContainer = document.getElementById("batchCompanyContainer");
  const batchSubmitSpan = submitBtnSpan || uploadForm.querySelector("button[type='submit'] span");
  const batchSubmitIcon = submitBtnIcon || uploadForm.querySelector("button[type='submit'] i");

  if (batchModeSwitch) {
    batchModeSwitch.addEventListener("change", () => {
      const isBatch = batchModeSwitch.checked;
      if (isBatch) {
        if (singleCompanyContainer) singleCompanyContainer.classList.add("d-none");
        if (batchCompanyContainer) batchCompanyContainer.classList.remove("d-none");
        if (batchSubmitSpan) batchSubmitSpan.textContent = "Compare Companies & Offer Matrix";
        if (batchSubmitIcon) batchSubmitIcon.className = "fa-solid fa-chart-pie me-2";
      } else {
        if (singleCompanyContainer) singleCompanyContainer.classList.remove("d-none");
        if (batchCompanyContainer) batchCompanyContainer.classList.add("d-none");
        if (batchSubmitSpan) batchSubmitSpan.textContent = "Analyze Readiness";
        if (batchSubmitIcon) batchSubmitIcon.className = "fa-solid fa-wand-magic-sparkles me-2";
      }
    });
  }

  // Pill badge toggles
  const companyPills = document.querySelectorAll(".company-pill-badge");
  companyPills.forEach((pill) => {
    const chk = pill.querySelector(".company-pill-check");
    pill.addEventListener("click", (e) => {
      if (e.target !== chk) {
        chk.checked = !chk.checked;
      }
      if (chk.checked) {
        pill.classList.add("active");
      } else {
        pill.classList.remove("active");
      }
    });
    if (chk && chk.checked) {
      pill.classList.add("active");
    }
  });

  const btnSelectAllBatch = document.getElementById("btnSelectAllBatch");
  if (btnSelectAllBatch) {
    btnSelectAllBatch.addEventListener("click", () => {
      companyPills.forEach((pill, idx) => {
        const chk = pill.querySelector(".company-pill-check");
        if (chk) {
          chk.checked = (idx < 4);
          if (chk.checked) pill.classList.add("active");
          else pill.classList.remove("active");
        }
      });
    });
  }

  const btnClearAllBatch = document.getElementById("btnClearAllBatch");
  if (btnClearAllBatch) {
    btnClearAllBatch.addEventListener("click", () => {
      companyPills.forEach((pill) => {
        const chk = pill.querySelector(".company-pill-check");
        if (chk) {
          chk.checked = false;
          pill.classList.remove("active");
        }
      });
    });
  }

  // -------------------------------------------------------------
  // Handle Clear All option for the Analysis Form
  // -------------------------------------------------------------
  const btnClearForm = document.getElementById("btnClearForm");
  const formResetAlert = document.getElementById("formResetAlert");
  const formResetAlertMessage = document.getElementById("formResetAlertMessage");
  const btnCloseResetAlert = document.getElementById("btnCloseResetAlert");

  if (btnCloseResetAlert && formResetAlert) {
    btnCloseResetAlert.addEventListener("click", () => {
      formResetAlert.classList.add("d-none");
    });
  }

  if (btnClearForm) {
    btnClearForm.addEventListener("click", (e) => {
      // Ensure the button does not accidentally submit the form
      e.preventDefault();
      e.stopPropagation();

      // 1. Clear the pasted resume text
      const resumeTextInput = document.getElementById("resumeTextInput");
      if (resumeTextInput) {
        resumeTextInput.value = "";
      }

      // 2. Remove the currently selected PDF/DOCX file and reset upload dropzone
      resetUploadArea();

      // 3. Clear the job description field
      const jdInput = document.getElementById("jdInput");
      if (jdInput) {
        jdInput.value = "";
      }

      // 4. Reset the selected company to General Placement Preparation
      const companySelect = document.getElementById("companySelect");
      if (companySelect) {
        companySelect.value = "General";
      }

      // Reset candidate profile identifier if present
      const studentIdInput = document.getElementById("studentIdInput");
      if (studentIdInput) {
        studentIdInput.value = "";
      }

      // Reset batch matrix mode switch if active
      if (batchModeSwitch && batchModeSwitch.checked) {
        batchModeSwitch.checked = false;
        batchModeSwitch.dispatchEvent(new Event("change"));
      }

      // Reset review step switch if active
      const reviewStepSwitch = document.getElementById("reviewStepSwitch");
      if (reviewStepSwitch && reviewStepSwitch.checked) {
        reviewStepSwitch.checked = false;
      }

      // Reset privacy consent checkbox if present
      const privacyConsentCheck = document.getElementById("privacyConsentCheck");
      if (privacyConsentCheck) {
        privacyConsentCheck.checked = false;
      }

      // Switch back to the primary Upload PDF / DOCX tab
      const pdfTab = document.getElementById("pdf-tab");
      if (pdfTab) {
        if (window.bootstrap && window.bootstrap.Tab) {
          const tabInstance = window.bootstrap.Tab.getOrCreateInstance(pdfTab);
          tabInstance.show();
        } else {
          pdfTab.click();
        }
      }

      // 5. Display a confirmation message after clearing the form
      if (formResetAlert) {
        if (formResetAlertMessage) {
          formResetAlertMessage.textContent = "Form cleared successfully. All inputs have been reset.";
        }
        formResetAlert.classList.remove("d-none");

        // Scroll confirmation alert into view smoothly if not visible
        formResetAlert.scrollIntoView({ behavior: "smooth", block: "nearest" });

        // Auto-dismiss after 4 seconds
        clearTimeout(window._formResetAlertTimeout);
        window._formResetAlertTimeout = setTimeout(() => {
          formResetAlert.classList.add("d-none");
        }, 4000);
      }
    });
  }

  // Handle direct "Review Extracted Info" button click
  const btnReviewResumeDirect = document.getElementById("btnReviewResumeDirect");
  if (btnReviewResumeDirect) {
    btnReviewResumeDirect.addEventListener("click", () => {
      if (isSubmitting) return;

      const textInput = document.getElementById("resumeTextInput");
      const hasFile = fileInput && fileInput.files && fileInput.files.length > 0;
      const hasText = textInput && textInput.value.trim().length > 0;

  function showInlineFormError(targetEl, message) {
    document.querySelectorAll(".inline-form-validation-error").forEach((el) => el.remove());
    document.querySelectorAll(".is-invalid-section").forEach((el) => el.classList.remove("border-danger", "is-invalid-section"));
    const anchor = targetEl || document.getElementById("uploadArea") || uploadForm;
    if (anchor) {
      anchor.classList.add("border-danger", "is-invalid-section");
      const err = document.createElement("div");
      err.className = "alert alert-danger py-2 px-3 small mt-2 mb-0 inline-form-validation-error";
      err.setAttribute("role", "alert");
      err.textContent = message;
      anchor.insertAdjacentElement("afterend", err);
      anchor.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }

      if (!hasFile && !hasText) {
        showInlineFormError(
          document.getElementById("uploadArea"),
          "Please upload a PDF or DOCX resume, or paste your resume text first to review extracted info."
        );
        return;
      }

      const consentCheck = document.getElementById("privacyConsentCheck");
      if (consentCheck && !consentCheck.checked) {
        showInlineFormError(
          document.getElementById("privacyConsentBox") || consentCheck.closest(".form-check") || consentCheck,
          "Please agree to the privacy notice and consent to data processing before analyzing your resume."
        );
        consentCheck.focus();
        return;
      }

      setActionButtonsProcessing(true);
      const reviewSwitch = document.getElementById("reviewStepSwitch");
      if (reviewSwitch) reviewSwitch.checked = true;
      uploadForm.action = "/resume/review";
      uploadForm.submit();
    });
  }

  // Intercept form submit to launch async pipeline & stream milestones via EventSource
  uploadForm.addEventListener("submit", (e) => {
    e.preventDefault();

    if (isAnalysisRunning) {
      return false;
    }

    const textInput = document.getElementById("resumeTextInput");
    const gdocInput = document.getElementById("googleDocUrlInput");
    const hasFile = fileInput && fileInput.files && fileInput.files.length > 0;
    const hasText = textInput && textInput.value.trim().length > 0;
    const hasGdoc = gdocInput && gdocInput.value.trim().length > 0;

    if (!hasFile && !hasText && !hasGdoc) {
      showInlineFormError(
        document.getElementById("uploadArea"),
        "Please upload a PDF or DOCX resume, paste your resume text, or enter a public Google Docs link first."
      );
      return;
    }

    // Verify required privacy & AI processing consent (#304)
    const consentCheck = document.getElementById("privacyConsentCheck");
    if (consentCheck && !consentCheck.checked) {
      showInlineFormError(
        document.getElementById("privacyConsentBox") || consentCheck.closest(".form-check") || consentCheck,
        "Please agree to the privacy notice and consent to data processing before analyzing your resume."
      );
      consentCheck.focus();
      return;
    }

    // Lock submission state and disable action buttons
    setActionButtonsProcessing(true);

    // Check if user selected the Resume Review & Correction step
    const reviewStepSwitch = document.getElementById("reviewStepSwitch");
    if (reviewStepSwitch && reviewStepSwitch.checked) {
      uploadForm.action = "/resume/review";
      uploadForm.submit();
      return;
    }

    disableSubmitButton();

    // Handle Multi-Company Matrix Mode Submission
    if (batchModeSwitch && batchModeSwitch.checked) {
      const selectedChecks = uploadForm.querySelectorAll(".company-pill-check:checked");
      if (selectedChecks.length === 0) {
        enableSubmitButton();
        alert("Please select at least one company to compare.");
        return;
      }

      resetProgressPanel();
      if (progressOverlay) progressOverlay.classList.remove("d-none");
      if (progressTitle) progressTitle.textContent = "Multi-Company Batch Comparison";
      if (progressSubtitle) progressSubtitle.textContent = "Evaluating candidate profile across selected recruiters in background workers...";
      if (analysisProgressBar) {
        analysisProgressBar.style.width = "40%";
        analysisProgressBar.setAttribute("aria-valuenow", "40");
      }

      const formData = new FormData(uploadForm);
      fetch("/api/analysis/batch-compare", {
        method: "POST",
        body: formData,
        headers: { "X-Requested-With": "XMLHttpRequest" }
      })
        .then(async (response) => {
          const data = await response.json();
          if (!response.ok || !data.success) {
            throw new Error(data.error || "Batch comparison failed.");
          }
          if (progressOverlay) progressOverlay.setAttribute("data-state", "success");
          if (analysisProgressBar) {
            analysisProgressBar.style.width = "100%";
            analysisProgressBar.className = "progress-bar bg-success";
          }
          if (progressSpinner) progressSpinner.classList.add("d-none");
          if (progressSuccessIcon) progressSuccessIcon.classList.remove("d-none");
          if (progressTitle) progressTitle.textContent = "Comparison Complete!";
          if (progressSubtitle) progressSubtitle.textContent = "Redirecting to your Company Comparison Matrix...";
          setTimeout(() => {
            window.location.href = data.redirect_url;
          }, 500);
        })
        .catch((err) => {
          enableSubmitButton();
          showPipelineError(err.message || "An unexpected error occurred during batch comparison.", "Batch Comparison");
        });
      return;
    }

    // Display and reset progress overlay
    resetProgressPanel();
    if (progressOverlay) progressOverlay.classList.remove("d-none");

    let eventSource = null;
    let currentOrderedStageKey = "reading_file";
    let lastAnnouncementKey = "";

    function handleMilestone(milestone) {
      const step = milestone.step;
      const progress = milestone.progress || 0;
      const message = milestone.message || "";
      const status = milestone.status;
      const stepName = milestone.current_step_name || stepNamesMap[step] || step;
      const completedSteps = milestone.completed_steps || [];

      // Check for streaming section completed event (#764)
      if (
        milestone.event === "section_completed" ||
        milestone.step === "section_stream" ||
        milestone.section ||
        (milestone.extra && (milestone.extra.section || milestone.extra.event === "section_completed"))
      ) {
        const secName =
          milestone.section ||
          (milestone.extra && (milestone.extra.section || milestone.extra.section_name));
        const secData =
          milestone.data ||
          milestone.section_data ||
          (milestone.extra && (milestone.extra.data || milestone.extra.section_data));
        if (secName && secData) {
          renderStreamedSection(secName, secData);
        }
      }

      if (status === "cancelled" || step === "cancelled") {
        if (eventSource) {
          eventSource.close();
          eventSource = null;
        }
        if (progressTitle) progressTitle.textContent = "Analysis Cancelled";
        if (progressSubtitle) {
          progressSubtitle.textContent =
            receivedSections.size > 0
              ? `Analysis stopped. ${receivedSections.size} generated section(s) are preserved below.`
              : (milestone.message || "Analysis was cancelled by the user.");
        }
        if (progressSpinner) progressSpinner.classList.add("d-none");
        if (progressErrorIcon) progressErrorIcon.classList.remove("d-none");
        if (btnViewPartialDashboard && currentAnalysisId && receivedSections.size > 0) {
          btnViewPartialDashboard.href = `/dashboard/${currentAnalysisId}`;
          btnViewPartialDashboard.classList.remove("d-none");
        }
        enableSubmitButton();
        return;
      }

      if (analysisProgressBar) {
        analysisProgressBar.style.width = `${progress}%`;
        analysisProgressBar.setAttribute("aria-valuenow", String(progress));
      }

      if (progressSubtitle && message) {
        progressSubtitle.textContent = message;
      }

      // Announce progress to screen readers via aria-live region (#470, #2944)
      const progressAnnouncer = document.getElementById("progressLiveAnnouncer");
      const stagesBar = document.getElementById("analysisStagesBar");
      const sp = window.StagedProgress;
      if (status !== "error" && step !== "error" && status !== "cancelled" && step !== "cancelled") {
        const nextStageKey = sp
          ? sp.resolveStageKey(step, status, milestone.ordered_stage)
          : currentOrderedStageKey;
        currentOrderedStageKey = nextStageKey;
        if (sp) {
          sp.updateStageBar(stagesBar, nextStageKey, status === "completed" ? "completed" : "in_progress");
          lastAnnouncementKey = sp.announceStatus(progressAnnouncer, {
            status: status === "completed" || step === "completed" ? "completed" : "in_progress",
            stageKey: nextStageKey,
            stepName: stepNamesMap[step] || stepName,
            lastAnnouncementKey,
          });
        } else if (progressAnnouncer) {
          progressAnnouncer.textContent =
            status === "completed" || step === "completed"
              ? "Analysis complete! Redirecting to your dashboard..."
              : `Current step: ${stepName} (${progress}%). ${message}`;
        }
      }

      if (step && step.startsWith("step")) {
        const currentIdx = stepOrder.indexOf(step);
        stepOrder.forEach((sId, idx) => {
          const el = document.getElementById(sId);
          if (!el) return;
          const ind = el.querySelector(".step-indicator");
          const sName = stepNamesMap[sId];
          const isCompleted = completedSteps.includes(sName) || (currentIdx > -1 && idx < currentIdx);

          if (isCompleted) {
            el.className = "progress-step completed";
            if (ind) {
              ind.innerHTML = "✓";
              ind.setAttribute("aria-label", `Step ${idx + 1}: ${sName} (Completed)`);
            }
          } else if (idx === currentIdx) {
            el.className = "progress-step active";
            if (ind) {
              ind.textContent = String(idx + 1);
              ind.setAttribute("aria-label", `Step ${idx + 1}: ${sName} (In progress)`);
            }
          } else {
            el.className = "progress-step text-muted";
            if (ind) {
              ind.textContent = String(idx + 1);
              ind.setAttribute("aria-label", `Step ${idx + 1}: ${sName} (Pending)`);
            }
          }
        });
      }

      if (status === "completed" || step === "completed") {
        stepOrder.forEach((sId, idx) => {
          const el = document.getElementById(sId);
          if (el) {
            el.className = "progress-step completed";
            const ind = el.querySelector(".step-indicator");
            if (ind) {
              ind.innerHTML = "✓";
              ind.setAttribute("aria-label", `Step ${idx + 1}: ${stepNamesMap[sId]} (Completed)`);
            }
          }
        });

        if (progressSpinner) progressSpinner.classList.add("d-none");
        if (progressSuccessIcon) progressSuccessIcon.classList.remove("d-none");
        if (progressErrorIcon) progressErrorIcon.classList.add("d-none");

        if (analysisProgressBar) {
          analysisProgressBar.style.width = "100%";
          analysisProgressBar.setAttribute("aria-valuenow", "100");
          analysisProgressBar.className = "progress-bar bg-success";
          analysisProgressBar.classList.remove("progress-bar-animated");
        }
        if (progressTitle) progressTitle.textContent = "Analysis Complete!";
        if (progressSubtitle) progressSubtitle.textContent = "Redirecting to your comprehensive placement dashboard...";

        if (eventSource) {
          eventSource.close();
          eventSource = null;
        }

        const redirectUrl = milestone.redirect_url ||
          (milestone.extra && milestone.extra.redirect_url) ||
          "/";
        setTimeout(() => {
          window.location.href = redirectUrl;
        }, 500);
      } else if (status === "error" || step === "error") {
        if (eventSource) {
          eventSource.close();
          eventSource = null;
        }
        const failedStepName = milestone.failed_step || milestone.current_step_name || stepNamesMap[step];
        const failedStageName = milestone.failed_stage || (
          window.StagedProgress
            ? window.StagedProgress.STAGE_LABELS[
                window.StagedProgress.resolveStageKey(step, "error", milestone.failed_stage_key || currentOrderedStageKey)
              ]
            : undefined
        );
        showPipelineError(milestone.message || "An unexpected error occurred during multi-agent analysis.", failedStepName, step, failedStageName);
      }
    }

    function showPipelineError(errMsg, failedStepName, failedStepKey, explicitFailedStage) {
      enableSubmitButton();
      if (progressSpinner) progressSpinner.classList.add("d-none");
      const stepLabel = failedStepName || "Resume Analysis";
      const sp = window.StagedProgress;
      const stagesBar = document.getElementById("analysisStagesBar");

      const matchedStageKey = sp
        ? (explicitFailedStage ? sp.resolveStageFromLabel(explicitFailedStage) : "") ||
          (failedStepKey && failedStepKey.startsWith("step") ? sp.resolveStageKey(failedStepKey, "error") : "") ||
          sp.resolveStageFromLabel(stepLabel)
        : "";
      const resolvedStageKey = matchedStageKey || currentOrderedStageKey;
      const failedStageLabel = explicitFailedStage || (sp && matchedStageKey ? sp.STAGE_LABELS[matchedStageKey] : "") || stepLabel;

      if (sp) {
        sp.updateStageBar(stagesBar, resolvedStageKey, "failed");
      }

      const formattedErrMsg = sp
        ? sp.formatFailureMessage(failedStageLabel, stepLabel, errMsg)
        : `Failed during stage "${failedStageLabel}": ${errMsg}`;

      const progressAnnouncer = document.getElementById("progressLiveAnnouncer");
      if (sp && progressAnnouncer) {
        lastAnnouncementKey = sp.announceStatus(progressAnnouncer, {
          status: "error",
          stageKey: resolvedStageKey,
          failedStageLabel,
          stepName: stepLabel,
          message: errMsg,
          lastAnnouncementKey,
        });
      } else if (progressAnnouncer) {
        progressAnnouncer.setAttribute("aria-live", "assertive");
        progressAnnouncer.setAttribute("role", "alert");
        progressAnnouncer.textContent = formattedErrMsg;
      }

      // Highlight the failed step in the progress list if identifiable
      if (failedStepKey && stepOrder.includes(failedStepKey)) {
        const el = document.getElementById(failedStepKey);
        if (el) {
          el.className = "progress-step failed text-danger";
          const ind = el.querySelector(".step-indicator");
          if (ind) {
            ind.innerHTML = "✕";
            ind.setAttribute("aria-label", `${stepLabel} (Failed)`);
          }
        }
      } else if (failedStepName) {
        stepOrder.forEach((sId) => {
          if (stepNamesMap[sId] === failedStepName) {
            const el = document.getElementById(sId);
            if (el) {
              el.className = "progress-step failed text-danger";
              const ind = el.querySelector(".step-indicator");
              if (ind) {
                ind.innerHTML = "✕";
                ind.setAttribute("aria-label", `${failedStepName} (Failed)`);
              }
            }
          }
        });
      }

      if (progressErrorStepName) {
        progressErrorStepName.textContent =
          failedStageLabel && failedStageLabel.toLowerCase() !== stepLabel.toLowerCase()
            ? `${failedStageLabel} — ${stepLabel}`
            : failedStageLabel;
      }

      // Errors never discard content that was already shown (#764)
      let displayMsg = formattedErrMsg;
      if (receivedSections.size > 0) {
        displayMsg = `${formattedErrMsg} (${receivedSections.size} section(s) generated before this issue are kept below).`;
        if (progressSubtitle) {
          progressSubtitle.textContent = `Interrupted, but ${receivedSections.size} completed section(s) are preserved below.`;
        }
        if (btnViewPartialDashboard && currentAnalysisId) {
          btnViewPartialDashboard.href = `/dashboard/${currentAnalysisId}`;
          btnViewPartialDashboard.classList.remove("d-none");
        }
      }

      if (progressErrorAlert && progressErrorMessage) {
        progressErrorMessage.textContent = displayMsg;
        progressErrorAlert.classList.remove("d-none");
      } else {
        alert(`Failed at ${stepLabel}: ${displayMsg}`);
        if (progressOverlay) progressOverlay.classList.add("d-none");
      }
      setActionButtonsProcessing(false);
    }

    const formData = new FormData(uploadForm);

    fetch("/analyze?async=true", {
      method: "POST",
      headers: {
        "Accept": "application/json",
        "X-Requested-With": "XMLHttpRequest"
      },
      body: formData
    })
      .then(async (response) => {
        const data = await response.json();
        const jobId = data.job_id || data.task_id;
        currentTaskId = jobId;
        currentAnalysisId = data.analysis_id;
        cancelUrl = data.cancel_url || `/api/analysis/cancel/${jobId}`;

        if (!response.ok || !data.success) {
          throw new Error(data.error || "Failed to initiate background analysis.");
        }

        if (data.cached && data.redirect_url) {
          if (progressOverlay) progressOverlay.setAttribute("data-state", "success");
          if (analysisProgressBar) {
            analysisProgressBar.style.width = "100%";
            analysisProgressBar.className = "progress-bar bg-success";
          }
          if (progressSpinner) progressSpinner.classList.add("d-none");
          if (progressSuccessIcon) progressSuccessIcon.classList.remove("d-none");
          if (progressTitle) progressTitle.textContent = "Analysis Complete!";
          if (progressSubtitle) progressSubtitle.textContent = "Redirecting to your dashboard...";
          setTimeout(() => {
            window.location.href = data.redirect_url;
          }, 400);
          return;
        }

        const statusUrl = data.status_url || `/api/analysis/status/${encodeURIComponent(jobId)}`;
        startPolling(statusUrl, handleMilestone, showPipelineError);
      })
      .catch((err) => {
        console.error("Async analysis dispatch failed:", err);
        enableSubmitButton();
        showPipelineError(err.message || "Could not start analysis. Please check your network and retry.", "Dispatch");
      });
  });
}

/**
 * Renders the circular SVG progress dials
 */
function initCircularProgress() {
  const circles = document.querySelectorAll(".circular-fill-ring");
  circles.forEach(circle => {
    const score = circle.getAttribute("data-score");
    if (score) {
      const radius = circle.r.baseVal.value;
      const circumference = 2 * Math.PI * radius;
      const offset = circumference - (score / 100) * circumference;

      // Animate circular transition
      setTimeout(() => {
        circle.style.strokeDasharray = `${circumference} ${circumference}`;
        circle.style.strokeDashoffset = offset;
      }, 300);
    }
  });
}

/**
 * Manages the live interactive mock interview simulation
 */
/**
 * Manages the live interactive mock interview simulation with Voice-Enabled AI Interviewer:
 * - Real-time Web Speech API recognition (Speech-to-Text) with continuous interim transcription
 * - Audio visualizer wave animation and recording timer
 * - Pre-submission editable transcript review
 * - Speech Synthesis (Text-to-Speech) for interviewer questions with auto-speak toggle
 * - Dynamic verbal indicators evaluation (Verbal clarity, filler words, STAR method)
 */
function initMockInterview() {
  const chatForm = document.getElementById("chatForm");
  if (!chatForm) {
    if (document.getElementById("btnResetSession") || document.getElementById("inlineStrengthsWeaknessesCard")) {
      clearAllInterviewDrafts();
    }
    return;
  }

  const analysisId = chatForm.getAttribute("data-analysis-id") || "";
  const sessionId = chatForm.getAttribute("data-session-id") || analysisId;

  const chatContainer = document.getElementById("chatContainer");
  const answerInput = document.getElementById("answerInput");
  const submitBtn = chatForm.querySelector("button[type='submit']");
  const evaluationPanel = document.getElementById("evaluationPanel");
  const btnMic = document.getElementById("btnMic");
  const voiceRecordingPanel = document.getElementById("voiceRecordingPanel");
  const btnStopVoice = document.getElementById("btnStopVoice");
  const btnClearTranscript = document.getElementById("btnClearTranscript");
  const btnAppendTranscript = document.getElementById("btnAppendTranscript");
  const liveInterimText = document.getElementById("liveInterimText");
  const recordingStatusText = document.getElementById("recordingStatusText");
  const voiceWaveform = document.getElementById("voiceWaveform");
  const speechTimerBadge = document.getElementById("speechTimerBadge");
  const transcriptWordCount = document.getElementById("transcriptWordCount");
  const toggleAutoTTS = document.getElementById("toggleAutoTTS");

  // Voice Mock Interview Elements (#758)
  const unsupportedBrowserNotice = document.getElementById("unsupportedBrowserNotice");
  const micDeniedNotice = document.getElementById("micDeniedNotice");
  const btnDismissMicNotice = document.getElementById("btnDismissMicNotice");
  const voiceLiveWpm = document.getElementById("voiceLiveWpm");
  const voiceLiveFillers = document.getElementById("voiceLiveFillers");
  const voiceLiveFillersBreakdown = document.getElementById("voiceLiveFillersBreakdown");
  const voiceLivePauses = document.getElementById("voiceLivePauses");
  const voiceSimpleTipsText = document.getElementById("voiceSimpleTipsText");

  // Pause and Resume Elements (#265)
  const btnPauseResumeSession = document.getElementById("btnPauseResumeSession");
  const btnPauseResumeLabel = document.getElementById("btnPauseResumeLabel");
  const sessionStatusBadge = document.getElementById("sessionStatusBadge");
  const sessionStatusText = document.getElementById("sessionStatusText");

  // Video Coach & Composure Telemetry Elements
  const btnToggleVideoCoach = document.getElementById("btnToggleVideoCoach");
  const videoCoachPanel = document.getElementById("videoCoachPanel");
  const btnStopCamera = document.getElementById("btnStopCamera");
  const candidateVideoFeed = document.getElementById("candidateVideoFeed");
  const videoAnalysisCanvas = document.getElementById("videoAnalysisCanvas");
  const cameraStatusText = document.getElementById("cameraStatusText");
  const telemetryEyeScore = document.getElementById("telemetryEyeScore");
  const telemetryEyeStatus = document.getElementById("telemetryEyeStatus");
  const telemetryComposureScore = document.getElementById("telemetryComposureScore");
  const telemetryComposureStatus = document.getElementById("telemetryComposureStatus");
  const telemetryCadenceWpm = document.getElementById("telemetryCadenceWpm");
  const telemetryCadenceStatus = document.getElementById("telemetryCadenceStatus");
  const telemetryFillerCount = document.getElementById("telemetryFillerCount");
  const telemetryFillerList = document.getElementById("telemetryFillerList");

  // State trackers
  let recognition = null;
  let isRecording = false;
  let speechTimerInterval = null;
  let speechSeconds = 0;
  let activeUtteranceBtn = null;

  // Video Coach & Composure States
  let videoStream = null;
  let videoAnalysisInterval = null;
  let eyeCenteredFrames = 0;
  let totalVideoFrames = 0;
  let prevFramePixels = null;
  let composureHistory = [];
  let answerTypingStartTime = null;
  let lastMeasuredWpm = 130;
  let lastMeasuredFillerCount = 0;

  // Timed Answer Mode Elements & State (#431)
  const toggleTimedMode = document.getElementById("toggleTimedMode");
  const timedModeConfigDropdown = document.getElementById("timedModeConfigDropdown");
  const btnTimedConfig = document.getElementById("btnTimedConfig");
  const timedConfigLabel = document.getElementById("timedConfigLabel");
  const selectTechTimeLimit = document.getElementById("selectTechTimeLimit");
  const selectBehavTimeLimit = document.getElementById("selectBehavTimeLimit");
  const selectHrTimeLimit = document.getElementById("selectHrTimeLimit");
  const interviewTimerBar = document.getElementById("interviewTimerBar");
  const timerCountdownBadge = document.getElementById("timerCountdownBadge");
  const timerCountdownText = document.getElementById("timerCountdownText");
  const timerAllocatedText = document.getElementById("timerAllocatedText");
  const timerProgressBar = document.getElementById("timerProgressBar");
  const timerStatusNotice = document.getElementById("timerStatusNotice");
  const interviewTimerAnnouncer = document.getElementById("interviewTimerAnnouncer");

  let isTimedMode = false;
  let timerInterval = null;
  let allocatedSeconds = 120;
  let remainingSeconds = 120;
  let questionStartTime = Date.now();
  let hasAutoSubmitted = false;
  let isTimerPaused = false;

  const timeLimits = {
    technical: parseInt(localStorage.getItem("mock_interview_limit_tech") || "120", 10),
    behavioral: parseInt(localStorage.getItem("mock_interview_limit_behav") || "180", 10),
    hr: parseInt(localStorage.getItem("mock_interview_limit_hr") || "120", 10),
    default: 120,
  };

  if (selectTechTimeLimit) selectTechTimeLimit.value = String(timeLimits.technical);
  if (selectBehavTimeLimit) selectBehavTimeLimit.value = String(timeLimits.behavioral);
  if (selectHrTimeLimit) selectHrTimeLimit.value = String(timeLimits.hr);

  function updateTimedConfigLabel() {
    if (!timedConfigLabel) return;
    const tMin = (timeLimits.technical / 60).toFixed(timeLimits.technical % 60 ? 1 : 0);
    const bMin = (timeLimits.behavioral / 60).toFixed(timeLimits.behavioral % 60 ? 1 : 0);
    timedConfigLabel.textContent = `${tMin}m Tech / ${bMin}m Behav`;
  }
  updateTimedConfigLabel();

  function formatCountdownTime(totalSecs) {
    const s = Math.max(0, Math.floor(totalSecs));
    const mins = Math.floor(s / 60);
    const secs = s % 60;
    return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }

  function getQuestionTimeLimit(qType) {
    const t = (qType || "").toLowerCase();
    if (t.includes("behav")) return timeLimits.behavioral;
    if (t.includes("tech")) return timeLimits.technical;
    if (t.includes("hr")) return timeLimits.hr;
    return timeLimits.default;
  }

  function announceTimerWarning(message) {
    if (!interviewTimerAnnouncer) return;
    interviewTimerAnnouncer.textContent = "";
    setTimeout(() => {
      interviewTimerAnnouncer.textContent = message;
    }, 50);
  }

  function stopQuestionTimer() {
    if (timerInterval) {
      clearInterval(timerInterval);
      timerInterval = null;
    }
  }

  function startQuestionTimer(qType) {
    stopQuestionTimer();
    if (!isTimedMode || !interviewTimerBar) {
      if (interviewTimerBar) interviewTimerBar.classList.add("d-none");
      return;
    }

    allocatedSeconds = getQuestionTimeLimit(qType);
    remainingSeconds = allocatedSeconds;
    questionStartTime = Date.now();
    hasAutoSubmitted = false;
    isTimerPaused = false;

    interviewTimerBar.classList.remove("d-none");
    if (timerAllocatedText) timerAllocatedText.textContent = `Allocated: ${formatCountdownTime(allocatedSeconds)}`;
    if (timerCountdownText) timerCountdownText.textContent = formatCountdownTime(remainingSeconds);

    if (timerCountdownBadge) {
      timerCountdownBadge.className = "badge bg-primary-subtle text-primary border border-primary-subtle rounded-pill px-3 py-2 font-monospace fs-6 fw-bold";
    }
    if (timerProgressBar) {
      timerProgressBar.className = "progress-bar bg-primary";
      timerProgressBar.style.width = "100%";
      timerProgressBar.setAttribute("aria-valuenow", "100");
    }
    if (timerStatusNotice) {
      timerStatusNotice.innerHTML = '<i class="fa-solid fa-hourglass-half text-primary me-1"></i> Timed Mode Active';
    }
    if (answerInput) {
      answerInput.classList.remove("border-danger");
    }

    timerInterval = setInterval(() => {
      if (isTimerPaused) return;

      remainingSeconds--;
      if (timerCountdownText) timerCountdownText.textContent = formatCountdownTime(remainingSeconds);

      const percent = Math.max(0, Math.round((remainingSeconds / allocatedSeconds) * 100));
      if (timerProgressBar) {
        timerProgressBar.style.width = `${percent}%`;
        timerProgressBar.setAttribute("aria-valuenow", String(percent));
      }

      // In the last 15 seconds: color change to warning/danger (#431)
      if (remainingSeconds <= 15 && remainingSeconds > 0) {
        if (timerCountdownBadge && !timerCountdownBadge.classList.contains("bg-danger")) {
          timerCountdownBadge.className = "badge bg-danger text-white border border-danger rounded-pill px-3 py-2 font-monospace fs-6 fw-bold shadow-sm";
        }
        if (timerProgressBar && !timerProgressBar.classList.contains("bg-danger")) {
          timerProgressBar.className = "progress-bar bg-danger progress-bar-striped progress-bar-animated";
        }
        if (timerStatusNotice) {
          timerStatusNotice.innerHTML = `<i class="fa-solid fa-triangle-exclamation text-danger me-1"></i> ${remainingSeconds}s remaining! Auto-submitting soon...`;
        }
        if (answerInput) {
          answerInput.classList.add("border-danger");
        }

        // Accessible time warnings (#431)
        if (remainingSeconds === 15) {
          announceTimerWarning("15 seconds remaining. Your response will auto-submit when the countdown reaches zero.");
        } else if (remainingSeconds === 5) {
          announceTimerWarning("5 seconds remaining.");
        }
      }

      // Time runs out: auto-submit what has been typed (#431)
      if (remainingSeconds <= 0) {
        stopQuestionTimer();
        if (timerCountdownText) timerCountdownText.textContent = "00:00";
        if (timerProgressBar) timerProgressBar.style.width = "0%";
        if (timerStatusNotice) {
          timerStatusNotice.innerHTML = '<i class="fa-solid fa-stopwatch text-danger me-1"></i> Time\'s up! Auto-submitting response...';
        }
        announceTimerWarning("Time expired! Auto-submitting your response.");

        if (!hasAutoSubmitted) {
          hasAutoSubmitted = true;
          autoSubmitAnswer();
        }
      }
    }, 1000);
  }

  function autoSubmitAnswer() {
    if (!chatForm) return;
    const sessionPaused = sessionStatusText?.innerText?.trim().toLowerCase() === "paused";
    if (sessionPaused) return;

    if (answerInput && !answerInput.value.trim()) {
      answerInput.value = "(Time expired - auto-submitted)";
    }
    chatForm.requestSubmit();
  }

  // Initialize Timed Mode from saved setting (default is OFF - untimed) (#431)
  const savedTimed = localStorage.getItem("mock_interview_timed_mode") === "true";
  if (toggleTimedMode) {
    toggleTimedMode.checked = savedTimed;
    isTimedMode = savedTimed;
    if (timedModeConfigDropdown) {
      if (isTimedMode) timedModeConfigDropdown.classList.remove("d-none");
      else timedModeConfigDropdown.classList.add("d-none");
    }

    toggleTimedMode.addEventListener("change", () => {
      isTimedMode = toggleTimedMode.checked;
      localStorage.setItem("mock_interview_timed_mode", isTimedMode ? "true" : "false");
      if (timedModeConfigDropdown) {
        if (isTimedMode) timedModeConfigDropdown.classList.remove("d-none");
        else timedModeConfigDropdown.classList.add("d-none");
      }

      const activeQType = chatForm.getAttribute("data-question-type") || "Technical";
      if (isTimedMode) {
        startQuestionTimer(activeQType);
        if (typeof showToast === "function") {
          showToast(`Timed Mode enabled: ${formatCountdownTime(getQuestionTimeLimit(activeQType))} limit for this question.`);
        }
      } else {
        stopQuestionTimer();
        if (interviewTimerBar) interviewTimerBar.classList.add("d-none");
        if (answerInput) answerInput.classList.remove("border-danger");
        if (typeof showToast === "function") {
          showToast("Timed Mode disabled. Untimed practice active.");
        }
      }
    });
  }

  if (selectTechTimeLimit) {
    selectTechTimeLimit.addEventListener("change", () => {
      timeLimits.technical = parseInt(selectTechTimeLimit.value, 10);
      localStorage.setItem("mock_interview_limit_tech", String(timeLimits.technical));
      updateTimedConfigLabel();
      const activeQType = chatForm.getAttribute("data-question-type") || "Technical";
      if (isTimedMode && activeQType.toLowerCase().includes("tech")) {
        startQuestionTimer(activeQType);
      }
    });
  }
  if (selectBehavTimeLimit) {
    selectBehavTimeLimit.addEventListener("change", () => {
      timeLimits.behavioral = parseInt(selectBehavTimeLimit.value, 10);
      localStorage.setItem("mock_interview_limit_behav", String(timeLimits.behavioral));
      updateTimedConfigLabel();
      const activeQType = chatForm.getAttribute("data-question-type") || "Technical";
      if (isTimedMode && activeQType.toLowerCase().includes("behav")) {
        startQuestionTimer(activeQType);
      }
    });
  }
  if (selectHrTimeLimit) {
    selectHrTimeLimit.addEventListener("change", () => {
      timeLimits.hr = parseInt(selectHrTimeLimit.value, 10);
      localStorage.setItem("mock_interview_limit_hr", String(timeLimits.hr));
      updateTimedConfigLabel();
      const activeQType = chatForm.getAttribute("data-question-type") || "Technical";
      if (isTimedMode && activeQType.toLowerCase().includes("hr")) {
        startQuestionTimer(activeQType);
      }
    });
  }

  // Start question timer on initial load if timed mode is enabled
  const initialQType = chatForm.getAttribute("data-question-type") || "Technical";
  if (isTimedMode) {
    startQuestionTimer(initialQType);
  }

  // -------------------------------------------------------------
  // Web MediaStream Video Coach & Non-Verbal Composure Analyzer
  // -------------------------------------------------------------
  async function startVideoCoach() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      alert("Camera access via MediaStream API is not supported in this browser environment.");
      return;
    }
    try {
      if (cameraStatusText) cameraStatusText.textContent = "Requesting camera permission...";
      videoStream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 320 }, height: { ideal: 240 }, facingMode: "user" },
        audio: false,
      });

      if (candidateVideoFeed) {
        candidateVideoFeed.srcObject = videoStream;
        candidateVideoFeed.play().catch(() => { });
      }
      if (videoCoachPanel) videoCoachPanel.classList.remove("d-none");
      if (cameraStatusText) cameraStatusText.textContent = "Live camera active (Tracking non-verbal composure)";
      if (btnToggleVideoCoach) {
        btnToggleVideoCoach.classList.remove("btn-outline-secondary");
        btnToggleVideoCoach.classList.add("btn-primary");
      }

      eyeCenteredFrames = 0;
      totalVideoFrames = 0;
      prevFramePixels = null;
      composureHistory = [];

      startVideoAnalysisLoop();
    } catch (err) {
      console.error("Camera access error:", err);
      if (cameraStatusText) cameraStatusText.textContent = "Camera access denied or unavailable";
      alert("Could not access camera for non-verbal posture analysis. Please grant camera permission in your browser.");
    }
  }

  function stopVideoCoach() {
    if (videoAnalysisInterval) {
      clearInterval(videoAnalysisInterval);
      videoAnalysisInterval = null;
    }
    if (videoStream) {
      videoStream.getTracks().forEach((track) => track.stop());
      videoStream = null;
    }
    if (candidateVideoFeed) {
      candidateVideoFeed.srcObject = null;
    }
    if (videoCoachPanel) videoCoachPanel.classList.add("d-none");
    if (btnToggleVideoCoach) {
      btnToggleVideoCoach.classList.remove("btn-primary");
      btnToggleVideoCoach.classList.add("btn-outline-secondary");
    }
    if (cameraStatusText) cameraStatusText.textContent = "Camera standby";
  }

  function startVideoAnalysisLoop() {
    if (videoAnalysisInterval) clearInterval(videoAnalysisInterval);
    const ctx = videoAnalysisCanvas ? videoAnalysisCanvas.getContext("2d", { willReadFrequently: true }) : null;

    videoAnalysisInterval = setInterval(() => {
      if (!candidateVideoFeed || candidateVideoFeed.readyState < 2 || !ctx) return;

      totalVideoFrames++;
      ctx.drawImage(candidateVideoFeed, 0, 0, 160, 120);
      const frame = ctx.getImageData(0, 0, 160, 120);
      const data = frame.data;

      // 1. Center quadrant eye-contact presence estimation
      let centerLuminance = 0;
      let centerCount = 0;
      for (let y = 20; y < 85; y += 4) {
        for (let x = 40; x < 120; x += 4) {
          const idx = (y * 160 + x) * 4;
          centerLuminance += 0.299 * data[idx] + 0.587 * data[idx + 1] + 0.114 * data[idx + 2];
          centerCount++;
        }
      }
      const avgCenter = centerCount > 0 ? centerLuminance / centerCount : 128;
      const isCentered = avgCenter > 25 && avgCenter < 235;
      if (isCentered) eyeCenteredFrames++;

      const eyeScore = Math.min(100, Math.max(35, Math.round((eyeCenteredFrames / totalVideoFrames) * 100)));
      if (telemetryEyeScore) telemetryEyeScore.textContent = `${eyeScore}%`;
      if (telemetryEyeStatus) {
        if (eyeScore >= 75) {
          telemetryEyeStatus.textContent = "Good Center Focus";
          telemetryEyeStatus.className = "text-success fw-semibold";
        } else if (eyeScore >= 50) {
          telemetryEyeStatus.textContent = "Intermittent";
          telemetryEyeStatus.className = "text-warning fw-semibold";
        } else {
          telemetryEyeStatus.textContent = "Looking Away";
          telemetryEyeStatus.className = "text-danger fw-semibold";
        }
      }

      // 2. Motion velocity delta for Composure estimation
      if (prevFramePixels) {
        let diffSum = 0;
        const sampleCount = data.length / 16;
        for (let i = 0; i < data.length; i += 16) {
          diffSum += Math.abs(data[i] - prevFramePixels[i]);
        }
        const avgDelta = diffSum / sampleCount;
        let frameComposure = 90;
        if (avgDelta < 15) {
          frameComposure = 90 - Math.round(avgDelta);
        } else {
          frameComposure = Math.max(40, 80 - Math.round((avgDelta - 15) * 2));
        }
        composureHistory.push(frameComposure);
        if (composureHistory.length > 25) composureHistory.shift();

        const avgComposure = Math.round(composureHistory.reduce((a, b) => a + b, 0) / composureHistory.length);
        if (telemetryComposureScore) telemetryComposureScore.textContent = `${avgComposure}%`;
        if (telemetryComposureStatus) {
          if (avgComposure >= 75) {
            telemetryComposureStatus.textContent = "Calm & Steady";
            telemetryComposureStatus.className = "text-primary fw-semibold";
          } else if (avgComposure >= 55) {
            telemetryComposureStatus.textContent = "Mild Movement";
            telemetryComposureStatus.className = "text-warning fw-semibold";
          } else {
            telemetryComposureStatus.textContent = "Restless Motion";
            telemetryComposureStatus.className = "text-danger fw-semibold";
          }
        }
      }
      prevFramePixels = new Uint8Array(data);
    }, 400);
  }

  if (btnToggleVideoCoach) {
    btnToggleVideoCoach.addEventListener("click", () => {
      if (videoStream) {
        stopVideoCoach();
      } else {
        startVideoCoach();
      }
    });
  }

  if (btnStopCamera) {
    btnStopCamera.addEventListener("click", () => {
      stopVideoCoach();
    });
  }

  // Live Speech Cadence & Verbal Filler Analyzer
  const FILLER_WORDS_REGEX = /\b(um+|uh+|like|you know|actually|basically|literally|sort of|kind of|i mean|so yeah)\b/gi;

  function updateLiveSpeechTelemetry(text) {
    if (!text) {
      if (telemetryCadenceWpm) telemetryCadenceWpm.textContent = "-- WPM";
      if (telemetryFillerCount) telemetryFillerCount.textContent = "0";
      return;
    }
    const words = text.split(/\s+/).filter(Boolean);
    const wordCount = words.length;

    if (!answerTypingStartTime && wordCount > 0) {
      answerTypingStartTime = Date.now();
    }

    if (answerTypingStartTime && wordCount >= 3) {
      const elapsedMinutes = (Date.now() - answerTypingStartTime) / 60000;
      const wpm = elapsedMinutes > 0.04 ? Math.round(wordCount / elapsedMinutes) : 130;
      lastMeasuredWpm = wpm;
      if (telemetryCadenceWpm) telemetryCadenceWpm.textContent = `${wpm} WPM`;
      if (telemetryCadenceStatus) {
        if (wpm >= 110 && wpm <= 165) {
          telemetryCadenceStatus.textContent = "Optimal Pacing";
          telemetryCadenceStatus.className = "text-success fw-semibold";
        } else if (wpm > 165) {
          telemetryCadenceStatus.textContent = "Too Fast";
          telemetryCadenceStatus.className = "text-warning fw-semibold";
        } else {
          telemetryCadenceStatus.textContent = "Slow Delivery";
          telemetryCadenceStatus.className = "text-secondary fw-semibold";
        }
      }
    }

    const fillerMatches = text.match(FILLER_WORDS_REGEX) || [];
    lastMeasuredFillerCount = fillerMatches.length;
    if (telemetryFillerCount) telemetryFillerCount.textContent = String(fillerMatches.length);
    if (telemetryFillerList) {
      if (fillerMatches.length > 0) {
        const unique = Array.from(new Set(fillerMatches.map((f) => f.toLowerCase())));
        telemetryFillerList.textContent = unique.slice(0, 3).join(", ");
        telemetryFillerList.className = "text-warning fw-semibold text-truncate";
      } else {
        telemetryFillerList.textContent = "Clean speech";
        telemetryFillerList.className = "text-success";
      }
    }
  }

  // -------------------------------------------------------------
  // 1. Text-to-Speech (TTS) Speech Synthesis Integration
  // -------------------------------------------------------------
  const isSpeechSynthesisSupported = "speechSynthesis" in window;

  // Restore Auto-Speak toggle preference from localStorage
  if (toggleAutoTTS) {
    const savedAutoTTS = localStorage.getItem("ai_interview_auto_tts");
    if (savedAutoTTS !== null) {
      toggleAutoTTS.checked = savedAutoTTS === "true";
    }
    toggleAutoTTS.addEventListener("change", () => {
      localStorage.setItem("ai_interview_auto_tts", toggleAutoTTS.checked);
      if (!toggleAutoTTS.checked && isSpeechSynthesisSupported) {
        window.speechSynthesis.cancel();
        resetSpeakingButtons();
      }
    });
  }

  function resetSpeakingButtons() {
    document.querySelectorAll(".btn-tts.speaking").forEach((btn) => {
      btn.classList.remove("speaking");
      btn.innerHTML = '<i class="fa-solid fa-volume-high me-1"></i> Listen';
    });
    activeUtteranceBtn = null;
  }

  function speakQuestionText(text, btnElement = null) {
    if (!isSpeechSynthesisSupported || !text) return;

    // Toggle stop if already speaking this button
    if (btnElement && btnElement.classList.contains("speaking")) {
      window.speechSynthesis.cancel();
      resetSpeakingButtons();
      return;
    }

    window.speechSynthesis.cancel();
    resetSpeakingButtons();

    // Clean plain text without markdown or HTML tags
    const cleanText = text.replace(/<[^>]*>?/gm, "").replace(/\[\s*Question[^\]]+\]/gi, "").trim();
    if (!cleanText) return;

    const utterance = new SpeechSynthesisUtterance(cleanText);
    utterance.rate = 0.95;
    utterance.pitch = 1.0;

    // Choose preferred English voice if available
    const voices = window.speechSynthesis.getVoices();
    const englishVoice = voices.find((v) => v.lang.startsWith("en") && (v.name.includes("Google") || v.name.includes("Natural") || v.name.includes("Online")));
    if (englishVoice) {
      utterance.voice = englishVoice;
    }

    if (btnElement) {
      activeUtteranceBtn = btnElement;
      btnElement.classList.add("speaking");
      btnElement.innerHTML = '<i class="fa-solid fa-volume-xmark me-1"></i> Stop';
    }

    utterance.onend = () => {
      resetSpeakingButtons();
    };

    utterance.onerror = () => {
      resetSpeakingButtons();
    };

    window.speechSynthesis.speak(utterance);
  }

  // Delegated click listener for all TTS and Try-Again retry buttons (initial & dynamically added)
  if (chatContainer) {
    chatContainer.addEventListener("click", (e) => {
      const ttsBtn = e.target.closest(".btn-tts");
      if (ttsBtn) {
        e.preventDefault();
        const textToSpeak = ttsBtn.getAttribute("data-tts") || ttsBtn.closest(".chat-bubble-agent")?.innerText || "";
        speakQuestionText(textToSpeak, ttsBtn);
        return;
      }

      // Try-Again Retry Loop Action (#467)
      const tryBtn = e.target.closest(".btn-try-again");
      if (tryBtn) {
        e.preventDefault();
        const qIndex = tryBtn.getAttribute("data-question-index");
        const retriesLeft = parseInt(tryBtn.getAttribute("data-retries-left") || "2", 10);
        if (retriesLeft <= 0) return;

        // Remember previous active question index before entering retry mode
        if (!chatForm.getAttribute("data-previous-active-index")) {
          chatForm.setAttribute("data-previous-active-index", chatForm.getAttribute("data-question-index") || "0");
        }

        // Set retry state on the form
        chatForm.setAttribute("data-is-retry", "true");
        chatForm.setAttribute("data-question-index", qIndex);

        // Display retry banner above the input area
        let retryBanner = document.getElementById("retryAlertBanner");
        if (!retryBanner) {
          retryBanner = document.createElement("div");
          retryBanner.id = "retryAlertBanner";
          retryBanner.className = "alert alert-info py-2 px-3 mb-2 d-flex justify-content-between align-items-center rounded-3 shadow-xs";
          chatForm.insertBefore(retryBanner, chatForm.firstChild);
        }
        retryBanner.innerHTML = `
          <div class="small">
            <i class="fa-solid fa-rotate-left text-primary me-1"></i>
            <strong>Retrying Question ${parseInt(qIndex, 10) + 1}</strong>: Refine your response using the feedback above (${retriesLeft} ${retriesLeft === 1 ? 'retry' : 'retries'} remaining).
          </div>
          <button type="button" class="btn-close btn-sm" id="btnCancelRetry" aria-label="Cancel retry"></button>
        `;

        const cancelBtn = retryBanner.querySelector("#btnCancelRetry");
        if (cancelBtn) {
          cancelBtn.addEventListener("click", () => {
            retryBanner.remove();
            chatForm.removeAttribute("data-is-retry");
            const prevIndex = chatForm.getAttribute("data-previous-active-index");
            if (prevIndex !== null) {
              chatForm.setAttribute("data-question-index", prevIndex);
              chatForm.removeAttribute("data-previous-active-index");
            }
            submitBtn.innerHTML = "Submit Answer";
          });
        }

        submitBtn.innerHTML = '<i class="fa-solid fa-paper-plane me-1"></i> Submit Refined Answer';
        if (answerInput) {
          answerInput.disabled = false;
          submitBtn.disabled = false;
          answerInput.value = "";
          answerInput.focus();
          answerInput.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      }
    });
  }

  // Auto-speak initial active question if toggle is checked
  if (toggleAutoTTS && toggleAutoTTS.checked) {
    setTimeout(() => {
      const currentQBubble = document.getElementById("currentQuestionBubble");
      if (currentQBubble) {
        const initialTtsBtn = currentQBubble.querySelector(".btn-tts");
        const currentQText = document.getElementById("currentQuestionText")?.innerText || "";
        speakQuestionText(currentQText, initialTtsBtn);
      }
    }, 600);
  }

  // -------------------------------------------------------------
  // 1b. Pause and Resume Mock Interview Logic (#265)
  // -------------------------------------------------------------
  if (btnPauseResumeSession) {
    let isCurrentlyPaused = sessionStatusText?.innerText?.trim().toLowerCase() === "paused";

    function updatePauseUI(isPaused) {
      isCurrentlyPaused = isPaused;
      if (isPaused) {
        if (btnPauseResumeLabel) btnPauseResumeLabel.innerText = "Resume Interview";
        btnPauseResumeSession.innerHTML = '<i class="fa-solid fa-play me-1"></i> <span id="btnPauseResumeLabel">Resume Interview</span>';
        btnPauseResumeSession.classList.remove("btn-outline-warning");
        btnPauseResumeSession.classList.add("btn-warning");
        if (sessionStatusBadge) {
          sessionStatusBadge.className = "badge rounded-pill py-2 px-3 small bg-warning text-dark";
          sessionStatusBadge.innerHTML = '<i class="fa-solid fa-circle-pause me-1"></i> Status: <span id="sessionStatusText">Paused</span>';
        }
        if (btnSendAnswer) btnSendAnswer.disabled = true;
        if (answerInput) {
          answerInput.placeholder = "Interview is currently PAUSED. Click 'Resume Interview' above to continue.";
        }
        isTimerPaused = true;
        if (timerStatusNotice) {
          timerStatusNotice.innerHTML = '<i class="fa-solid fa-circle-pause text-warning me-1"></i> Timer Paused';
        }
      } else {
        if (btnPauseResumeLabel) btnPauseResumeLabel.innerText = "Pause Interview";
        btnPauseResumeSession.innerHTML = '<i class="fa-solid fa-pause me-1"></i> <span id="btnPauseResumeLabel">Pause Interview</span>';
        btnPauseResumeSession.classList.remove("btn-warning");
        btnPauseResumeSession.classList.add("btn-outline-warning");
        if (sessionStatusBadge) {
          sessionStatusBadge.className = "badge rounded-pill py-2 px-3 small bg-info text-dark";
          sessionStatusBadge.innerHTML = '<i class="fa-solid fa-circle-play me-1"></i> Status: <span id="sessionStatusText">In Progress</span>';
        }
        if (btnSendAnswer) btnSendAnswer.disabled = false;
        if (answerInput) {
          answerInput.placeholder = "Type your response here or click 'Speak' to answer using your microphone...";
        }
        isTimerPaused = false;
        if (timerStatusNotice) {
          timerStatusNotice.innerHTML = '<i class="fa-solid fa-hourglass-half text-primary me-1"></i> Timed Mode Active';
        }
      }
    }

    if (isCurrentlyPaused) {
      updatePauseUI(true);
    }

    btnPauseResumeSession.addEventListener("click", async () => {
      const targetSessionId = sessionId || analysisId;
      if (!targetSessionId) return;

      if (!isCurrentlyPaused) {
        // Trigger PAUSE
        const draft = answerInput ? answerInput.value : "";
        btnPauseResumeSession.disabled = true;
        try {
          const resp = await fetch(`/api/interview/${encodeURIComponent(targetSessionId)}/pause`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-CSRFToken": document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || ""
            },
            body: JSON.stringify({
              draft_answer: draft,
              question_index: currentQuestionIdx
            })
          });
          const res = await resp.json();
          if (res.status === "success") {
            updatePauseUI(true);
            if (typeof showToast === "function") {
              showToast("Interview paused. Your progress and answer draft have been saved securely.");
            }
          }
        } catch (err) {
          console.error("Failed to pause interview session:", err);
        } finally {
          btnPauseResumeSession.disabled = false;
        }
      } else {
        // Trigger RESUME
        btnPauseResumeSession.disabled = true;
        try {
          const resp = await fetch(`/api/interview/${encodeURIComponent(targetSessionId)}/resume`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-CSRFToken": document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || ""
            }
          });
          const res = await resp.json();
          if (res.status === "success") {
            updatePauseUI(false);
            if (res.data?.draft_answer && answerInput && !answerInput.value) {
              answerInput.value = res.data.draft_answer;
            }
            if (typeof showToast === "function") {
              showToast("Interview resumed! Welcome back.");
            }
          }
        } catch (err) {
          console.error("Failed to resume interview session:", err);
        } finally {
          btnPauseResumeSession.disabled = false;
        }
      }
    });
  }

  // -------------------------------------------------------------
  // Mock Interview Session Reset / Restart Capability (#496)
  // -------------------------------------------------------------
  const btnResetSession = document.getElementById("btnResetSession");
  const modalBtnRestartSession = document.getElementById("modalBtnRestartSession");

  const handleResetSession = async () => {
    if (!confirm("Are you sure you want to restart this interview session? Your answers for this round will be cleared and you can practice again from Question 1.")) {
      return;
    }
    const targetSessionId = sessionId || analysisId;
    if (!targetSessionId) return;

    try {
      if (btnResetSession) btnResetSession.disabled = true;
      if (modalBtnRestartSession) modalBtnRestartSession.disabled = true;
      const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";
      const resp = await fetch(`/interview/${encodeURIComponent(analysisId)}/reset?session_id=${encodeURIComponent(targetSessionId)}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
          "X-Requested-With": "XMLHttpRequest",
        },
        body: JSON.stringify({ session_id: targetSessionId }),
      });
      const res = await resp.json();
      if (res.success) {
        if (typeof clearAllDraftsForThisSession === "function") {
          clearAllDraftsForThisSession();
        }
        window.location.reload();
      } else {
        alert(res.error || "Failed to reset interview session.");
      }
    } catch (err) {
      console.error("Failed to reset interview session:", err);
      alert("Error resetting interview session. Please try again.");
    } finally {
      if (btnResetSession) btnResetSession.disabled = false;
      if (modalBtnRestartSession) modalBtnRestartSession.disabled = false;
    }
  };

  if (btnResetSession) {
    btnResetSession.addEventListener("click", handleResetSession);
  }
  if (modalBtnRestartSession) {
    modalBtnRestartSession.addEventListener("click", handleResetSession);
  }

  // -------------------------------------------------------------
  // 2. Web Speech API (Speech-to-Text) & Audio Visualizer (#758)
  // -------------------------------------------------------------
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const voiceLangSelect = document.getElementById("voiceRecognitionLangSelect");
  const voiceLangNotice = document.getElementById("voiceRecognitionLangNotice");
  const voiceLangHelper = window.VoiceRecognitionLanguage || null;

  function resolveVoiceRecognitionLang() {
    if (voiceLangHelper) {
      return voiceLangHelper.getPreferredLanguage();
    }
    return (voiceLangSelect && voiceLangSelect.value) || "en-US";
  }

  if (btnDismissMicNotice && micDeniedNotice) {
    btnDismissMicNotice.addEventListener("click", () => {
      micDeniedNotice.classList.add("d-none");
    });
  }

  if (SpeechRecognition) {
    recognition = new SpeechRecognition();
    recognition.continuous = true;
    recognition.interimResults = true;
    if (voiceLangHelper && voiceLangSelect) {
      recognition.lang = voiceLangHelper.syncSelectElement(
        voiceLangSelect,
        voiceLangNotice,
        (nextLang) => {
          if (!isRecording && recognition) {
            recognition.lang = nextLang;
          }
        }
      );
    } else {
      recognition.lang = resolveVoiceRecognitionLang();
    }

    let finalTranscript = "";
    let lastSpeechTimestamp = 0;
    let longPauseCount = 0;
    const COMMON_FILLERS = ["um", "uh", "er", "ah", "like", "you know", "basically", "actually", "literally", "sort of", "kind of", "i mean", "right"];

    function calculateVoiceMetricsAndTips(text, durationSecs) {
      const words = text.trim() ? text.trim().split(/\s+/).filter(Boolean) : [];
      const wordCount = words.length;

      // 1. Calculate WPM
      let wpm = 0;
      if (durationSecs > 0 && wordCount > 0) {
        wpm = Math.round(wordCount / (durationSecs / 60.0));
      }

      // 2. Count Fillers
      const lower = ` ${text.toLowerCase()} `;
      const fillerParts = [];
      let fillerCount = 0;
      COMMON_FILLERS.forEach(f => {
        const regex = new RegExp(`\\b${f}\\b`, "g");
        const matches = lower.match(regex);
        if (matches && matches.length > 0) {
          fillerCount += matches.length;
          fillerParts.push(`${f} (${matches.length})`);
        }
      });
      const fillerSummary = fillerParts.length > 0 ? fillerParts.join(", ") : "Clean speech";

      // 3. Count Pauses (text markers + speech silence intervals)
      const textPauseMatches = text.match(/(\.{3,}|\[pause\]|\(pause\)|\(silence\)|\s-\s|--)/gi) || [];
      const totalLongPauses = longPauseCount + textPauseMatches.length;

      // Update Live UI Badges & Dials
      if (voiceLiveWpm) {
        voiceLiveWpm.innerText = wpm > 0 ? `${wpm} WPM` : "-- WPM";
      }
      if (voiceLiveFillers) {
        voiceLiveFillers.innerText = String(fillerCount);
      }
      if (voiceLiveFillersBreakdown) {
        voiceLiveFillersBreakdown.innerText = fillerSummary;
      }
      if (voiceLivePauses) {
        voiceLivePauses.innerText = String(totalLongPauses);
      }
      if (telemetryCadenceWpm) {
        telemetryCadenceWpm.innerText = wpm > 0 ? `${wpm} WPM` : "-- WPM";
      }
      if (telemetryCadenceStatus) {
        telemetryCadenceStatus.innerText = wpm > 165 ? "Slightly Fast" : (wpm > 0 && wpm < 110 && durationSecs >= 4 ? "Measured / Slow" : "Natural Pacing");
      }
      if (telemetryFillerCount) {
        telemetryFillerCount.innerText = String(fillerCount);
      }
      if (telemetryFillerList) {
        telemetryFillerList.innerText = fillerSummary;
      }

      // 4. Generate Simple Gentle Coaching Tips (#758, #1807)
      const tips = [];
      if (wordCount < 4) {
        tips.push("Speak naturally to see your speaking pace (WPM), filler word count, and gentle delivery tips.");
      } else {
        if (wpm > 165) {
          tips.push(`Speaking briskly (${wpm} WPM) — try taking a calm breath between key points so ideas land clearly.`);
        } else if (wpm > 0 && wpm < 110 && durationSecs >= 4) {
          tips.push(`Speaking gently at ${wpm} WPM — picking up the tempo slightly can boost vocal energy.`);
        } else if (wpm >= 110 && wpm <= 165) {
          tips.push(`Nice steady speaking pace (${wpm} WPM) — easy for interviewers to follow.`);
        }

        if (fillerCount >= 3) {
          tips.push(`Noticed ${fillerCount} filler words (${fillerSummary}) — pausing silently for a beat works well instead.`);
        } else if (fillerCount > 0) {
          tips.push(`Just ${fillerCount} filler word${fillerCount === 1 ? "" : "s"} (${fillerSummary}) — nice overall clarity.`);
        } else {
          tips.push("Clear articulation with no filler words spotted so far.");
        }

        if (totalLongPauses >= 2) {
          tips.push(`Noticed ${totalLongPauses} longer pauses — a brief phrase like "Let me walk through how..." keeps flow smooth.`);
        }
      }

      if (voiceSimpleTipsText) {
        voiceSimpleTipsText.innerHTML = tips.map(t => `<div class="mb-1">${escapeHtml(t)}</div>`).join("");
      }
    }

    function updateSpeechTimer() {
      speechSeconds++;
      const mins = String(Math.floor(speechSeconds / 60)).padStart(2, "0");
      const secs = String(speechSeconds % 60).padStart(2, "0");
      if (speechTimerBadge) {
        speechTimerBadge.innerHTML = `<i class="fa-regular fa-clock me-1"></i>${mins}:${secs}`;
      }
      const now = Date.now();
      if (lastSpeechTimestamp > 0 && (now - lastSpeechTimestamp) >= 2500) {
        longPauseCount++;
        lastSpeechTimestamp = now;
      }
      const currentText = liveInterimText ? liveInterimText.innerText.trim() : "";
      calculateVoiceMetricsAndTips(currentText, speechSeconds);
    }

    function updateTranscriptWordCount(text) {
      if (!transcriptWordCount) return;
      const count = text.trim() ? text.trim().split(/\s+/).filter(Boolean).length : 0;
      transcriptWordCount.innerText = `${count} word${count === 1 ? "" : "s"} captured`;
    }

    function startVoiceRecording() {
      try {
        recognition.lang = resolveVoiceRecognitionLang();
        finalTranscript = liveInterimText ? liveInterimText.innerText.trim() : "";
        lastSpeechTimestamp = Date.now();
        recognition.start();
        isRecording = true;
        speechSeconds = 0;
        if (speechTimerBadge) speechTimerBadge.innerHTML = '<i class="fa-regular fa-clock me-1"></i>00:00';
        clearInterval(speechTimerInterval);
        speechTimerInterval = setInterval(updateSpeechTimer, 1000);

        if (voiceRecordingPanel) voiceRecordingPanel.classList.remove("d-none");
        if (voiceWaveform) voiceWaveform.classList.add("active");
        if (recordingStatusText) {
          recordingStatusText.innerText = "Listening... Speak clearly into your microphone";
          recordingStatusText.className = "small fw-bold text-danger";
        }
        if (btnMic) {
          btnMic.classList.remove("btn-outline-primary");
          btnMic.classList.add("btn-danger");
          btnMic.innerHTML = '<i class="fa-solid fa-microphone-slash me-1"></i> Stop Voice';
        }
      } catch (err) {
        console.warn("Speech recognition already running or permission issue:", err);
      }
    }

    function stopVoiceRecording() {
      if (!isRecording) return;
      isRecording = false;
      try {
        recognition.stop();
      } catch (e) {
        // Safe ignore
      }
      clearInterval(speechTimerInterval);
      if (voiceWaveform) voiceWaveform.classList.remove("active");
      if (recordingStatusText) {
        recordingStatusText.innerText = "Recording paused. Review or edit your answer below.";
        recordingStatusText.className = "small fw-bold text-success";
      }
      if (btnMic) {
        btnMic.classList.remove("btn-danger");
        btnMic.classList.add("btn-outline-primary");
        btnMic.innerHTML = '<i class="fa-solid fa-microphone"></i> <span class="d-none d-sm-inline small fw-semibold">Voice Answer</span>';
      }
    }

    if (btnMic) {
      btnMic.addEventListener("click", () => {
        if (!isRecording) {
          startVoiceRecording();
        } else {
          stopVoiceRecording();
        }
      });
    }

    if (btnStopVoice) {
      btnStopVoice.addEventListener("click", () => {
        stopVoiceRecording();
      });
    }

    recognition.onresult = (event) => {
      lastSpeechTimestamp = Date.now();
      let interimTranscript = "";
      for (let i = event.resultIndex; i < event.results.length; ++i) {
        if (event.results[i].isFinal) {
          finalTranscript += " " + event.results[i][0].transcript;
        } else {
          interimTranscript += event.results[i][0].transcript;
        }
      }

      const fullCapturedText = (finalTranscript + " " + interimTranscript).trim();
      if (liveInterimText) {
        liveInterimText.innerText = fullCapturedText;
        updateTranscriptWordCount(fullCapturedText);
      }
      calculateVoiceMetricsAndTips(fullCapturedText, speechSeconds);
    };

    recognition.onerror = (event) => {
      console.warn("Speech recognition error:", event.error);
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        if (micDeniedNotice) micDeniedNotice.classList.remove("d-none");
        if (recordingStatusText) {
          recordingStatusText.innerText = "Microphone access denied. You can continue typing your answer below.";
          recordingStatusText.className = "small fw-semibold text-danger";
        }
      } else if (event.error === "language-not-supported") {
        const failedLang = recognition.lang;
        if (voiceLangHelper) {
          recognition.lang = voiceLangHelper.handleLanguageNotSupportedError(
            failedLang,
            voiceLangSelect,
            voiceLangNotice
          );
        } else {
          recognition.lang = "en-US";
        }
        if (recordingStatusText) {
          recordingStatusText.innerText = `Speech recognition language "${failedLang}" is not supported in this browser.`;
          recordingStatusText.className = "small fw-semibold text-warning";
        }
      } else if (event.error === "no-speech") {
        if (recordingStatusText) {
          recordingStatusText.innerText = "No speech detected. Speak clearly into your microphone.";
          recordingStatusText.className = "small fw-semibold text-warning";
        }
      } else {
        if (recordingStatusText) {
          recordingStatusText.innerText = `Microphone notice: ${event.error}. Please type your answer or retry.`;
          recordingStatusText.className = "small fw-semibold text-warning";
        }
      }
      stopVoiceRecording();
      if (answerInput) {
        answerInput.focus();
      }
    };

    recognition.onend = () => {
      if (isRecording) {
        try {
          recognition.start();
        } catch (e) {
          stopVoiceRecording();
        }
      } else {
        stopVoiceRecording();
      }
    };

    // Pre-submission review actions
    if (btnClearTranscript && liveInterimText) {
      btnClearTranscript.addEventListener("click", () => {
        liveInterimText.innerText = "";
        finalTranscript = "";
        longPauseCount = 0;
        updateTranscriptWordCount("");
        calculateVoiceMetricsAndTips("", 0);
      });
    }

    if (btnAppendTranscript && liveInterimText && answerInput) {
      btnAppendTranscript.addEventListener("click", () => {
        const textToInsert = liveInterimText.innerText.trim();
        if (textToInsert) {
          const currentVal = answerInput.value.trim();
          answerInput.value = currentVal ? `${currentVal} ${textToInsert}` : textToInsert;
          triggerWordCounter(answerInput);
          if (typeof saveCurrentDraft === "function") saveCurrentDraft();
          liveInterimText.innerText = "";
          finalTranscript = "";
          longPauseCount = 0;
          updateTranscriptWordCount("");
          calculateVoiceMetricsAndTips("", 0);
          stopVoiceRecording();
          answerInput.focus();
        }
      });
    }

    if (liveInterimText) {
      liveInterimText.addEventListener("input", () => {
        finalTranscript = liveInterimText.innerText.trim();
        updateTranscriptWordCount(finalTranscript);
        calculateVoiceMetricsAndTips(finalTranscript, speechSeconds);
      });
    }

  } else {
    // Web Speech API not supported in browser (#758, #2232)
    if (voiceLangHelper && voiceLangSelect) {
      voiceLangHelper.syncSelectElement(voiceLangSelect, voiceLangNotice);
    }
    if (unsupportedBrowserNotice) {
      unsupportedBrowserNotice.classList.remove("d-none");
    }
    if (btnMic) {
      btnMic.title = "Speech recognition is not supported in this browser. Please type your answer below or use Chrome, Edge, or Safari.";
      btnMic.classList.add("disabled");
      btnMic.setAttribute("aria-disabled", "true");
      btnMic.addEventListener("click", (e) => {
        e.preventDefault();
        if (unsupportedBrowserNotice) unsupportedBrowserNotice.classList.remove("d-none");
        if (answerInput) {
          answerInput.focus();
        }
      });
    }
  }

  // -------------------------------------------------------------
  // 3. Live Word Counter, Elapsed Typing Timer, Shortcuts & Autosave (#475, #1496)
  // -------------------------------------------------------------
  function countAnswerWords(text) {
    const trimmed = (text || "").trim();
    return trimmed ? trimmed.split(/\s+/).filter(Boolean).length : 0;
  }

  function formatElapsedTime(totalSecs) {
    const s = Math.max(0, Math.floor(totalSecs || 0));
    const mins = Math.floor(s / 60);
    const secs = s % 60;
    return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }

  const elapsedTimeBadge = document.getElementById("elapsedTimeBadge");
  const elapsedTimeText = document.getElementById("elapsedTimeText");
  let elapsedTimerStartMs = null;
  let elapsedSeconds = 0;
  let elapsedTimerInterval = null;
  let elapsedTimerRunning = false;

  function renderElapsedTimeBadge() {
    if (elapsedTimeText) elapsedTimeText.textContent = formatElapsedTime(elapsedSeconds);
    if (elapsedTimeBadge) {
      elapsedTimeBadge.className = elapsedTimerRunning
        ? "text-primary fw-semibold font-monospace d-inline-flex align-items-center gap-1"
        : "text-secondary fw-semibold font-monospace d-inline-flex align-items-center gap-1";
    }
  }

  function startAnswerElapsedTimer() {
    if (elapsedTimerRunning) return;
    elapsedTimerRunning = true;
    elapsedTimerStartMs = Date.now() - elapsedSeconds * 1000;
    if (!answerTypingStartTime) answerTypingStartTime = elapsedTimerStartMs;
    renderElapsedTimeBadge();
    if (!elapsedTimerInterval) {
      elapsedTimerInterval = setInterval(() => {
        if (!elapsedTimerRunning || elapsedTimerStartMs === null) return;
        elapsedSeconds = Math.max(0, Math.floor((Date.now() - elapsedTimerStartMs) / 1000));
        renderElapsedTimeBadge();
      }, 1000);
    }
  }

  function stopAnswerElapsedTimer() {
    if (elapsedTimerInterval) {
      clearInterval(elapsedTimerInterval);
      elapsedTimerInterval = null;
    }
    if (elapsedTimerRunning && elapsedTimerStartMs !== null) {
      elapsedSeconds = Math.max(0, Math.round((Date.now() - elapsedTimerStartMs) / 1000));
    }
    elapsedTimerRunning = false;
    elapsedTimerStartMs = null;
    renderElapsedTimeBadge();
    return elapsedSeconds;
  }

  function triggerWordCounter(inputEl) {
    const wordCountBadge = document.getElementById("wordCountBadge");
    if (!wordCountBadge || !inputEl) return;
    const words = countAnswerWords(inputEl.value);
    wordCountBadge.innerText = `${words} word${words === 1 ? "" : "s"}`;
    if (words >= 30) {
      wordCountBadge.className = "text-success fw-bold";
    } else {
      wordCountBadge.className = "text-secondary fw-semibold";
    }
  }

  const draftStatusBadge = document.getElementById("draftStatusBadge");
  let draftIndicatorTimer = null;
  let lastSavedDraftText = "";
  let draftDebounceTimer = null;

  function showDraftIndicator(message, persistent = false) {
    if (!draftStatusBadge) return;
    if (draftIndicatorTimer) {
      clearTimeout(draftIndicatorTimer);
      draftIndicatorTimer = null;
    }
    const isRestored = message.toLowerCase().includes("restored");
    const icon = isRestored
      ? '<i class="fa-solid fa-clock-rotate-left text-success me-1"></i>'
      : '<i class="fa-regular fa-floppy-disk text-primary me-1"></i>';
    draftStatusBadge.innerHTML = `${icon}<span>${message}</span>`;
    draftStatusBadge.classList.remove("d-none");
    if (!persistent) {
      draftIndicatorTimer = setTimeout(() => {
        draftStatusBadge.classList.add("d-none");
      }, 3000);
    }
  }

  function hideDraftIndicator() {
    if (!draftStatusBadge) return;
    if (draftIndicatorTimer) {
      clearTimeout(draftIndicatorTimer);
      draftIndicatorTimer = null;
    }
    draftStatusBadge.classList.add("d-none");
  }

  function getDraftStorageKey(qIndex) {
    const q = (typeof qIndex !== "undefined" && qIndex !== null)
      ? qIndex
      : parseInt(chatForm.getAttribute("data-question-index") || "0", 10);
    const targetSession = chatForm.getAttribute("data-session-id") || chatForm.getAttribute("data-analysis-id") || sessionId || analysisId || "";
    return `interview_draft_${targetSession}_${q}`;
  }

  function saveCurrentDraft() {
    if (!answerInput) return;
    const currentText = answerInput.value;
    const currentQ = parseInt(chatForm.getAttribute("data-question-index") || "0", 10);
    const key = getDraftStorageKey(currentQ);

    if (currentText && currentText.trim().length > 0) {
      if (currentText !== lastSavedDraftText) {
        try {
          localStorage.setItem(key, currentText);
          lastSavedDraftText = currentText;
          showDraftIndicator("Draft saved");
        } catch (err) {
          console.warn("Unable to save interview draft to localStorage:", err);
        }
      }
    } else {
      if (lastSavedDraftText) {
        try {
          localStorage.removeItem(key);
        } catch (e) { }
        lastSavedDraftText = "";
        hideDraftIndicator();
      }
    }
  }

  function restoreCurrentDraft() {
    if (!answerInput) return;
    const currentQ = parseInt(chatForm.getAttribute("data-question-index") || "0", 10);
    const key = getDraftStorageKey(currentQ);
    const targetSession = chatForm.getAttribute("data-session-id") || chatForm.getAttribute("data-analysis-id") || sessionId || "";
    const altAnalysisId = chatForm.getAttribute("data-analysis-id") || analysisId || "";

    try {
      let saved = localStorage.getItem(key);
      if (!saved && altAnalysisId && altAnalysisId !== targetSession) {
        saved = localStorage.getItem(`interview_draft_${altAnalysisId}_${currentQ}`);
      }

      if (saved && saved.trim().length > 0) {
        if (!answerInput.value || !answerInput.value.trim()) {
          answerInput.value = saved;
          lastSavedDraftText = saved;
          triggerWordCounter(answerInput);
          updateLiveSpeechTelemetry(answerInput.value);
          showDraftIndicator("Draft restored", true);
        }
      }
    } catch (err) {
      console.warn("Unable to restore interview draft from localStorage:", err);
    }
  }

  function clearDraftForQuestion(qIndex) {
    const currentQ = (typeof qIndex !== "undefined" && qIndex !== null)
      ? qIndex
      : parseInt(chatForm.getAttribute("data-question-index") || "0", 10);
    const key = getDraftStorageKey(currentQ);
    const altAnalysisId = chatForm.getAttribute("data-analysis-id") || analysisId || "";
    try {
      localStorage.removeItem(key);
      if (altAnalysisId) {
        localStorage.removeItem(`interview_draft_${altAnalysisId}_${currentQ}`);
      }
    } catch (e) { }
    lastSavedDraftText = "";
    hideDraftIndicator();
  }

  function clearAllDraftsForThisSession() {
    const targetSession = chatForm.getAttribute("data-session-id") || chatForm.getAttribute("data-analysis-id") || sessionId || "";
    const altAnalysisId = chatForm.getAttribute("data-analysis-id") || analysisId || "";
    try {
      const keysToRemove = [];
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (k && k.startsWith("interview_draft_")) {
          if (!targetSession && !altAnalysisId) {
            keysToRemove.push(k);
          } else if ((targetSession && k.includes(`_${targetSession}_`)) || (altAnalysisId && k.includes(`_${altAnalysisId}_`))) {
            keysToRemove.push(k);
          }
        }
      }
      keysToRemove.forEach((k) => localStorage.removeItem(k));
    } catch (e) { }
    lastSavedDraftText = "";
    hideDraftIndicator();
  }

  // Restore unsent draft on page initialization (#475)
  restoreCurrentDraft();

  if (answerInput) {
    answerInput.addEventListener("input", () => {
      triggerWordCounter(answerInput);
      updateLiveSpeechTelemetry(answerInput.value);
      if (!elapsedTimerRunning && (answerInput.value || "").length > 0) {
        startAnswerElapsedTimer();
      }

      // Hide restored indicator once user resumes typing
      if (draftStatusBadge && draftStatusBadge.innerText.includes("restored")) {
        hideDraftIndicator();
      }

      // Debounced autosave (1.2 seconds after typing pause)
      if (draftDebounceTimer) clearTimeout(draftDebounceTimer);
      draftDebounceTimer = setTimeout(saveCurrentDraft, 1200);
    });

    // Periodic draft autosave every 2.5 seconds (#475)
    setInterval(saveCurrentDraft, 2500);

    // Persist draft immediately before accidental page unload or reload
    window.addEventListener("beforeunload", saveCurrentDraft);

    // Enter sends (Shift+Enter inserts newline); Ctrl/Cmd + Enter also sends (#475, #1494)
    answerInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        const trimmed = (answerInput.value || "").trim();
        if (trimmed.length > 0 && (!submitBtn || !submitBtn.disabled)) {
          chatForm.requestSubmit();
        }
        return;
      }

      if (
        !elapsedTimerRunning &&
        !answerInput.disabled &&
        !answerInput.readOnly &&
        !e.ctrlKey &&
        !e.metaKey &&
        !e.altKey &&
        e.key &&
        !["Shift", "Control", "Alt", "Meta", "Tab", "Escape", "CapsLock"].includes(e.key)
      ) {
        startAnswerElapsedTimer();
      }
    });
  }

  // -------------------------------------------------------------
  // 4. Form Submission & Agent Evaluation Pipeline
  // -------------------------------------------------------------
  chatForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (submitBtn && submitBtn.disabled) {
      return;
    }

    const answer = answerInput.value ? answerInput.value.trim() : "";
    if (!answer) {
      if (!confirm("Your answer is blank. Would you like to submit an empty response to receive guidance?")) {
        return;
      }
    }

    // Clear draft for this question upon submission (#475)
    const questionIndex = parseInt(chatForm.getAttribute("data-question-index") || "0", 10);
    clearDraftForQuestion(questionIndex);

    // Stop active speech recognition or TTS
    if (recognition && isRecording) {
      try { recognition.stop(); } catch (err) { }
      isRecording = false;
    }
    if (isSpeechSynthesisSupported) {
      window.speechSynthesis.cancel();
      resetSpeakingButtons();
    }

    // Stop active question countdown timer (#431) & elapsed typing timer (#1496)
    stopQuestionTimer();
    const stoppedElapsedSeconds = stopAnswerElapsedTimer();
    const answerWordCount = countAnswerWords(answer);
    const isAnswerTimed = isTimedMode;
    let timeTakenSeconds = 0;
    let timeLimitSeconds = null;
    if (isAnswerTimed) {
      timeLimitSeconds = allocatedSeconds;
      timeTakenSeconds = Math.min(allocatedSeconds, Math.max(1, allocatedSeconds - remainingSeconds));
    } else {
      timeTakenSeconds = speechSeconds || stoppedElapsedSeconds || 30;
    }

    const analysisId = chatForm.getAttribute("data-analysis-id");

    // Compute final speech and non-verbal telemetry metrics
    const finalSpeechMetrics = {
      duration_seconds: speechSeconds || (stoppedElapsedSeconds > 0 ? stoppedElapsedSeconds : 30),
      words_per_minute: lastMeasuredWpm || 130,
      filler_word_count: lastMeasuredFillerCount || 0,
      eye_contact_ratio: totalVideoFrames > 0 ? (eyeCenteredFrames / totalVideoFrames) : 0.85,
      composure_score: composureHistory.length > 0 ? Math.round(composureHistory.reduce((a, b) => a + b, 0) / composureHistory.length) : 85,
    };

    // Reset session timer counters for next answer
    answerTypingStartTime = null;

    // Disable inputs during evaluation with visible busy state (#2938)
    answerInput.disabled = true;
    submitBtn.disabled = true;
    submitBtn.classList.add("disabled");
    submitBtn.setAttribute("aria-disabled", "true");
    submitBtn.setAttribute("aria-busy", "true");
    submitBtn.innerHTML = `<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span> Evaluating...`;

    // Append user answer bubble
    appendChatBubble(answer || "<i>(No answer provided)</i>", "user");
    answerInput.value = "";
    triggerWordCounter(answerInput);

    // Append loader bubble from Interview Agent
    const loaderBubble = appendChatBubble("<i>Interview Agent & STAR Story Coach are analyzing your response and verbal delivery...</i>", "agent");

    try {
      const isRetrySubmission = chatForm.getAttribute("data-is-retry") === "true";
      const sessionId = chatForm.getAttribute("data-session-id") || analysisId;
      const subTokenEl = document.getElementById("interviewSubmissionToken");
      const subToken = subTokenEl ? subTokenEl.value : "";
      const response = await fetch(`/interview/${analysisId}/submit`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Requested-With": "XMLHttpRequest",
          ...(subToken ? { "X-Submission-Token": subToken } : {}),
        },
        body: JSON.stringify({
          session_id: sessionId,
          answer: answer,
          question_index: questionIndex,
          is_retry: isRetrySubmission,
          submission_token: subToken,
          speech_metrics: finalSpeechMetrics,
          is_timed: isAnswerTimed,
          time_taken_seconds: timeTakenSeconds,
          time_limit_seconds: timeLimitSeconds,
          elapsed_seconds: stoppedElapsedSeconds,
          word_count: answerWordCount,
        }),
      });

      const result = await response.json();
      loaderBubble.remove();

      if (subTokenEl) {
        subTokenEl.value = (result && result.next_submission_token)
          ? result.next_submission_token
          : `iv_${Date.now()}_${Math.random().toString(36).slice(2, 12)}`;
      }

      // Clean up retry banner and form state after submission
      document.getElementById("retryAlertBanner")?.remove();
      chatForm.removeAttribute("data-is-retry");
      submitBtn.classList.remove("disabled");
      submitBtn.removeAttribute("aria-disabled");
      submitBtn.removeAttribute("aria-busy");
      submitBtn.innerHTML = "Submit Answer";

      if (result.error) {
        appendChatBubble(`Error: ${result.error}`, "agent");
        resetInputs();
        return;
      }

      // Display dynamic feedback scores on dashboard panels
      renderEvaluationDetails(result.evaluation, questionIndex + 1);

      // Construct rich feedback bubble with verbal metrics and STAR pills
      const evalData = result.evaluation;
      const verbalClarity = evalData.verbal_clarity_score || evalData.communication_score || 50;
      let fillersHtml = "";
      if (evalData.filler_words_detected && evalData.filler_words_detected.length > 0) {
        fillersHtml = `
          <div class="small mb-1 text-muted">
            <i class="fa-solid fa-microphone-lines text-warning me-1"></i> <b>Fillers detected (${evalData.filler_word_count || evalData.filler_words_detected.length}):</b>
            ${evalData.filler_words_detected.map(fw => `<span class="badge bg-warning-subtle text-dark border border-warning-subtle rounded-pill me-1">${fw}</span>`).join("")}
          </div>
        `;
      }

      let starHtml = "";
      const sa = evalData.star_analysis;
      if (sa && (sa.situation || sa.task || sa.action || sa.result)) {
        const getBadge = (val, label) => {
          const s = String(val || "").toLowerCase();
          if (s === "present") {
            return `<span class="badge bg-success-subtle text-success border border-success-subtle rounded-pill px-2 py-1 star-badge-present"><i class="fa-solid fa-check me-1"></i> ${label}: Present</span>`;
          } else if (s === "weak") {
            return `<span class="badge bg-warning-subtle text-warning-emphasis border border-warning-subtle rounded-pill px-2 py-1 star-badge-weak"><i class="fa-solid fa-triangle-exclamation me-1"></i> ${label}: Weak</span>`;
          } else {
            return `<span class="badge bg-danger-subtle text-danger border border-danger-subtle rounded-pill px-2 py-1 star-badge-missing"><i class="fa-solid fa-xmark me-1"></i> ${label}: Missing</span>`;
          }
        };

        const missingSuggestionsHtml = (sa.missing_suggestions && Object.keys(sa.missing_suggestions).length > 0)
          ? `<ul class="small text-muted mb-1 ps-3 star-missing-suggestions">${Object.entries(sa.missing_suggestions).map(([comp, sug]) => `<li><strong>${escapeHtml(comp)}:</strong> ${escapeHtml(sug)}</li>`).join("")}</ul>`
          : "";

        starHtml = `
          <div class="p-2 bg-light rounded-3 border mb-2 star-checklist-container">
            <div class="d-flex justify-content-between align-items-center mb-1">
              <small class="fw-bold text-dark"><i class="fa-solid fa-list-check text-primary me-1"></i> STAR Structure Checklist:</small>
            </div>
            <div class="d-flex flex-wrap gap-2 mb-1">
              ${getBadge(sa.situation, "Situation")}
              ${getBadge(sa.task, "Task")}
              ${getBadge(sa.action, "Action")}
              ${getBadge(sa.result, "Result")}
            </div>
            ${missingSuggestionsHtml}
            ${sa.tip ? `<div class="small text-muted mt-1 star-improvement-tip"><i class="fa-solid fa-lightbulb text-warning me-1"></i> <b>Improvement Tip:</b> ${escapeHtml(sa.tip)}</div>` : ""}
          </div>
        `;
      } else {
        const se = evalData.star_evaluation;
        if (se && se.applicable !== false && se.star_score !== null && se.star_score !== undefined) {
          starHtml = `
            <div class="p-2 bg-white rounded-3 border mb-2">
              <div class="d-flex justify-content-between align-items-center mb-1">
                <small class="fw-bold text-dark"><i class="fa-solid fa-sitemap text-primary me-1"></i> STAR Story Breakdown</small>
                <span class="badge bg-primary-subtle text-primary border border-primary-subtle rounded-pill">STAR Score: ${se.star_score}/100</span>
              </div>
              <div class="d-flex flex-wrap gap-1 mb-1">
                <span class="badge ${se.situation.present ? 'bg-success-subtle text-success border border-success-subtle' : 'bg-danger-subtle text-danger border border-danger-subtle'} rounded-pill">S: ${se.situation.score}%</span>
                <span class="badge ${se.task.present ? 'bg-success-subtle text-success border border-success-subtle' : 'bg-danger-subtle text-danger border border-danger-subtle'} rounded-pill">T: ${se.task.score}%</span>
                <span class="badge ${se.action.present ? 'bg-success-subtle text-success border border-success-subtle' : 'bg-danger-subtle text-danger border border-danger-subtle'} rounded-pill">A: ${se.action.score}%</span>
                <span class="badge ${se.result.present ? 'bg-success-subtle text-success border border-success-subtle' : 'bg-danger-subtle text-danger border border-danger-subtle'} rounded-pill">R: ${se.result.score}%</span>
              </div>
              ${se.coaching && se.coaching.suggested_star_rewrite ? `<div class="small text-muted fst-italic d-flex justify-content-between align-items-start gap-2 mt-1"><span><b>Coach's Model Rewrite:</b> <span class="suggestion-text">"${escapeHtml(se.coaching.suggested_star_rewrite)}"</span></span><button type="button" class="btn btn-sm btn-outline-secondary rounded-pill py-0 px-2 flex-shrink-0 btn-copy-suggestion" data-copy-text="${escapeHtml(se.coaching.suggested_star_rewrite)}" title="Copy model STAR rewrite" aria-label="Copy model STAR rewrite"><i class="fa-regular fa-copy" aria-hidden="true"></i></button></div>` : ''}
            </div>
          `;
        } else if (evalData.star_method_analysis && evalData.star_method_analysis.applicable !== false && evalData.star_method_analysis.feedback) {
          starHtml = `
            <div class="small mb-2 text-secondary">
              <i class="fa-solid fa-sitemap text-primary me-1"></i> <b>STAR Framework:</b> ${evalData.star_method_analysis.feedback}
            </div>
          `;
        }
      }

      const timeDisplayStr = result.time_display || evalData.time_display || "";
      let timingBadgeHtml = "";
      if (timeDisplayStr) {
        const formattedDisplay = timeDisplayStr.charAt(0).toUpperCase() + timeDisplayStr.slice(1);
        timingBadgeHtml = `
          <span class="badge bg-secondary-subtle text-dark border rounded-pill px-2 py-1 small">
            <i class="fa-regular fa-clock text-primary me-1"></i> ${escapeHtml(formattedDisplay)}
          </span>
        `;
      }

      let perAnswerFeedbackHtml = "";
      if (evalData.clarity || evalData.structure || evalData.relevance || evalData.tip) {
        perAnswerFeedbackHtml = `
          <div class="p-3 bg-light rounded-3 border mb-2 per-answer-feedback-card">
            <div class="fw-bold text-dark small mb-2"><i class="fa-solid fa-layer-group text-primary me-1"></i> Answer Analysis &amp; Polish:</div>
            <div class="row g-2 mb-2">
              ${evalData.clarity ? `
                <div class="col-12 col-md-4">
                  <div class="bg-white p-2 rounded-2 border h-100">
                    <span class="d-block small fw-bold text-info"><i class="fa-solid fa-volume-high me-1"></i> Clarity:</span>
                    <span class="small text-secondary">${escapeHtml(evalData.clarity)}</span>
                  </div>
                </div>
              ` : ""}
              ${evalData.structure ? `
                <div class="col-12 col-md-4">
                  <div class="bg-white p-2 rounded-2 border h-100">
                    <span class="d-block small fw-bold text-primary"><i class="fa-solid fa-sitemap me-1"></i> Structure:</span>
                    <span class="small text-secondary">${escapeHtml(evalData.structure)}</span>
                  </div>
                </div>
              ` : ""}
              ${evalData.relevance ? `
                <div class="col-12 col-md-4">
                  <div class="bg-white p-2 rounded-2 border h-100">
                    <span class="d-block small fw-bold text-success"><i class="fa-solid fa-bullseye me-1"></i> Relevance:</span>
                    <span class="small text-secondary">${escapeHtml(evalData.relevance)}</span>
                  </div>
                </div>
              ` : ""}
            </div>
            ${evalData.tip ? `
              <div class="p-2 bg-warning-subtle rounded-2 border border-warning-subtle text-dark small d-flex align-items-start gap-2">
                <i class="fa-solid fa-lightbulb text-warning fs-6 mt-1 flex-shrink-0"></i>
                <div>
                  <strong>Key Improvement Tip:</strong> ${escapeHtml(evalData.tip)}
                </div>
              </div>
            ` : ""}
          </div>
        `;
      }

      // Side-by-side retry comparison card (#467)
      let comparisonHtml = "";
      if (result.comparison && result.comparison.criteria) {
        const comp = result.comparison;
        const ov = comp.overall || {};
        let ovBadge = "";
        if (ov.status === "improved") {
          ovBadge = `<span class="badge bg-success-subtle text-success border border-success-subtle rounded-pill"><i class="fa-solid fa-arrow-trend-up me-1"></i> Overall: +${ov.diff} pts</span>`;
        } else if (ov.status === "declined") {
          ovBadge = `<span class="badge bg-danger-subtle text-danger border border-danger-subtle rounded-pill"><i class="fa-solid fa-arrow-trend-down me-1"></i> Overall: ${ov.diff} pts</span>`;
        } else {
          ovBadge = `<span class="badge bg-secondary-subtle text-secondary border rounded-pill"><i class="fa-solid fa-equals me-1"></i> Overall: Unchanged</span>`;
        }

        let critCols = "";
        for (const [ckey, cinfo] of Object.entries(comp.criteria)) {
          const diffSign = cinfo.diff > 0 ? `+${cinfo.diff}` : `${cinfo.diff}`;
          let diffBadge = "";
          if (cinfo.diff > 0) {
            diffBadge = `<span class="badge bg-success-subtle text-success ms-1 small">${diffSign}</span>`;
          } else if (cinfo.diff < 0) {
            diffBadge = `<span class="badge bg-danger-subtle text-danger ms-1 small">${diffSign}</span>`;
          } else {
            diffBadge = `<span class="badge bg-secondary-subtle text-secondary ms-1 small">0</span>`;
          }

          critCols += `
            <div class="col-6 col-md-3">
              <div class="bg-white p-2 rounded-2 border text-center h-100">
                <span class="d-block small text-muted">${escapeHtml(cinfo.label || ckey)}</span>
                <span class="fw-bold">${cinfo.current_score}/100</span>
                ${diffBadge}
              </div>
            </div>
          `;
        }

        let addressedHtml = "";
        if (comp.addressed_points && comp.addressed_points.length > 0) {
          addressedHtml = `
            <div class="small text-success mb-1 mt-2">
              <b><i class="fa-solid fa-check-circle me-1"></i> Addressed Feedback:</b>
              <ul class="mb-0 ps-3">
                ${comp.addressed_points.map(pt => `<li>${escapeHtml(pt)}</li>`).join("")}
              </ul>
            </div>
          `;
        }

        let unaddressedHtml = "";
        if (comp.unaddressed_points && comp.unaddressed_points.length > 0) {
          unaddressedHtml = `
            <div class="small text-danger mb-0 mt-2">
              <b><i class="fa-solid fa-triangle-exclamation me-1"></i> Focus Areas:</b>
              <ul class="mb-0 ps-3">
                ${comp.unaddressed_points.map(pt => `<li>${escapeHtml(pt)}</li>`).join("")}
              </ul>
            </div>
          `;
        }

        comparisonHtml = `
          <div class="card border rounded-3 p-3 my-2 bg-light retry-comparison-card shadow-xs">
            <div class="d-flex justify-content-between align-items-center mb-2 flex-wrap gap-1">
              <span class="small fw-bold text-dark"><i class="fa-solid fa-code-compare text-primary me-1"></i> Attempt Comparison (Attempt ${result.attempt_number || 2} vs Attempt ${result.attempt_number ? result.attempt_number - 1 : 1}):</span>
              ${ovBadge}
            </div>
            <div class="row g-2 mb-1">
              ${critCols}
            </div>
            ${addressedHtml}
            ${unaddressedHtml}
          </div>
        `;
      }

      // Retry Action Button (#467)
      let retryBarHtml = "";
      const retriesLeft = typeof result.retries_left === "number" ? result.retries_left : (2 - (result.retry_count || 0));
      if (!result.completed && retriesLeft > 0) {
        retryBarHtml = `
          <div class="mt-3 pt-2 border-top d-flex justify-content-between align-items-center flex-wrap gap-2 retry-action-bar">
            <button type="button" class="btn btn-sm btn-outline-primary rounded-pill px-3 btn-try-again" data-question-index="${questionIndex}" data-retries-left="${retriesLeft}">
              <i class="fa-solid fa-rotate-left me-1"></i> Try Again (${retriesLeft} ${retriesLeft === 1 ? 'retry' : 'retries'} left)
            </button>
            <span class="small text-muted">Incorporate the feedback above and refine your response.</span>
          </div>
        `;
      } else if (!result.completed && (result.retry_count || 0) >= 2) {
        retryBarHtml = `
          <div class="mt-3 pt-2 border-top d-flex justify-content-between align-items-center">
            <span class="badge bg-secondary-subtle text-secondary border rounded-pill px-3 py-1 small">
              <i class="fa-solid fa-ban me-1"></i> Max retries reached (2/2)
            </span>
          </div>
        `;
      }

      const feedbackText = `
        <div class="d-flex justify-content-between align-items-center mb-2 pb-1 border-bottom">
          <span class="badge bg-success-subtle text-success border border-success-subtle rounded-pill px-3 py-1">
            <i class="fa-solid fa-clipboard-check me-1"></i> AI Feedback &amp; Analysis
          </span>
          <div class="d-flex align-items-center gap-2">
            ${timingBadgeHtml}
            <button type="button" class="btn btn-sm btn-outline-secondary rounded-pill py-0 px-2 flex-shrink-0 btn-copy-feedback" data-copy-text="${escapeHtml(evalData.feedback || "")}" title="Copy feedback" aria-label="Copy feedback">
              <i class="fa-regular fa-copy" aria-hidden="true"></i>
            </button>
          </div>
        </div>
        <div class="mb-2 lh-base feedback-copy-text"><b>Feedback:</b> ${evalData.feedback}</div>
        <div class="row g-2 mt-2 mb-2">
          <div class="col-sm-4"><span class="badge bg-primary-subtle text-primary border border-primary-subtle w-100 py-1">Tech: ${evalData.technical_accuracy}/100</span></div>
          <div class="col-sm-4"><span class="badge bg-success-subtle text-success border border-success-subtle w-100 py-1">Comm: ${evalData.communication_score}/100</span></div>
          <div class="col-sm-4"><span class="badge bg-info-subtle text-info border border-info-subtle w-100 py-1">Verbal Clarity: ${verbalClarity}/100</span></div>
        </div>
        ${fillersHtml}
        ${starHtml}
        ${perAnswerFeedbackHtml}
        ${comparisonHtml}
        <b>Suggestions:</b><br/>
        <ul class="mb-0 mt-1 list-unstyled">
          ${(evalData.suggestions || []).map(s => `
            <li class="mb-1 p-2 bg-white rounded-3 border d-flex justify-content-between align-items-center gap-2">
              <span class="small text-dark">${escapeHtml(s)}</span>
              <button type="button" class="btn btn-sm btn-outline-secondary rounded-pill py-0 px-2 flex-shrink-0 btn-copy-suggestion" data-copy-text="${escapeHtml(s)}" title="Copy suggestion" aria-label="Copy suggestion">
                <i class="fa-regular fa-copy" aria-hidden="true"></i>
              </button>
            </li>
          `).join("")}
        </ul>
        ${retryBarHtml}
      `;
      appendChatBubble(feedbackText, "evaluation");

      if (result.is_retry) {
        // Update all retry buttons and action bars for this question in the DOM
        const qIdxStr = String(questionIndex);
        const newRetriesLeft = typeof result.retries_left === "number" ? result.retries_left : 0;
        document.querySelectorAll(`.btn-try-again[data-question-index="${qIdxStr}"]`).forEach((b) => {
          b.setAttribute("data-retries-left", String(newRetriesLeft));
          if (newRetriesLeft <= 0) {
            const bar = b.closest(".retry-action-bar");
            if (bar) {
              bar.innerHTML = `
                <span class="badge bg-secondary-subtle text-secondary border rounded-pill px-3 py-1 small">
                  <i class="fa-solid fa-ban me-1"></i> Max retries reached (2/2)
                </span>
              `;
            }
          } else {
            b.innerHTML = `<i class="fa-solid fa-rotate-left me-1"></i> Try Again (${newRetriesLeft} ${newRetriesLeft === 1 ? 'retry' : 'retries'} left)`;
          }
        });

        // Restore active question index to next pending question if applicable
        const prevIndex = chatForm.getAttribute("data-previous-active-index");
        if (prevIndex !== null && !result.completed) {
          chatForm.setAttribute("data-question-index", prevIndex);
          chatForm.removeAttribute("data-previous-active-index");
        } else if (result.next_index !== undefined && !result.completed) {
          chatForm.setAttribute("data-question-index", String(result.next_index));
        }

        resetInputs();
        if (typeof showToast === "function") {
          showToast(`Retry evaluation recorded (Attempt ${result.attempt_number || 2}). See comparison above.`);
        }
      } else if (result.completed) {
        stopQuestionTimer();
        clearAllDraftsForThisSession();
        if (interviewTimerBar) {
          interviewTimerBar.classList.add("d-none");
        }
        let completionSummaryHtml = "<b>Congratulations! You have completed all mock interview questions.</b><br/>Please review your performance summary and export your transcript.";
        if (result.summary && (result.summary.strengths?.length || result.summary.weak_areas?.length)) {
          const strengths = result.summary.strengths || [];
          const weakAreas = result.summary.weak_areas || result.summary.improvements || [];
          completionSummaryHtml += `
            <div class="card border rounded-3 p-3 my-3 bg-white text-start shadow-xs">
              <h6 class="fw-bold text-dark mb-2"><i class="fa-solid fa-award text-primary me-2"></i>Performance Summary: Strengths &amp; Targeted Focus Areas</h6>
              <div class="row g-3">
                <div class="col-md-6">
                  <span class="small fw-bold text-success d-block mb-1"><i class="fa-solid fa-circle-check me-1"></i>Key Strengths:</span>
                  <ul class="small ps-3 text-secondary mb-0">
                    ${strengths.map(s => `<li>${escapeHtml(s)}</li>`).join("")}
                  </ul>
                </div>
                <div class="col-md-6 border-start-md">
                  <span class="small fw-bold text-danger d-block mb-1"><i class="fa-solid fa-triangle-exclamation me-1"></i>Areas for Improvement (Weak Areas):</span>
                  <ul class="small ps-3 text-secondary mb-0">
                    ${weakAreas.map(w => `<li>${escapeHtml(w)}</li>`).join("")}
                  </ul>
                </div>
              </div>
            </div>
          `;
        }
        appendChatBubble(completionSummaryHtml, "agent");
        resetInputs(true);
        document.getElementById("btnBackToDashboard")?.classList.remove("btn-outline-secondary");
        document.getElementById("btnBackToDashboard")?.classList.add("btn-primary");

        if (result.summary) {
          showCompletionModal(result.summary);
        }
      } else {
        // Move to next question with TTS vocalization
        const nextQ = result.next_question;
        setTimeout(() => {
          const nextBubbleHtml = `
            <div class="d-flex justify-content-between align-items-center mb-2 pb-1 border-bottom">
              <span class="badge bg-primary text-white rounded-pill px-3 py-1 shadow-sm">
                <i class="fa-solid fa-play me-1"></i> Active Question ${nextQ.index + 1} &bull; ${nextQ.type}
              </span>
              <div class="d-flex align-items-center gap-1">
                <button type="button" class="btn btn-sm btn-outline-warning btn-bookmark-interview-q py-0 px-2 rounded-pill" title="Bookmark question" aria-label="Bookmark question" data-question-id="q-${nextQ.index}" data-question="${nextQ.question.replace(/"/g, '&quot;')}" data-category="${nextQ.type || 'Technical'}">
                  <i class="fa-regular fa-bookmark"></i> <span class="d-none d-sm-inline">Save</span>
                </button>
                <button type="button" class="btn btn-sm btn-outline-primary btn-tts py-0 px-2 rounded-pill" title="Read question aloud" data-tts="${nextQ.question.replace(/"/g, '&quot;')}">
                  <i class="fa-solid fa-volume-high me-1"></i> Listen
                </button>
              </div>
            </div>
            <div class="fw-semibold text-dark fs-6 lh-base">${nextQ.question}</div>
            ${nextQ.target_requirement ? `<div class="mt-2 pt-2 border-top small text-secondary jd-target-requirement-badge"><span class="badge bg-info-subtle text-info-emphasis border border-info-subtle me-1">${nextQ.requirement_category || "JD Requirement"}</span><strong>Targets JD Requirement:</strong> ${nextQ.target_requirement}</div>` : ""}
          `;
          const newBubble = appendChatBubble(nextBubbleHtml, "question");
          chatForm.setAttribute("data-question-index", nextQ.index);
          chatForm.setAttribute("data-question-type", nextQ.type || "Technical");
          resetInputs();
          restoreCurrentDraft();

          // Start timer for next question if timed mode is enabled (#431)
          if (isTimedMode) {
            startQuestionTimer(nextQ.type || "Technical");
          }

          // Auto-read question aloud if toggle is checked
          if (toggleAutoTTS && toggleAutoTTS.checked) {
            const newTtsBtn = newBubble.querySelector(".btn-tts");
            speakQuestionText(nextQ.question, newTtsBtn);
          }
        }, 1000);
      }

    } catch (err) {
      loaderBubble.remove();
      appendChatBubble("Could not evaluate response. Check your network connection or API configs.", "agent");
      resetInputs();
    }
  });

  let chatAnnouncerTimeout = null;
  function announceToScreenReader(message) {
    const announcer = document.getElementById("interviewLiveAnnouncer");
    if (!announcer || !message) return;
    if (chatAnnouncerTimeout) clearTimeout(chatAnnouncerTimeout);
    announcer.textContent = "";
    chatAnnouncerTimeout = setTimeout(() => {
      announcer.textContent = message;
    }, 30);
  }

  function appendChatBubble(text, sender) {
    const bubble = document.createElement("div");
    bubble.className = `chat-bubble chat-bubble-${sender} fade-in`;
    bubble.setAttribute("role", "article");
    bubble.innerHTML = text;
    chatContainer.appendChild(bubble);
    chatContainer.scrollTop = chatContainer.scrollHeight;

    // Announce new interviewer messages, questions, and feedback via external aria-live region (#1494)
    const tempDiv = document.createElement("div");
    tempDiv.innerHTML = text;
    const plainText = (tempDiv.textContent || tempDiv.innerText || "").replace(/\s+/g, " ").trim();
    if (sender !== "user" && plainText) {
      const prefix = sender === "question" ? "New question: " : "Agent feedback: ";
      announceToScreenReader(prefix + plainText);
    }

    return bubble;
  }

  function resetInputs(disableAll = false) {
    answerInput.disabled = disableAll;
    submitBtn.disabled = disableAll;
    submitBtn.innerHTML = "Submit Answer";
    if (!disableAll) {
      try {
        answerInput.focus({ preventScroll: true });
      } catch (e) {
        answerInput.focus();
      }
    }
  }

  function renderEvaluationDetails(evaluation, totalAnswered) {
    if (evaluationPanel) {
      evaluationPanel.classList.remove("d-none");
    }

    // Gauges
    const conf = evaluation.confidence_score || 0;
    const comm = evaluation.communication_score || 0;
    const tech = evaluation.technical_accuracy || 0;
    const verbal = evaluation.verbal_clarity_score || comm || 0;

    const confScoreEl = document.getElementById("confScore");
    const confBarEl = document.getElementById("confBar");
    if (confScoreEl) confScoreEl.innerText = `${conf}%`;
    if (confBarEl) confBarEl.style.width = `${conf}%`;

    const commScoreEl = document.getElementById("commScore");
    const commBarEl = document.getElementById("commBar");
    if (commScoreEl) commScoreEl.innerText = `${comm}%`;
    if (commBarEl) commBarEl.style.width = `${comm}%`;

    const techScoreEl = document.getElementById("techScore");
    const techBarEl = document.getElementById("techBar");
    if (techScoreEl) techScoreEl.innerText = `${tech}%`;
    if (techBarEl) techBarEl.style.width = `${tech}%`;

    const verbalScoreEl = document.getElementById("verbalScore");
    const verbalBarEl = document.getElementById("verbalBar");
    if (verbalScoreEl) verbalScoreEl.innerText = `${verbal}%`;
    if (verbalBarEl) verbalBarEl.style.width = `${verbal}%`;

    // Verbal indicators card
    const fillerWordsText = document.getElementById("fillerWordsText");
    if (fillerWordsText) {
      if (evaluation.filler_words_detected && evaluation.filler_words_detected.length > 0) {
        fillerWordsText.innerText = `${evaluation.filler_word_count || evaluation.filler_words_detected.length} (${evaluation.filler_words_detected.join(", ")})`;
      } else {
        fillerWordsText.innerText = "None detected (Clean pacing)";
      }
    }

    const starStructureText = document.getElementById("starStructureText");
    if (starStructureText) {
      starStructureText.innerText = evaluation.star_method_analysis?.feedback || "Structured response recorded";
    }

    // Render Behavioral STAR Story Breakdown Card
    const starEval = evaluation.star_evaluation || (evaluation.star_method_analysis ? {
      star_score: evaluation.star_score || 75,
      situation: { present: evaluation.star_method_analysis.situation_present ?? true, score: 75, excerpt: "" },
      task: { present: evaluation.star_method_analysis.task_present ?? true, score: 75, excerpt: "" },
      action: { present: evaluation.star_method_analysis.action_present ?? true, score: 80, excerpt: "" },
      result: { present: evaluation.star_method_analysis.result_present ?? true, score: 70, excerpt: "" },
      non_verbal_composure: { eye_contact_score: 85, eye_contact_status: "Good Focus", composure_score: 85, composure_rating: "Confident" },
      coaching: { suggested_star_rewrite: evaluation.star_method_analysis.feedback || "" },
    } : null);

    if (starEval) {
      const starCard = document.getElementById("starBreakdownCard");
      if (starCard) starCard.classList.remove("d-none");

      const overallBadge = document.getElementById("starOverallScoreBadge");
      if (overallBadge) {
        const sScore = starEval.star_score ?? 75;
        overallBadge.textContent = `STAR: ${sScore}/100`;
        overallBadge.className = `badge rounded-pill px-2 py-1 small ${sScore >= 75 ? "bg-success" : (sScore >= 50 ? "bg-warning text-dark" : "bg-danger")}`;
      }

      function updateStarPill(prefix, dataBlock) {
        const pill = document.getElementById(`pill${prefix}`);
        const scoreEl = document.getElementById(`score${prefix}`);
        const excerptEl = document.getElementById(`excerpt${prefix}`);
        if (!pill || !scoreEl) return;

        const score = dataBlock ? (dataBlock.score ?? 50) : 50;
        const present = dataBlock ? dataBlock.present : false;
        scoreEl.textContent = `${score}%`;

        pill.classList.remove("passed", "needs-work", "missing");
        if (score >= 75 && present) {
          pill.classList.add("passed");
        } else if (score >= 50) {
          pill.classList.add("needs-work");
        } else {
          pill.classList.add("missing");
        }

        if (excerptEl && dataBlock) {
          excerptEl.textContent = dataBlock.excerpt || dataBlock.feedback || "Identified";
          excerptEl.title = dataBlock.feedback || "";
        }
      }

      updateStarPill("Situation", starEval.situation);
      updateStarPill("Task", starEval.task);
      updateStarPill("Action", starEval.action);
      updateStarPill("Result", starEval.result);

      // Non-verbal telemetry summary
      const starEye = document.getElementById("starEyeSummary");
      const starComp = document.getElementById("starComposureSummary");
      const nv = starEval.non_verbal_composure || {};
      if (starEye) {
        const eScore = nv.eye_contact_score ?? 85;
        starEye.textContent = `${eScore}% (${nv.eye_contact_status || (eScore >= 75 ? "Good Focus" : "Intermittent")})`;
      }
      if (starComp) {
        const cScore = nv.composure_score ?? 85;
        starComp.textContent = `${cScore}% (${nv.composure_rating || (cScore >= 75 ? "Steady" : "Moderate")})`;
      }

      // Model STAR Rewrite
      const rewriteText = document.getElementById("starModelRewriteText");
      if (rewriteText && starEval.coaching && starEval.coaching.suggested_star_rewrite) {
        rewriteText.textContent = starEval.coaching.suggested_star_rewrite;
      }
    }

    // Progress updates
    const totalQuestions = parseInt(chatForm.getAttribute("data-total-questions")) || 15;
    const progPercent = totalQuestions > 0 ? Math.round((totalAnswered / totalQuestions) * 100) : 0;
    const progressTextEl = document.getElementById("interviewProgressText");
    const progressBarEl = document.getElementById("interviewProgressBar");
    if (progressTextEl) progressTextEl.innerText = `${totalAnswered}/${totalQuestions} Questions Answered (${progPercent}%)`;
    if (progressBarEl) progressBarEl.style.width = `${progPercent}%`;

    // Timing indicator badge (#431)
    const evalTimingBadge = document.getElementById("evalTimingBadge");
    const evalTimingText = document.getElementById("evalTimingText");
    const timeDisplay = evaluation.time_display || "";
    if (evalTimingBadge && evalTimingText) {
      if (timeDisplay) {
        evalTimingText.innerText = timeDisplay.charAt(0).toUpperCase() + timeDisplay.slice(1);
        evalTimingBadge.classList.remove("d-none");
      } else {
        evalTimingBadge.classList.add("d-none");
      }
    }

    // Enable Download Transcript buttons after at least one answer has been submitted (#161)
    if (totalAnswered > 0) {
      enableDownloadTranscriptButtons();
    }
  }

  function enableDownloadTranscriptButtons() {
    const btnDownload = document.getElementById("btnDownloadTranscript");
    if (btnDownload) {
      btnDownload.classList.remove("disabled");
      btnDownload.removeAttribute("aria-disabled");
      btnDownload.removeAttribute("tabindex");
    }
    const btnDropdown = document.getElementById("btnDownloadTranscriptDropdown");
    if (btnDropdown) {
      btnDropdown.classList.remove("disabled");
      btnDropdown.removeAttribute("disabled");
      btnDropdown.removeAttribute("aria-disabled");
    }
    const sideBtn = document.getElementById("sideBtnDownloadTranscript");
    if (sideBtn) {
      sideBtn.classList.remove("d-none");
    }
  }

  function showCompletionModal(summary) {
    const modalEl = document.getElementById("completionModal");
    if (!modalEl || typeof bootstrap === "undefined") return;

    const overallScoreEl = document.getElementById("modalOverallScore");
    const verdictBadge = document.getElementById("modalVerdictBadge");
    const feedbackEl = document.getElementById("modalSummaryFeedback");
    const hrScoreEl = document.getElementById("modalHrScore");
    const techScoreEl = document.getElementById("modalTechScore");
    const behScoreEl = document.getElementById("modalBehScore");

    if (overallScoreEl) overallScoreEl.innerText = summary.overall_score || "0";
    if (verdictBadge) verdictBadge.innerText = summary.readiness_verdict || "Completed";
    if (feedbackEl && summary.summary_feedback) feedbackEl.innerText = summary.summary_feedback;

    const cats = summary.category_scores || {};
    if (hrScoreEl && cats.HR) hrScoreEl.innerText = `${cats.HR.average_score}%`;
    if (techScoreEl && cats.Technical) techScoreEl.innerText = `${cats.Technical.average_score}%`;
    if (behScoreEl && cats.Behavioral) behScoreEl.innerText = `${cats.Behavioral.average_score}%`;

    // Also populate inline completed scorecard if present
    const scorecardTech = document.getElementById("scorecardTechScore");
    const scorecardComm = document.getElementById("scorecardCommScore");
    const scorecardClarity = document.getElementById("scorecardClarityScore");
    const barTech = document.getElementById("progressBarTech");
    const barComm = document.getElementById("progressBarComm");
    const barClarity = document.getElementById("progressBarClarity");

    const tScore = cats.Technical ? Math.round(cats.Technical.average_score) : Math.round(summary.overall_score || 0);
    const cScore = cats.HR ? Math.round(cats.HR.average_score) : Math.round(summary.overall_score || 0);
    const clarScore = summary.verbal_metrics ? Math.round(summary.verbal_metrics.average_verbal_clarity || 0) : cScore;

    if (scorecardTech) scorecardTech.innerText = `${tScore}%`;
    if (barTech) barTech.style.width = `${tScore}%`;
    if (scorecardComm) scorecardComm.innerText = `${cScore}%`;
    if (barComm) barComm.style.width = `${cScore}%`;
    if (scorecardClarity) scorecardClarity.innerText = `${clarScore}%`;
    if (barClarity) barClarity.style.width = `${clarScore}%`;

    // Display Verbal Performance Metrics in Modal if available
    const modalVerbalStatsCard = document.getElementById("modalVerbalStatsCard");
    const modalVerbalClarity = document.getElementById("modalVerbalClarity");
    const modalTotalFillers = document.getElementById("modalTotalFillers");
    const modalStarRate = document.getElementById("modalStarRate");

    if (summary.verbal_metrics && modalVerbalStatsCard) {
      modalVerbalStatsCard.classList.remove("d-none");
      if (modalVerbalClarity) modalVerbalClarity.innerText = `${summary.verbal_metrics.average_verbal_clarity}%`;
      if (modalTotalFillers) modalTotalFillers.innerText = `${summary.verbal_metrics.total_filler_words}`;
      if (modalStarRate) modalStarRate.innerText = `${summary.verbal_metrics.star_adherence_rate}`;
    }

    // Display Timed Mode Pacing Metrics in Modal if available (#431)
    const modalTimingStatsCard = document.getElementById("modalTimingStatsCard");
    const modalTimedCount = document.getElementById("modalTimedCount");
    const modalAvgAnswerTime = document.getElementById("modalAvgAnswerTime");
    const modalWithinLimitRate = document.getElementById("modalWithinLimitRate");

    if (summary.timing_summary && summary.timing_summary.total_timed_questions > 0 && modalTimingStatsCard) {
      modalTimingStatsCard.classList.remove("d-none");
      if (modalTimedCount) modalTimedCount.innerText = `${summary.timing_summary.total_timed_questions}`;
      if (modalAvgAnswerTime) modalAvgAnswerTime.innerText = `${summary.timing_summary.formatted_avg_time || "--"}`;
      if (modalWithinLimitRate) modalWithinLimitRate.innerText = `${summary.timing_summary.within_limit_percentage}%`;
    } else if (modalTimingStatsCard) {
      modalTimingStatsCard.classList.add("d-none");
    }

    // Populate Comprehensive Competency Breakdown (#267)
    const compBreakdown = summary.competency_breakdown || {};
    const comps = compBreakdown.competencies || {};

    const bTechScore = document.getElementById("breakdownTechScore");
    const bTechRating = document.getElementById("breakdownTechRating");
    const bCommScore = document.getElementById("breakdownCommScore");
    const bCommRating = document.getElementById("breakdownCommRating");
    const bProbScore = document.getElementById("breakdownProbScore");
    const bProbRating = document.getElementById("breakdownProbRating");
    const bRelScore = document.getElementById("breakdownRelScore");
    const bRelRating = document.getElementById("breakdownRelRating");

    if (bTechScore && comps["Technical Knowledge"]) {
      bTechScore.innerText = `${comps["Technical Knowledge"].score}%`;
      if (bTechRating) bTechRating.innerText = comps["Technical Knowledge"].rating;
    }
    if (bCommScore && comps["Communication"]) {
      bCommScore.innerText = `${comps["Communication"].score}%`;
      if (bCommRating) bCommRating.innerText = comps["Communication"].rating;
    }
    if (bProbScore && comps["Problem-Solving"]) {
      bProbScore.innerText = `${comps["Problem-Solving"].score}%`;
      if (bProbRating) bProbRating.innerText = comps["Problem-Solving"].rating;
    }
    if (bRelScore && comps["Answer Relevance"]) {
      bRelScore.innerText = `${comps["Answer Relevance"].score}%`;
      if (bRelRating) bRelRating.innerText = comps["Answer Relevance"].rating;
    }

    const strengthsList = document.getElementById("modalStrengthsList");
    const resolvedStrengths = summary.strengths?.length ? summary.strengths : compBreakdown.strengths;
    if (strengthsList && resolvedStrengths?.length) {
      strengthsList.innerHTML = resolvedStrengths.map((s) => `<li>${escapeHtml(s)}</li>`).join("");
    }
    const improvementsList = document.getElementById("modalImprovementsList");
    const resolvedImprovements = summary.weak_areas?.length ? summary.weak_areas : (summary.improvements?.length ? summary.improvements : compBreakdown.improvements);
    if (improvementsList && resolvedImprovements?.length) {
      improvementsList.innerHTML = resolvedImprovements.map((i) => `<li>${escapeHtml(i)}</li>`).join("");
    }

    const bsModal = new bootstrap.Modal(modalEl);
    bsModal.show();
  }
}

/**
 * Enables copying single-week roadmap tasks and exporting the complete 6-week
 * preparation schedule as a structured Markdown file for study notes or Notion.
 */
function initRoadmapExport() {
  const container = document.getElementById("dashboardContainer");
  if (!container) return;

  const companyName = container.getAttribute("data-company") || "Placement Target";

  // 1. Copy individual week tasks
  document.querySelectorAll(".copy-week-btn").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.preventDefault();
      const card = btn.closest(".week-card");
      if (!card) return;

      const weekTitle = btn.getAttribute("data-week-name") || "Week";
      const hours = card.querySelector(".badge")?.innerText || "";
      let md = `### ${weekTitle} (${hours})\n\n`;

      const appendSection = (heading, selector) => {
        const items = card.querySelectorAll(selector);
        if (items.length > 0) {
          md += `#### ${heading}:\n`;
          items.forEach((item) => {
            const text = item.innerText.trim();
            if (text) md += `- [ ] ${text}\n`;
          });
          md += "\n";
        }
      };

      appendSection("Topics to Learn", ".roadmap-task-check[data-task-id*='_top_'] + span");
      appendSection("Coding Practice", ".roadmap-task-check[data-task-id*='_code_'] + span");
      appendSection("Micro Projects", ".roadmap-task-check[data-task-id*='_proj_'] + span");
      appendSection("Interview Prep Questions", ".roadmap-task-check[data-task-id*='_q_'] + span");

      const rev = card.querySelector(".border-top p")?.innerText.trim();
      if (rev) {
        md += `#### Revision Tasks:\n${rev}\n\n`;
      }

      try {
        await navigator.clipboard.writeText(md);
        const originalHtml = btn.innerHTML;
        btn.innerHTML = '<i class="fa-solid fa-check text-success me-1"></i> Copied!';
        btn.classList.add("btn-success-subtle");
        setTimeout(() => {
          btn.innerHTML = originalHtml;
          btn.classList.remove("btn-success-subtle");
        }, 2000);
      } catch (err) {
        console.warn("Clipboard copy failed, fallback prompted:", err);
      }
    });
  });

  // 2. Export full 6-week study plan as a Markdown file
  const exportBtn = document.getElementById("btnExportRoadmapMarkdown");
  if (exportBtn) {
    exportBtn.addEventListener("click", () => {
      let fullMd = `# 6-Week Placement Preparation Roadmap\n`;
      fullMd += `**Target Company:** ${companyName}\n`;
      fullMd += `**Generated by:** AI Campus Placement Agent\n\n`;
      fullMd += `---\n\n`;

      document.querySelectorAll(".week-card").forEach((card) => {
        const title = card.querySelector("h5")?.innerText.trim() || "Week";
        const hours = card.querySelector(".badge")?.innerText.trim() || "";
        fullMd += `## ${title} (${hours})\n\n`;

        const appendSection = (heading, selector) => {
          const items = card.querySelectorAll(selector);
          if (items.length > 0) {
            fullMd += `### ${heading}:\n`;
            items.forEach((item) => {
              const text = item.innerText.trim();
              if (text) fullMd += `- [ ] ${text}\n`;
            });
            fullMd += "\n";
          }
        };

        appendSection("Topics to Learn", ".roadmap-task-check[data-task-id*='_top_'] + span");
        appendSection("Coding Practice Tasks", ".roadmap-task-check[data-task-id*='_code_'] + span");
        appendSection("Micro Projects", ".roadmap-task-check[data-task-id*='_proj_'] + span");
        appendSection("Interview Prep Questions", ".roadmap-task-check[data-task-id*='_q_'] + span");

        const rev = card.querySelector(".border-top p")?.innerText.trim();
        if (rev) {
          fullMd += `### Revision Tasks:\n${rev}\n\n`;
        }
        fullMd += `---\n\n`;
      });

      const blob = new Blob([fullMd], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `Study_Plan_${companyName.replace(/[^a-zA-Z0-9_-]/g, "_")}.md`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    });
  }

  // 3. Export study plan to iCalendar (.ics) file (#647)
  const calendarModal = document.getElementById("roadmapCalendarModal");
  const startDateInput = document.getElementById("calendarStartDate");
  const radioTimed = document.getElementById("calendarTypeTimed");
  const radioAllDay = document.getElementById("calendarTypeAllDay");
  const timedContainer = document.getElementById("calendarTimedOptionsContainer");
  const downloadCalendarBtn = document.getElementById("btnDownloadRoadmapCalendar");

  const setDefaultStartDate = () => {
    if (startDateInput && !startDateInput.value) {
      const tomorrow = new Date();
      tomorrow.setDate(tomorrow.getDate() + 1);
      const yyyy = tomorrow.getFullYear();
      const mm = String(tomorrow.getMonth() + 1).padStart(2, "0");
      const dd = String(tomorrow.getDate()).padStart(2, "0");
      startDateInput.value = `${yyyy}-${mm}-${dd}`;
      startDateInput.min = new Date().toISOString().split("T")[0];
    }
  };

  if (calendarModal) {
    calendarModal.addEventListener("show.bs.modal", setDefaultStartDate);
  }
  setDefaultStartDate();

  if (radioTimed && radioAllDay && timedContainer) {
    const updateTimedVisibility = () => {
      timedContainer.style.display = radioAllDay.checked ? "none" : "";
    };
    radioTimed.addEventListener("change", updateTimedVisibility);
    radioAllDay.addEventListener("change", updateTimedVisibility);
  }

  if (downloadCalendarBtn) {
    downloadCalendarBtn.addEventListener("click", () => {
      const analysisId = container.getAttribute("data-analysis-id") || "";
      const startDate = startDateInput ? startDateInput.value : "";
      const isAllDay = radioAllDay && radioAllDay.checked ? "1" : "0";
      const studyTimeInput = document.getElementById("calendarStudyTime");
      const durationSelect = document.getElementById("calendarDurationSelect");
      const studyTime = studyTimeInput ? studyTimeInput.value : "19:00";
      const duration = durationSelect ? durationSelect.value : "60";

      const queryParams = new URLSearchParams({
        start_date: startDate,
        all_day: isAllDay,
        study_time: studyTime,
        duration: duration,
      });

      const exportUrl = analysisId
        ? `/api/analysis/${encodeURIComponent(analysisId)}/roadmap/calendar.ics?${queryParams.toString()}`
        : `/api/roadmap/calendar.ics?${queryParams.toString()}`;

      // Trigger file download
      const tempLink = document.createElement("a");
      tempLink.href = exportUrl;
      tempLink.setAttribute("download", `placement-roadmap-${companyName.replace(/[^a-zA-Z0-9_-]/g, "_")}.ics`);
      document.body.appendChild(tempLink);
      tempLink.click();
      document.body.removeChild(tempLink);

      // Feedback state
      const originalHtml = downloadCalendarBtn.innerHTML;
      downloadCalendarBtn.innerHTML = '<i class="fa-solid fa-check me-1"></i> Downloaded!';
      downloadCalendarBtn.classList.replace("btn-success", "btn-outline-success");
      setTimeout(() => {
        downloadCalendarBtn.innerHTML = originalHtml;
        downloadCalendarBtn.classList.replace("btn-outline-success", "btn-success");
      }, 2500);
    });
  }
}

/**
 * Multi-Version Resume Comparison & Longitudinal Progress Tracker
 * - Initializes Chart.js line/area chart showing ATS Score, Job Match %, and Skill Gaps over time
 * - Supports theme-reactive colors for gridlines and text
 * - Manages interactive side-by-side diff modal and dynamic baseline selection
 */
function initProgressTracker() {
  const trackerCard = document.getElementById("progressTrackerCard");
  if (!trackerCard) return;

  const trendRaw = trackerCard.getAttribute("data-trend");
  let trendData = null;
  try {
    trendData = trendRaw ? JSON.parse(trendRaw) : null;
  } catch (err) {
    console.warn("Could not parse trend data for Chart.js:", err);
  }

  // 1. Initialize Chart.js longitudinal trend chart
  const canvas = document.getElementById("progressTrendChart");
  if (canvas && window.Chart && trendData && Array.isArray(trendData.labels) && trendData.labels.length > 0) {
    const isDark = document.documentElement.getAttribute("data-bs-theme") === "dark";
    const tokens = getChartThemeTokens ? getChartThemeTokens(isDark) : {
      textColor: isDark ? "#f0f2f5" : "#1f1f1f",
      gridColor: isDark ? "rgba(255, 255, 255, 0.12)" : "rgba(0, 0, 0, 0.08)",
      surfaceBg: isDark ? "#1e2022" : "#ffffff",
      borderColor: isDark ? "#444746" : "#dadce0",
    };

    const ctx = canvas.getContext("2d");
    const progressChart = new window.Chart(ctx, {
      type: "line",
      data: {
        labels: trendData.labels,
        datasets: [
          {
            label: "ATS Profile Score",
            data: trendData.ats_scores,
            borderColor: OKABE_ITO.blue,
            backgroundColor: "rgba(0, 114, 178, 0.12)",
            fill: true,
            tension: 0.35,
            borderWidth: 2.5,
            pointRadius: 6,
            pointHoverRadius: 8,
            pointBackgroundColor: OKABE_ITO.blue,
            pointBorderColor: "#ffffff",
            pointStyle: "circle",
            borderDash: [],
            yAxisID: "y"
          },
          {
            label: "Job Match %",
            data: trendData.match_scores,
            borderColor: OKABE_ITO.bluishGreen,
            backgroundColor: "rgba(0, 158, 115, 0.12)",
            fill: true,
            tension: 0.35,
            borderWidth: 2.5,
            pointRadius: 6,
            pointHoverRadius: 8,
            pointBackgroundColor: OKABE_ITO.bluishGreen,
            pointBorderColor: "#ffffff",
            pointStyle: "rectRot",
            borderDash: [6, 4],
            yAxisID: "y"
          },
          {
            label: "Skill Gaps Count",
            data: trendData.gap_counts,
            borderColor: OKABE_ITO.vermilion,
            backgroundColor: "transparent",
            fill: false,
            tension: 0.3,
            borderWidth: 2.5,
            pointRadius: 6,
            pointHoverRadius: 8,
            pointBackgroundColor: OKABE_ITO.vermilion,
            pointBorderColor: "#ffffff",
            pointStyle: "triangle",
            borderDash: [3, 3],
            yAxisID: "y1"
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: {
          mode: "index",
          intersect: false
        },
        plugins: {
          legend: {
            position: "top",
            labels: {
              usePointStyle: true,
              boxWidth: 12,
              font: { size: 12, family: "'Outfit', sans-serif", weight: "500" },
              color: tokens.textColor,
              generateLabels: function (chart) {
                const markers = ["●", "◆", "▲"];
                return chart.data.datasets.map((ds, i) => ({
                  text: `${markers[i] || "■"} ${ds.label}`,
                  fillStyle: ds.borderColor,
                  strokeStyle: ds.borderColor,
                  pointStyle: ds.pointStyle,
                  datasetIndex: i,
                  fontColor: tokens.textColor,
                }));
              }
            }
          },
          tooltip: {
            backgroundColor: tokens.surfaceBg,
            titleColor: tokens.textColor,
            bodyColor: tokens.textColor,
            borderColor: tokens.borderColor,
            borderWidth: 1,
            padding: 10,
            callbacks: {
              title: function (items) {
                const idx = items[0].dataIndex;
                const date = trendData.dates && trendData.dates[idx] ? trendData.dates[idx] : "";
                const filename = trendData.filenames && trendData.filenames[idx] ? trendData.filenames[idx] : "";
                return `Iteration ${trendData.labels[idx]} (${date}) - ${filename}`;
              },
              label: function (context) {
                const markers = ["●", "◆", "▲"];
                const sym = markers[context.datasetIndex] || "■";
                const suffix = context.datasetIndex === 2 ? "" : "%";
                return ` ${sym} ${context.dataset.label}: ${context.raw}${suffix}`;
              }
            }
          }
        },
        scales: {
          x: {
            grid: { color: tokens.gridColor },
            ticks: { color: tokens.textColor, font: { family: "'Outfit', sans-serif" } }
          },
          y: {
            type: "linear",
            display: true,
            position: "left",
            min: 0,
            max: 100,
            grid: { color: tokens.gridColor },
            ticks: {
              color: tokens.textColor,
              callback: val => `${val}%`,
              font: { family: "'Outfit', sans-serif" }
            }
          },
          y1: {
            type: "linear",
            display: true,
            position: "right",
            min: 0,
            suggestedMax: 8,
            grid: { drawOnChartArea: false },
            ticks: {
              color: OKABE_ITO.vermilion,
              precision: 0,
              font: { family: "'Outfit', sans-serif", weight: "600" }
            }
          }
        }
      }
    });

    // Theme toggle listener to update chart colors
    const observer = new MutationObserver(() => {
      const darkNow = document.documentElement.getAttribute("data-bs-theme") === "dark";
      const newTokens = getChartThemeTokens ? getChartThemeTokens(darkNow) : {
        textColor: darkNow ? "#f0f2f5" : "#1f1f1f",
        gridColor: darkNow ? "rgba(255, 255, 255, 0.12)" : "rgba(0, 0, 0, 0.08)",
      };

      if (progressChart) {
        progressChart.options.scales.x.ticks.color = newTokens.textColor;
        progressChart.options.scales.x.grid.color = newTokens.gridColor;
        progressChart.options.scales.y.ticks.color = newTokens.textColor;
        progressChart.options.scales.y.grid.color = newTokens.gridColor;
        progressChart.options.plugins.legend.labels.color = newTokens.textColor;
        progressChart.update();
      }
    });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-bs-theme"] });
  }

  // 2. Interactive side-by-side diff modal dropdown switcher
  const diffModal = document.getElementById("versionDiffModal");
  const selectBaseline = document.getElementById("selectDiffBaseline");
  const diffLoadingSpinner = document.getElementById("diffLoadingSpinner");
  const diffContentArea = document.getElementById("diffContentArea");

  if (diffModal && selectBaseline) {
    const currentAnalysisId = diffModal.getAttribute("data-current-id");

    selectBaseline.addEventListener("change", async () => {
      const baselineId = selectBaseline.value;
      if (!baselineId || !currentAnalysisId) return;

      if (diffLoadingSpinner) diffLoadingSpinner.classList.remove("d-none");
      if (diffContentArea) diffContentArea.classList.add("opacity-25");

      try {
        const response = await fetch(`/api/progress/diff/${baselineId}/${currentAnalysisId}`);
        const data = await response.json();

        if (data.status === "success" && data.diff) {
          renderDiffModalContent(data.diff);
        }
      } catch (err) {
        console.error("Failed to fetch version diff comparison:", err);
      } finally {
        if (diffLoadingSpinner) diffLoadingSpinner.classList.add("d-none");
        if (diffContentArea) diffContentArea.classList.remove("opacity-25");
      }
    });
  }

  function renderDiffModalContent(diff) {
    const a = diff.version_a || {};
    const b = diff.version_b || {};
    const d = diff.delta || {};

    const aTitle = document.getElementById("diffVersionATitle");
    const aScore = document.getElementById("diffVersionAScore");
    const aKeywords = document.getElementById("diffVersionAKeywords");
    const aMissing = document.getElementById("diffVersionAMissing");
    const aGaps = document.getElementById("diffVersionAGaps");

    const bTitle = document.getElementById("diffVersionBTitle");
    const bScore = document.getElementById("diffVersionBScore");
    const bNewKeywords = document.getElementById("diffVersionBNewKeywords");
    const bResolvedGaps = document.getElementById("diffVersionBResolvedGaps");
    const bKeywords = document.getElementById("diffVersionBKeywords");

    if (aTitle) aTitle.innerHTML = `<i class="fa-solid fa-clock-rotate-left me-1"></i> Version ${a.version_number} (Baseline)`;
    if (aScore) aScore.innerText = `ATS: ${a.ats_score}/100`;

    if (aKeywords) {
      aKeywords.innerHTML = "";
      const kwList = Array.isArray(a.keywords_found) ? a.keywords_found : [];
      if (kwList.length > 0) {
        kwList.forEach(k => {
          const span = document.createElement("span");
          span.className = "badge bg-white text-secondary border rounded-pill";
          span.innerText = k;
          aKeywords.appendChild(span);
        });
      } else {
        aKeywords.innerHTML = '<span class="text-muted small">None recorded</span>';
      }
    }

    if (aMissing) {
      aMissing.innerHTML = "";
      const mList = Array.isArray(a.keywords_missing) ? a.keywords_missing : [];
      if (mList.length > 0) {
        mList.forEach(k => {
          const span = document.createElement("span");
          span.className = "badge bg-danger-subtle text-danger border border-danger-subtle rounded-pill";
          span.innerText = k;
          aMissing.appendChild(span);
        });
      } else {
        aMissing.innerHTML = '<span class="text-muted small">None</span>';
      }
    }

    if (aGaps) {
      aGaps.innerHTML = "";
      const gList = Array.isArray(a.skill_gaps) ? a.skill_gaps : [];
      gList.forEach(g => {
        const div = document.createElement("div");
        div.className = "text-secondary mb-1";
        div.innerHTML = `<i class="fa-solid fa-circle-minus me-1 text-danger"></i> ${escapeHtml(g)}`;
        aGaps.appendChild(div);
      });
    }

    if (bTitle) bTitle.innerHTML = `<i class="fa-solid fa-star me-1"></i> Version ${b.version_number} (Active)`;
    if (bScore) bScore.innerText = `ATS: ${b.ats_score}/100`;

    if (bNewKeywords) {
      bNewKeywords.innerHTML = "";
      const newly = Array.isArray(d.newly_matched_keywords) ? d.newly_matched_keywords : [];
      if (newly.length > 0) {
        newly.forEach(k => {
          const span = document.createElement("span");
          span.className = "badge bg-success text-white rounded-pill";
          span.innerHTML = `<i class="fa-solid fa-plus me-1"></i>${escapeHtml(k)}`;
          bNewKeywords.appendChild(span);
        });
      } else {
        bNewKeywords.innerHTML = '<span class="text-muted small">No new keywords identified in this iteration</span>';
      }
    }

    if (bResolvedGaps) {
      bResolvedGaps.innerHTML = "";
      const resolved = Array.isArray(d.resolved_skill_gaps) ? d.resolved_skill_gaps : [];
      if (resolved.length > 0) {
        resolved.forEach(g => {
          const span = document.createElement("span");
          span.className = "badge bg-primary text-white rounded-pill";
          span.innerHTML = `<i class="fa-solid fa-check me-1"></i>${escapeHtml(g)}`;
          bResolvedGaps.appendChild(span);
        });
      } else {
        bResolvedGaps.innerHTML = '<span class="text-muted small">None resolved in this iteration</span>';
      }
    }

    if (bKeywords) {
      bKeywords.innerHTML = "";
      const bKw = Array.isArray(b.keywords_found) ? b.keywords_found : [];
      bKw.forEach(k => {
        const span = document.createElement("span");
        span.className = "badge bg-white text-dark border rounded-pill";
        span.innerText = k;
        bKeywords.appendChild(span);
      });
    }
  }

  function escapeHtml(str) {
    if (typeof str !== "string") str = String(str);
    return str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  // -------------------------------------------------------------
  // Share Profile URL Copy Handler
  // -------------------------------------------------------------
  const btnCopyShareUrl = document.getElementById("btnCopyShareUrl");
  const shareProfileUrl = document.getElementById("shareProfileUrl");
  if (btnCopyShareUrl && shareProfileUrl) {
    btnCopyShareUrl.addEventListener("click", () => {
      shareProfileUrl.select();
      shareProfileUrl.setSelectionRange(0, 99999);
      navigator.clipboard.writeText(shareProfileUrl.value).then(() => {
        const originalHtml = btnCopyShareUrl.innerHTML;
        btnCopyShareUrl.innerHTML = '<i class="fa-solid fa-check me-1"></i> Copied!';
        btnCopyShareUrl.classList.replace("btn-outline-primary", "btn-success");
        setTimeout(() => {
          btnCopyShareUrl.innerHTML = originalHtml;
          btnCopyShareUrl.classList.replace("btn-success", "btn-outline-primary");
        }, 2000);
      });
    });
  }
}

/**
 * Outreach & Cover Letter Pitch Generator
 * Handles tone switching, LLM / heuristic regeneration, 1-click clipboard copy,
 * interactive studio modal editing, and formatted download (.docx and .txt).
 */
function initOutreachGenerator() {
  const sectionCard = document.getElementById("outreachSectionCard");
  if (!sectionCard) return;

  const dashboardContainer = document.getElementById("dashboardContainer");
  const analysisId = dashboardContainer ? dashboardContainer.dataset.analysisId : "";
  const companyName = dashboardContainer ? dashboardContainer.dataset.company : "Company";

  // Elements
  const roleInput = document.getElementById("outreachRoleInput");
  const btnGenerate = document.getElementById("btnGenerateOutreach");
  const spinner = document.getElementById("outreachSpinner");
  const icon = document.getElementById("outreachIcon");

  const coverLetterContent = document.getElementById("coverLetterContent");
  const linkedinContent = document.getElementById("linkedinInmailContent");
  const coldEmailContent = document.getElementById("coldEmailContent");
  const subjectLinesContainer = document.getElementById("subjectLinesContainer");
  const keyHighlightsContainer = document.getElementById("keyHighlightsContainer");

  const btnDownloadDocx = document.getElementById("btnQuickDownloadDocx");
  const btnDownloadTxt = document.getElementById("btnQuickDownloadTxt");

  // Modal elements
  const modalEditor = document.getElementById("modalOutreachEditor");
  const modalWordCount = document.getElementById("modalWordCount");
  const btnModalCopy = document.getElementById("btnModalCopyText");
  const btnModalDocx = document.getElementById("btnModalDownloadDocx");
  const btnModalTxt = document.getElementById("btnModalDownloadTxt");

  // State
  let currentTone = "formal";
  let modalActiveSection = "cover_letter";
  const toneCache = {};

  // Parse initial outreach if rendered from server
  try {
    if (sectionCard.dataset.outreach) {
      const initial = JSON.parse(sectionCard.dataset.outreach);
      if (initial && typeof initial === "object") {
        currentTone = (initial.tone || "formal").toLowerCase();
        toneCache[currentTone] = initial;
      }
    }
  } catch (err) {
    console.warn("Could not parse initial outreach data:", err);
  }

  // Update Download Links
  function updateDownloadUrls() {
    const role = roleInput ? roleInput.value.trim() : "";
    if (btnDownloadDocx && analysisId) {
      btnDownloadDocx.href = `/api/outreach/${analysisId}/download?format=docx&tone=${currentTone}&role_title=${encodeURIComponent(role)}`;
    }
    if (btnDownloadTxt && analysisId) {
      btnDownloadTxt.href = `/api/outreach/${analysisId}/download?format=txt&tone=${currentTone}&role_title=${encodeURIComponent(role)}`;
    }
  }
  updateDownloadUrls();

  // Tone Buttons (Card)
  const toneButtons = document.querySelectorAll(".outreach-tone-btn");
  toneButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const selectedTone = btn.dataset.tone;
      if (selectedTone === currentTone && toneCache[selectedTone]) return;
      setTone(selectedTone, false);
    });
  });

  // Tone Buttons (Modal)
  const modalToneButtons = document.querySelectorAll(".modal-tone-btn");
  modalToneButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const selectedTone = btn.dataset.tone;
      setTone(selectedTone, false);
    });
  });

  function setTone(newTone, forceRegenerate) {
    currentTone = (newTone || "formal").toLowerCase();

    // Sync button styling
    toneButtons.forEach((b) => {
      if (b.dataset.tone === currentTone) {
        b.classList.add("btn-primary", "active");
        b.classList.remove("btn-outline-secondary");
      } else {
        b.classList.remove("btn-primary", "active");
        b.classList.add("btn-outline-secondary");
      }
    });

    modalToneButtons.forEach((b) => {
      if (b.dataset.tone === currentTone) {
        b.classList.add("btn-primary", "active");
        b.classList.remove("btn-outline-primary");
      } else {
        b.classList.remove("btn-primary", "active");
        b.classList.add("btn-outline-primary");
      }
    });

    // Update tone badges
    document.querySelectorAll(".outreach-active-tone-badge").forEach((badge) => {
      badge.textContent = `Tone: ${currentTone.charAt(0).toUpperCase() + currentTone.slice(1)}`;
    });

    updateDownloadUrls();

    if (!forceRegenerate && toneCache[currentTone]) {
      renderOutreach(toneCache[currentTone]);
    } else {
      generateOutreach(currentTone);
    }
  }

  // Regenerate button
  if (btnGenerate) {
    btnGenerate.addEventListener("click", () => {
      generateOutreach(currentTone);
    });
  }

  if (roleInput) {
    roleInput.addEventListener("change", () => {
      updateDownloadUrls();
    });
  }

  // Fetch Outreach from API
  async function generateOutreach(tone) {
    if (!analysisId) return;

    if (btnGenerate) {
      btnGenerate.disabled = true;
      if (spinner) spinner.classList.remove("d-none");
      if (icon) icon.classList.add("d-none");
    }

    try {
      const role = roleInput ? roleInput.value.trim() : "";
      const res = await fetch(`/api/generate-outreach/${analysisId}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tone: tone, role_title: role })
      });

      if (!res.ok) {
        throw new Error(`Generation failed with HTTP status ${res.status}`);
      }

      const data = await res.json();
      if (data.success && data.outreach) {
        toneCache[tone] = data.outreach;
        renderOutreach(data.outreach);
      }
    } catch (err) {
      console.error("Error generating outreach:", err);
    } finally {
      if (btnGenerate) {
        btnGenerate.disabled = false;
        if (spinner) spinner.classList.add("d-none");
        if (icon) icon.classList.remove("d-none");
      }
    }
  }

  function renderOutreach(outreach) {
    if (!outreach) return;

    if (coverLetterContent && outreach.cover_letter) {
      coverLetterContent.textContent = outreach.cover_letter;
    }
    if (linkedinContent && outreach.linkedin_inmail) {
      linkedinContent.textContent = outreach.linkedin_inmail;
    }
    if (coldEmailContent && outreach.cold_email) {
      coldEmailContent.textContent = outreach.cold_email;
    }

    // Render Subject Lines
    if (subjectLinesContainer && Array.isArray(outreach.subject_lines)) {
      subjectLinesContainer.innerHTML = outreach.subject_lines
        .map(
          (sl) => `
          <div class="list-group-item d-flex justify-content-between align-items-center border bg-white rounded-3 mb-2">
            <span class="small fw-medium text-dark"><i class="fa-regular fa-envelope me-2 text-primary"></i>${escapeHtml(sl)}</span>
            <button type="button" class="btn btn-sm btn-outline-secondary rounded-pill py-0 px-2 btn-copy-text" data-copy-value="${escapeHtml(sl)}" title="Copy Subject Line">
              <i class="fa-regular fa-copy"></i>
            </button>
          </div>`
        )
        .join("");
      attachCopyTextListeners();
    }

    // Render Key Highlights
    if (keyHighlightsContainer && Array.isArray(outreach.key_highlights)) {
      keyHighlightsContainer.innerHTML = outreach.key_highlights
        .map(
          (hl) => `
          <li class="p-2 bg-white rounded-3 border mb-2 small text-secondary d-flex align-items-start">
            <i class="fa-solid fa-check-circle text-success me-2 mt-1"></i>
            <span>${escapeHtml(hl)}</span>
          </li>`
        )
        .join("");
    }

    // Sync modal editor if open
    syncModalEditor();
  }

  // 1-Click Clipboard Copying
  function copyToClipboard(text, btn) {
    if (!text) return;
    navigator.clipboard.writeText(text).then(
      () => showCopyFeedback(btn),
      () => {
        // Fallback
        const ta = document.createElement("textarea");
        ta.value = text;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        showCopyFeedback(btn);
      }
    );
  }

  function showCopyFeedback(btn) {
    if (!btn) return;
    const origHtml = btn.innerHTML;
    const isPrimary = btn.classList.contains("btn-outline-primary") || btn.classList.contains("btn-primary");
    btn.innerHTML = '<i class="fa-solid fa-check me-1"></i> Copied!';
    if (isPrimary) {
      btn.classList.add("btn-success");
      btn.classList.remove("btn-outline-primary", "btn-primary");
    }
    setTimeout(() => {
      btn.innerHTML = origHtml;
      if (isPrimary) {
        btn.classList.remove("btn-success");
        btn.classList.add("btn-outline-primary");
      }
    }, 2000);
  }

  // Card Copy Buttons
  document.querySelectorAll(".btn-copy-outreach").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.copyTarget;
      const targetEl = document.getElementById(targetId);
      if (targetEl) {
        copyToClipboard(targetEl.textContent.trim(), btn);
      }
    });
  });

  function attachCopyTextListeners() {
    document.querySelectorAll(".btn-copy-text").forEach((btn) => {
      btn.removeEventListener("click", onCopyTextClick);
      btn.addEventListener("click", onCopyTextClick);
    });
  }
  function onCopyTextClick(e) {
    const btn = e.currentTarget;
    const val = btn.dataset.copyValue;
    if (val) copyToClipboard(val, btn);
  }
  attachCopyTextListeners();

  // -------------------------------------------------------------
  // Modal Studio Controller
  // -------------------------------------------------------------
  const modalEl = document.getElementById("outreachPreviewModal");
  if (modalEl) {
    modalEl.addEventListener("show.bs.modal", () => {
      syncModalEditor();
    });
  }

  const modalSectionTabs = document.querySelectorAll("#modalSectionTabs [data-modal-target]");
  modalSectionTabs.forEach((tabBtn) => {
    tabBtn.addEventListener("click", () => {
      modalSectionTabs.forEach((b) => b.classList.remove("active"));
      tabBtn.classList.add("active");
      modalActiveSection = tabBtn.dataset.modalTarget;
      syncModalEditor();
    });
  });

  function syncModalEditor() {
    if (!modalEditor) return;
    const cur = toneCache[currentTone] || {};
    let text = "";
    if (modalActiveSection === "cover_letter") {
      text = cur.cover_letter || "";
    } else if (modalActiveSection === "linkedin_inmail") {
      text = cur.linkedin_inmail || "";
    } else if (modalActiveSection === "cold_email") {
      text = cur.cold_email || "";
    }
    modalEditor.value = text;
    updateModalWordCount();
  }

  if (modalEditor) {
    modalEditor.addEventListener("input", updateModalWordCount);
  }

  function updateModalWordCount() {
    if (!modalEditor || !modalWordCount) return;
    const val = modalEditor.value.trim();
    const words = val.length > 0 ? val.split(/\s+/).length : 0;
    const chars = val.length;
    modalWordCount.textContent = `${words} words | ${chars} characters`;
  }

  if (btnModalCopy) {
    btnModalCopy.addEventListener("click", () => {
      if (modalEditor) {
        copyToClipboard(modalEditor.value, btnModalCopy);
      }
    });
  }

  // Modal Download Handlers
  async function downloadFromModal(format) {
    if (!modalEditor) return;
    const content = modalEditor.value;
    const role = roleInput ? roleInput.value.trim() : "Software Engineer";

    try {
      const res = await fetch("/api/outreach/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          analysis_id: analysisId,
          format: format,
          content_type: modalActiveSection,
          content: content,
          tone: currentTone,
          company_name: companyName,
          role_title: role,
          outreach: toneCache[currentTone]
        })
      });

      if (!res.ok) throw new Error("Download request failed");

      const blob = await res.blob();
      const disposition = res.headers.get("Content-Disposition");
      let filename = `outreach_${modalActiveSection}.${format}`;
      if (disposition && disposition.indexOf("filename=") !== -1) {
        const matches = /filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/.exec(disposition);
        if (matches != null && matches[1]) {
          filename = matches[1].replace(/['"]/g, "");
        }
      }

      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      window.URL.revokeObjectURL(url);
    } catch (err) {
      console.error("Modal download failed:", err);
    }
  }

  if (btnModalDocx) {
    btnModalDocx.addEventListener("click", () => downloadFromModal("docx"));
  }
  if (btnModalTxt) {
    btnModalTxt.addEventListener("click", () => downloadFromModal("txt"));
  }

  function escapeHtml(str) {
    if (typeof str !== "string") str = String(str);
    return str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }
}

/**
 * Universal Clipboard Copy Helper for AI-Generated Suggestions & Recommendations
 * Supports modern Clipboard API with fallback to document.execCommand('copy').
 * Fully responsive and cross-browser compatible (Chrome, Safari, iOS WebKit, Firefox, Edge).
 * Displays instant inline button state feedback and non-intrusive floating toast notifications.
 */
function initCopySuggestions() {
  function getOrCreateToastContainer() {
    let container = document.getElementById("copyToastContainer");
    if (!container) {
      container = document.createElement("div");
      container.id = "copyToastContainer";
      container.className = "copy-toast-container";
      container.setAttribute("aria-live", "polite");
      container.setAttribute("aria-atomic", "true");
      document.body.appendChild(container);
    }
    return container;
  }

  function showCopyToast(message, isSuccess = true) {
    const container = getOrCreateToastContainer();
    const toast = document.createElement("div");
    toast.className = "copy-toast";
    toast.setAttribute("role", "status");

    const iconClass = isSuccess
      ? "fa-solid fa-circle-check text-success"
      : "fa-solid fa-triangle-exclamation text-danger";

    toast.innerHTML = `
      <i class="${iconClass} flex-shrink-0"></i>
      <span class="flex-grow-1">${escapeHtml(message)}</span>
    `;

    container.appendChild(toast);

    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        toast.classList.add("show");
      });
    });

    setTimeout(() => {
      toast.classList.remove("show");
      toast.classList.add("fade-out");
      setTimeout(() => {
        if (toast.parentNode) toast.parentNode.removeChild(toast);
      }, 300);
    }, 2400);
  }

  async function copyTextToClipboard(text) {
    return writeToClipboard(text);
  }

  function triggerButtonFeedback(btn, isSuccess, feedbackLabel = null) {
    if (!btn) return;
    if (btn.dataset.copyingInProgress === "true") return;
    btn.dataset.copyingInProgress = "true";

    const originalHtml = btn.innerHTML;
    const originalTitle = btn.getAttribute("title") || "";
    const originalAriaLabel = btn.getAttribute("aria-label") || "";
    const hasText = btn.textContent.trim().length > 0;

    if (isSuccess) {
      const okMsg = feedbackLabel || "Copied to clipboard!";
      btn.classList.add("copied");
      btn.innerHTML = hasText
        ? '<i class="fa-solid fa-check text-success me-1" aria-hidden="true"></i> Copied!'
        : '<i class="fa-solid fa-check text-success" aria-hidden="true"></i>';
      btn.setAttribute("title", okMsg);
      btn.setAttribute("aria-label", okMsg);
    } else {
      const errMsg = feedbackLabel || "Failed to copy";
      btn.classList.add("copy-error");
      btn.innerHTML = hasText
        ? '<i class="fa-solid fa-triangle-exclamation text-danger me-1" aria-hidden="true"></i> Failed'
        : '<i class="fa-solid fa-triangle-exclamation text-danger" aria-hidden="true"></i>';
      btn.setAttribute("title", errMsg);
      btn.setAttribute("aria-label", errMsg);
    }

    setTimeout(() => {
      btn.innerHTML = originalHtml;
      btn.classList.remove("copied", "copy-error");
      if (originalTitle) {
        btn.setAttribute("title", originalTitle);
      } else {
        btn.removeAttribute("title");
      }
      if (originalAriaLabel) {
        btn.setAttribute("aria-label", originalAriaLabel);
      } else {
        btn.removeAttribute("aria-label");
      }
      delete btn.dataset.copyingInProgress;
    }, 2000);
  }

  // Event delegation to catch clicks on suggestion cards, rewritten bullets, feedback blocks, and roadmap items (#1245)
  document.addEventListener("click", async (e) => {
    const btn = e.target.closest(
      ".btn-copy-suggestion, .btn-copy-text, .btn-copy-bullet-rewrite, .btn-copy-bullet-template, .btn-copy-feedback, .btn-copy-roadmap-item"
    );
    if (!btn) return;

    e.preventDefault();
    e.stopPropagation();

    // 1. Check data-copy-text or data-copy-value
    let textToCopy = btn.dataset.copyText || btn.dataset.copyValue;

    // 2. Check data-copy-target (id of element containing text, stripping badges and HTML)
    if (!textToCopy && btn.dataset.copyTarget) {
      const targetEl = document.getElementById(btn.dataset.copyTarget);
      if (targetEl) {
        textToCopy = extractPlainText(targetEl);
      }
    }

    // 3. Fallback: Extract plain text from semantic text element or parent container (excluding .badge and buttons)
    if (!textToCopy) {
      const parentContainer = btn.closest("li, .list-group-item, .alert, .p-3, .chat-bubble, .accordion-body");
      if (parentContainer) {
        const textEl = parentContainer.querySelector(".resume-bullet-text, .suggestion-text, .feedback-copy-text, p");
        textToCopy = extractPlainText(textEl || parentContainer);
      }
    } else {
      textToCopy = extractPlainText(textToCopy);
    }

    if (!textToCopy || !textToCopy.trim()) {
      const noTextMsg = "No recommendation text found to copy.";
      announceCopyStatus(noTextMsg);
      showCopyToast(noTextMsg, false);
      triggerButtonFeedback(btn, false, noTextMsg);
      return;
    }

    const result = await copyTextToClipboard(textToCopy);

    if (result && result.ok) {
      const customMsg = btn.dataset.copySuccessMsg || "Copied to clipboard!";
      triggerButtonFeedback(btn, true, customMsg);
      announceCopyStatus(customMsg);
      showCopyToast(customMsg, true);
    } else {
      const errorMsg = result && result.permissionDenied
        ? "Clipboard permission denied. Select the text and press Ctrl+C (or Cmd+C) to copy manually."
        : "Could not access clipboard. Please select and copy manually.";
      triggerButtonFeedback(btn, false, errorMsg);
      announceCopyStatus(errorMsg);
      showCopyToast(errorMsg, false);
    }
  });
}

/**
 * Loads recent analyses from /api/analyses/recent and renders them inside the offcanvas drawer.
 * Displays helpful, styled empty states when no previous analysis history exists (#130).
 */
function initRecentAnalysesDrawer() {
  const drawerEl = document.getElementById("offcanvasRecentAnalyses");
  const listEl = document.getElementById("recentAnalysesList");
  if (!drawerEl || !listEl) return;

  async function loadRecentAnalyses() {
    listEl.innerHTML = `
      <div class="text-center py-5 text-muted">
        <div class="spinner-border text-primary spinner-border-sm mb-2" role="status"></div>
        <p class="small mb-0">Loading recent evaluations...</p>
      </div>
    `;

    try {
      const response = await fetch("/api/analyses/recent?limit=10");
      if (!response.ok) throw new Error("Network response was not ok");
      const data = await response.json();

      if (!data.analyses || data.analyses.length === 0) {
        listEl.innerHTML = `
          <div class="text-center py-5 px-3">
            <div class="p-4 bg-light rounded-4 border mb-3">
              <i class="fa-solid fa-folder-open fa-3x text-secondary mb-3 d-block"></i>
              <h5 class="fw-bold text-dark mb-1">No Analysis History</h5>
              <p class="small text-secondary mb-3">You haven't analyzed any resumes yet. Upload a PDF or DOCX file on the homepage to generate your first placement readiness evaluation.</p>
              <a href="/" class="btn btn-sm btn-primary rounded-pill px-4">
                <i class="fa-solid fa-cloud-arrow-up me-1"></i> Start First Analysis
              </a>
            </div>
          </div>
        `;
        return;
      }

      listEl.innerHTML = "";
      data.analyses.forEach((a) => {
        const card = document.createElement("div");
        card.className = "card border rounded-3 p-3 shadow-sm bg-body";
        const dateStr = a.created_at ? new Date(a.created_at).toLocaleDateString() : "";

        card.innerHTML = `
          <div class="d-flex justify-content-between align-items-start mb-2">
            <div>
              <span class="badge bg-primary-subtle text-primary fw-bold me-1">${escapeHtml(a.company_name)}</span>
              <span class="badge bg-secondary-subtle text-secondary small">${dateStr}</span>
            </div>
            <button class="btn btn-outline-danger btn-sm border-0 rounded-circle delete-analysis-btn" data-id="${a.id}" title="Delete Analysis">
              <i class="fa-solid fa-trash-can"></i>
            </button>
          </div>
          <div class="small text-truncate fw-semibold mb-2" title="${escapeHtml(a.resume_filename)}">
            <i class="fa-solid fa-file-pdf text-danger me-1"></i> ${escapeHtml(a.resume_filename)}
          </div>
          <div class="d-flex align-items-center gap-2 mb-3 small">
            <span class="badge bg-success-subtle text-success">ATS: ${a.ats_score}%</span>
            <span class="badge bg-info-subtle text-info">Match: ${a.match_percentage}%</span>
          </div>
          <a href="/dashboard/${a.id}" class="btn btn-sm btn-outline-primary rounded-pill w-100">
            <i class="fa-solid fa-chart-pie me-1"></i> View Report
          </a>
        `;
        listEl.appendChild(card);
      });

      // Hook up delete buttons
      listEl.querySelectorAll(".delete-analysis-btn").forEach((btn) => {
        btn.addEventListener("click", async (e) => {
          e.stopPropagation();
          const analysisId = btn.getAttribute("data-id");
          if (!confirm("Are you sure you want to delete this placement analysis?")) return;

          try {
            const delRes = await fetch(`/api/analysis/${analysisId}`, { method: "DELETE" });
            if (delRes.ok) {
              loadRecentAnalyses();
            } else {
              alert("Failed to delete the analysis record.");
            }
          } catch (err) {
            console.error("Error deleting analysis:", err);
            alert("Error deleting analysis.");
          }
        });
      });
    } catch (err) {
      console.warn("Could not load recent analyses:", err);
      listEl.innerHTML = `
        <div class="text-center py-5 px-3">
          <div class="p-4 bg-light rounded-4 border">
            <i class="fa-solid fa-triangle-exclamation fa-2x text-warning mb-2 d-block"></i>
            <h6 class="fw-bold mb-1">Service Unavailable</h6>
            <p class="small text-muted mb-3">Unable to retrieve recent sessions at this time.</p>
            <button type="button" class="btn btn-sm btn-outline-primary rounded-pill px-3" onclick="location.reload()">
              <i class="fa-solid fa-rotate-right me-1"></i> Refresh
            </button>
          </div>
        </div>
      `;
    }
  }

  drawerEl.addEventListener("show.bs.offcanvas", loadRecentAnalyses);
}

/**
 * Real-time character counter and limit monitor for resume text and job description inputs (#132).
 */
function initCharacterCounters() {
  const resumeInput = document.getElementById("resumeTextInput");
  const resumeCurrent = document.getElementById("resumeCurrentChars");
  const resumeLimitWarning = document.getElementById("resumeCharLimitWarning");
  const resumeMax = 10000;

  const jdInput = document.getElementById("jdInput");
  const jdCurrent = document.getElementById("jdCurrentChars");
  const jdLimitWarning = document.getElementById("jdCharLimitWarning");
  const jdMax = 5000;

  function updateResumeCounter() {
    if (!resumeInput || !resumeCurrent) return;
    const len = resumeInput.value.length;
    resumeCurrent.textContent = len.toLocaleString();

    if (len >= resumeMax) {
      resumeCurrent.classList.add("text-danger", "fw-bold");
      resumeCurrent.classList.remove("text-warning");
      if (resumeLimitWarning) resumeLimitWarning.classList.remove("d-none");
    } else if (len >= resumeMax * 0.9) {
      resumeCurrent.classList.add("text-warning", "fw-bold");
      resumeCurrent.classList.remove("text-danger");
      if (resumeLimitWarning) resumeLimitWarning.classList.remove("d-none");
    } else {
      resumeCurrent.classList.remove("text-danger", "text-warning", "fw-bold");
      if (resumeLimitWarning) resumeLimitWarning.classList.add("d-none");
    }
  }

  function updateJdCounter() {
    if (!jdInput || !jdCurrent) return;
    const len = jdInput.value.length;
    jdCurrent.textContent = len.toLocaleString();

    if (len >= jdMax) {
      jdCurrent.classList.add("text-danger", "fw-bold");
      jdCurrent.classList.remove("text-warning");
      if (jdLimitWarning) jdLimitWarning.classList.remove("d-none");
    } else if (len >= jdMax * 0.9) {
      jdCurrent.classList.add("text-warning", "fw-bold");
      jdCurrent.classList.remove("text-danger");
      if (jdLimitWarning) jdLimitWarning.classList.remove("d-none");
    } else {
      jdCurrent.classList.remove("text-danger", "text-warning", "fw-bold");
      if (jdLimitWarning) jdLimitWarning.classList.add("d-none");
    }
  }

  if (resumeInput) {
    resumeInput.addEventListener("input", updateResumeCounter);
    resumeInput.addEventListener("change", updateResumeCounter);
    resumeInput.addEventListener("paste", () => setTimeout(updateResumeCounter, 0));
    updateResumeCounter();
  }

  if (jdInput) {
    jdInput.addEventListener("input", updateJdCounter);
    jdInput.addEventListener("change", updateJdCounter);
    jdInput.addEventListener("paste", () => setTimeout(updateJdCounter, 0));
    updateJdCounter();
  }

  // Handle clear or form reset events
  const form = document.getElementById("analyzeForm");
  if (form) {
    form.addEventListener("reset", () => {
      setTimeout(() => {
        updateResumeCounter();
        updateJdCounter();
      }, 0);
    });
  }
}

/**
 * Role-Based Preparation Mode: Dynamic Role Switcher (#154)
 * Allows candidates to toggle between Python Developer, Data Analyst,
 * Data Scientist, and Software Engineer to update preparation content in real time.
 */
function initRoleBasedPrep() {
  const container = document.getElementById("roleBasedPrepSection");
  if (!container) return;

  const dashboardContainer = document.getElementById("dashboardContainer");
  const analysisId = dashboardContainer ? dashboardContainer.getAttribute("data-analysis-id") : "";
  if (!analysisId) return;

  const roleBtns = container.querySelectorAll(".dashboard-role-btn");
  const spinner = document.getElementById("rolePrepLoadingSpinner");
  const mainContent = document.getElementById("rolePrepMainContentArea");

  roleBtns.forEach((btn) => {
    btn.addEventListener("click", async () => {
      const selectedRole = btn.getAttribute("data-role");
      if (!selectedRole) return;

      // Update button visual states
      roleBtns.forEach((b) => {
        b.classList.remove("btn-primary", "shadow-sm", "active");
        b.classList.add("btn-outline-secondary", "border-0");
      });
      btn.classList.remove("btn-outline-secondary", "border-0");
      btn.classList.add("btn-primary", "shadow-sm", "active");

      // Show loader
      if (spinner) spinner.classList.remove("d-none");
      if (mainContent) mainContent.style.opacity = "0.4";

      try {
        const response = await fetch(`/api/role-prep/${encodeURIComponent(analysisId)}?role=${encodeURIComponent(selectedRole)}`);
        const data = await response.json();

        if (data && data.success) {
          updateRolePreparationUI(data);
        }
      } catch (err) {
        console.error("Failed to load role preparation mode data:", err);
      } finally {
        if (spinner) spinner.classList.add("d-none");
        if (mainContent) mainContent.style.opacity = "1";
      }
    });
  });

  function updateRolePreparationUI(data) {
    // 1. Badge & Header
    const badge = document.getElementById("dashRoleBadge");
    if (badge) {
      badge.className = `badge bg-${data.color_class}-subtle text-${data.color_class} border border-${data.color_class}-subtle px-3 py-1 rounded-pill fw-bold`;
      badge.innerHTML = `<i class="${data.icon} me-1"></i> ${escapeHtml(data.role_title)}`;
    }

    const tagline = document.getElementById("dashRoleTagline");
    if (tagline) tagline.innerText = data.tagline;

    const titleDisplay = document.getElementById("dashRoleTitleDisplay");
    if (titleDisplay) titleDisplay.innerText = `${data.role_title} Preparation Track`;

    const guidance = document.getElementById("dashRoleGuidanceText");
    if (guidance) guidance.innerText = data.personalized_guidance;

    // 2. Alignment Gauge
    const scoreText = document.getElementById("dashAlignmentScoreText");
    if (scoreText) scoreText.innerText = `${data.alignment_score}%`;

    const bar = document.getElementById("dashAlignmentProgressBar");
    if (bar) bar.style.width = `${data.alignment_score}%`;

    // 3. Leveraged Skills & Bridged Gaps
    const levCont = document.getElementById("dashLeveragedSkillsContainer");
    if (levCont) {
      levCont.innerHTML = data.leveraged_skills && data.leveraged_skills.length
        ? data.leveraged_skills.map((s) => `<span class="badge bg-success-subtle text-success border border-success-subtle rounded-pill small py-1 px-2">${escapeHtml(s)}</span>`).join(" ")
        : `<span class="badge bg-success-subtle text-success border border-success-subtle rounded-pill small py-1 px-2">Core CS</span>`;
    }

    const gapCont = document.getElementById("dashBridgedGapsContainer");
    if (gapCont) {
      gapCont.innerHTML = data.bridged_skill_gaps && data.bridged_skill_gaps.length
        ? data.bridged_skill_gaps.map((g) => `<span class="badge bg-warning-subtle text-warning border border-warning-subtle rounded-pill small py-1 px-2">${escapeHtml(g)}</span>`).join(" ")
        : `<span class="badge bg-warning-subtle text-warning border border-warning-subtle rounded-pill small py-1 px-2">Role Skills</span>`;
    }

    // 3b. AI Recommendation Explanation Updates (#295)
    const aiRec = data.ai_recommendation_explanation;
    if (aiRec) {
      const tierBadge = document.getElementById("dashAiSuitabilityTierBadge");
      if (tierBadge) {
        tierBadge.innerText = aiRec.suitability_tier || "Recommended";
        tierBadge.className = `badge ${aiRec.suitability_tier === 'Strong Match' ? 'bg-success text-white' : (aiRec.suitability_tier === 'Good Match' ? 'bg-primary text-white' : 'bg-warning text-dark')} rounded-pill px-3 py-1 fw-semibold small`;
      }

      const recReason = document.getElementById("dashAiRecReasonText");
      if (recReason) recReason.innerText = aiRec.recommendation_reason || "";

      const matchCount = document.getElementById("dashAiMatchingSkillsCount");
      if (matchCount) matchCount.innerText = aiRec.matching_skills_count || 0;

      const matchCont = document.getElementById("dashAiMatchingSkillsContainer");
      if (matchCont) {
        matchCont.innerHTML = (aiRec.matching_skills && aiRec.matching_skills.length)
          ? aiRec.matching_skills.map((s) => `<span class="badge bg-success-subtle text-success border border-success-subtle rounded-pill small py-1 px-2">${escapeHtml(s)}</span>`).join(" ")
          : `<span class="text-muted small fst-italic">Core programming knowledge applied</span>`;
      }

      const missCount = document.getElementById("dashAiMissingSkillsCount");
      if (missCount) missCount.innerText = aiRec.missing_skills_count || 0;

      const missImpact = document.getElementById("dashAiMissingSkillsImpact");
      if (missImpact) missImpact.innerText = aiRec.missing_skills_impact || "";

      const missCont = document.getElementById("dashAiMissingSkillsContainer");
      if (missCont) {
        missCont.innerHTML = (aiRec.missing_skills && aiRec.missing_skills.length)
          ? aiRec.missing_skills.map((g) => `<span class="badge bg-warning-subtle text-warning border border-warning-subtle rounded-pill small py-1 px-2">${escapeHtml(g)}</span>`).join(" ")
          : `<span class="text-success small fw-semibold"><i class="fa-solid fa-circle-check me-1"></i>All baseline skills met!</span>`;
      }

      const projRel = document.getElementById("dashAiProjectRelevanceText");
      if (projRel) projRel.innerText = (aiRec.project_experience_relevance && aiRec.project_experience_relevance.summary) || "";

      const projList = document.getElementById("dashAiProjectHighlightsList");
      if (projList) {
        const hls = (aiRec.project_experience_relevance && aiRec.project_experience_relevance.highlights) || [];
        projList.innerHTML = hls.map((h) => `<li class="mb-1">${escapeHtml(h)}</li>`).join("");
      }

      const factCont = document.getElementById("dashAiInfluencingFactorsContainer");
      if (factCont && aiRec.influencing_factors) {
        factCont.innerHTML = aiRec.influencing_factors.map((f) => `
          <div>
            <div class="d-flex justify-content-between align-items-center mb-1">
              <span class="small fw-semibold text-dark">${escapeHtml(f.factor)}</span>
              <span class="badge bg-${f.badge_class}-subtle text-${f.badge_class} rounded-pill small">${f.score_pct}% Match</span>
            </div>
            <div class="progress rounded-pill mb-1" style="height: 5px;">
              <div class="progress-bar bg-${f.badge_class}" role="progressbar" style="width: ${f.score_pct}%"></div>
            </div>
            <small class="text-muted d-block" style="font-size: 0.725rem;">${escapeHtml(f.description)}</small>
          </div>
        `).join("");
      }

      const studSum = document.getElementById("dashAiStudentSummaryText");
      if (studSum) studSum.innerText = aiRec.student_friendly_summary || "";
    }

    // 4. Technical Topics Grid
    const topicsGrid = document.getElementById("dashTechnicalTopicsGrid");
    if (topicsGrid && data.technical_topics) {
      topicsGrid.innerHTML = data.technical_topics.map((top) => `
        <div class="col-md-6 col-12">
          <div class="p-3 bg-light rounded-4 border h-100 d-flex flex-column justify-content-between">
            <div>
              <div class="d-flex justify-content-between align-items-start mb-2 gap-2">
                <h6 class="fw-bold mb-0 text-dark">${escapeHtml(top.topic)}</h6>
                <span class="badge ${top.importance === 'High' ? 'bg-danger-subtle text-danger border-danger-subtle' : 'bg-primary-subtle text-primary border-primary-subtle'} rounded-pill small">
                  ${escapeHtml(top.importance)}
                </span>
              </div>
              <p class="text-secondary small mb-3">${escapeHtml(top.summary)}</p>
            </div>
            <div class="d-flex flex-wrap gap-1 align-items-center justify-content-between pt-2 border-top">
              <div class="d-flex flex-wrap gap-1">
                ${top.skills.map((sk) => `<span class="badge bg-white text-secondary border rounded-pill small">${escapeHtml(sk)}</span>`).join(" ")}
              </div>
              <span class="small text-muted"><i class="fa-solid fa-clock me-1"></i>~${top.estimated_hours}h</span>
            </div>
          </div>
        </div>
      `).join("");
    }

    // 5. Coding Questions Grid
    const codingGrid = document.getElementById("dashCodingQuestionsGrid");
    if (codingGrid && data.coding_questions) {
      codingGrid.innerHTML = data.coding_questions.map((q) => `
        <div class="col-md-6 col-12">
          <div class="p-3 bg-light rounded-4 border h-100 d-flex flex-column justify-content-between">
            <div>
              <div class="d-flex justify-content-between align-items-start mb-2 gap-2">
                <div>
                  <span class="badge bg-white text-secondary border rounded-pill small mb-1">${escapeHtml(q.platform)}</span>
                  <h6 class="fw-bold mb-0 text-dark">${escapeHtml(q.title)}</h6>
                </div>
                <span class="badge ${q.difficulty === 'Easy' ? 'bg-success-subtle text-success border-success-subtle' : (q.difficulty === 'Medium' ? 'bg-warning-subtle text-warning border-warning-subtle' : 'bg-danger-subtle text-danger border-danger-subtle')} rounded-pill small">
                  ${escapeHtml(q.difficulty)}
                </span>
              </div>
              <p class="text-secondary small mb-3">${escapeHtml(q.description)}</p>
              ${q.hints && q.hints.length ? `
                <div class="p-2 px-3 bg-white rounded-3 border small mb-3 text-muted">
                  <i class="fa-solid fa-lightbulb text-warning me-1"></i>
                  <strong>Hint:</strong> ${escapeHtml(q.hints[0])}
                </div>
              ` : ''}
            </div>
            <div class="d-flex flex-wrap justify-content-between align-items-center pt-2 border-top gap-2">
              <div class="d-flex flex-wrap gap-1">
                ${q.skills_targeted.map((sk) => `<span class="badge bg-white text-primary border rounded-pill small">${escapeHtml(sk)}</span>`).join(" ")}
              </div>
              <a href="${escapeHtml(q.practice_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-sm btn-outline-primary rounded-pill px-3">
                Solve <i class="fa-solid fa-arrow-up-right-from-square ms-1 small"></i>
              </a>
            </div>
          </div>
        </div>
      `).join("");
    }

    // 6. Core Tech Grid
    const techGrid = document.getElementById("dashCoreTechGrid");
    if (techGrid && data.core_technologies) {
      techGrid.innerHTML = data.core_technologies.map((tech) => `
        <div class="col-md-4 col-sm-6 col-12">
          <div class="p-3 bg-white rounded-3 border h-100">
            <div class="d-flex justify-content-between align-items-center mb-1">
              <strong class="text-dark small">${escapeHtml(tech.name)}</strong>
              <span class="badge bg-light text-primary border rounded-pill small">${escapeHtml(tech.badge)}</span>
            </div>
            <small class="text-secondary d-block">${escapeHtml(tech.description)}</small>
          </div>
        </div>
      `).join("");
    }

    // 7. Concepts Grid
    const concGrid = document.getElementById("dashConceptsGrid");
    if (concGrid && data.important_concepts) {
      concGrid.innerHTML = data.important_concepts.map((c) => `
        <div class="col-md-6 col-12">
          <div class="p-3 bg-white rounded-3 border h-100">
            <div class="d-flex align-items-center gap-2 mb-1">
              <i class="fa-solid fa-check-circle text-success"></i>
              <strong class="text-dark small">${escapeHtml(c.concept)}</strong>
            </div>
            <small class="text-secondary d-block">${escapeHtml(c.details)}</small>
          </div>
        </div>
      `).join("");
    }

    // 8. Role Roadmap Timeline
    const roadTimeline = document.getElementById("dashRoleRoadmapTimeline");
    if (roadTimeline && data.roadmap) {
      roadTimeline.innerHTML = data.roadmap.map((w) => `
        <div class="timeline-node mb-3">
          <div class="card border-0 bg-light p-4 rounded-4 shadow-sm">
            <div class="d-flex justify-content-between align-items-center flex-wrap mb-2">
              <div>
                <span class="badge bg-primary-subtle text-primary border border-primary-subtle rounded-pill small mb-1">${escapeHtml(w.week)}</span>
                <h6 class="fw-bold mb-0 text-dark">${escapeHtml(w.focus)}</h6>
              </div>
              <span class="badge bg-primary text-white rounded-pill py-2 px-3">${escapeHtml(w.estimated_hours)} Hours</span>
            </div>
            <div class="row g-3 mt-1">
              <div class="col-md-6">
                <small class="fw-semibold text-secondary d-block mb-1"><i class="fa-solid fa-book-open me-1 text-primary"></i>Topics:</small>
                <ul class="mb-2 small list-unstyled">
                  ${w.topics.map((t) => `<li class="mb-1"><i class="fa-solid fa-angle-right text-primary me-1"></i>${escapeHtml(t)}</li>`).join("")}
                </ul>
              </div>
              <div class="col-md-6">
                <small class="fw-semibold text-secondary d-block mb-1"><i class="fa-solid fa-code me-1 text-primary"></i>Coding Practice:</small>
                <ul class="mb-2 small list-unstyled">
                  ${w.coding_practice.map((c) => `<li class="mb-1"><i class="fa-solid fa-check text-success me-1"></i>${escapeHtml(c)}</li>`).join("")}
                </ul>
              </div>
            </div>
          </div>
        </div>
      `).join("");
    }
  }
}

/**
 * Visual Skills Comparison Chart (Chart.js)
 * Visualizes Matching Skills vs. Missing Skills from the Job Matching Agent.
 * Responsive on desktop and mobile, supports theme switching (light/dark mode).
 */
function initSkillsComparisonChart() {
  const card = document.getElementById("skillsComparisonCard");
  const canvas = document.getElementById("skillsComparisonChart");
  if (!card || !canvas || !window.Chart) return;

  let skillsData = null;
  const rawData = card.getAttribute("data-skills");
  if (rawData) {
    try {
      skillsData = JSON.parse(rawData);
    } catch (err) {
      console.warn("Could not parse data-skills JSON for Chart.js:", err);
    }
  }

  const matchedCount = skillsData && typeof skillsData.matched_count === "number" ? skillsData.matched_count : 0;
  const missingCount = skillsData && typeof skillsData.missing_count === "number" ? skillsData.missing_count : 0;
  const totalCount = matchedCount + missingCount;

  // If no skills evaluated at all, display a clean fallback state
  if (totalCount === 0) {
    const wrapper = canvas.parentElement;
    if (wrapper) {
      wrapper.innerHTML = `
        <div class="d-flex flex-column align-items-center justify-content-center h-100 text-muted p-3">
          <i class="fa-solid fa-chart-pie fa-2x mb-2 text-secondary opacity-50"></i>
          <span class="small">No skills comparison data available for this report.</span>
        </div>
      `;
    }
    return;
  }

  const isDark = document.documentElement.getAttribute("data-bs-theme") === "dark";

  const matchPct = totalCount > 0 ? Math.round((matchedCount / totalCount) * 100) : (skillsData.match_percentage || 0);
  const missingPct = 100 - matchPct;

  const ctx = canvas.getContext("2d");

  // Create accessible patterns for non-color differentiation (diagonal-stripes vs cross-hatch)
  const matchedPattern = createAccessiblePattern
    ? createAccessiblePattern(ctx, "diagonal-stripes", OKABE_ITO.bluishGreen, isDark ? "rgba(0, 158, 115, 0.35)" : "rgba(0, 158, 115, 0.20)")
    : OKABE_ITO.bluishGreen;
  const missingPattern = createAccessiblePattern
    ? createAccessiblePattern(ctx, "cross-hatch", OKABE_ITO.vermilion, isDark ? "rgba(213, 94, 0, 0.35)" : "rgba(213, 94, 0, 0.20)")
    : OKABE_ITO.vermilion;

  new window.Chart(ctx, {
    type: "doughnut",
    data: {
      labels: ["Matching Skills", "Missing Skills"],
      datasets: [
        {
          data: [matchedCount, missingCount],
          backgroundColor: [matchedPattern, missingPattern],
          borderColor: isDark ? "#161b22" : "#ffffff",
          borderWidth: 3,
          hoverOffset: 6
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "70%",
      plugins: {
        legend: {
          display: false // Custom accessible legend rendered in HTML with check/cross icons
        },
        tooltip: {
          backgroundColor: isDark ? "rgba(22, 27, 34, 0.95)" : "rgba(33, 37, 41, 0.95)",
          titleColor: "#ffffff",
          bodyColor: "#ffffff",
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: function (context) {
              const count = context.raw || 0;
              const pct = context.dataIndex === 0 ? matchPct : missingPct;
              const icon = context.dataIndex === 0 ? "✔" : "✖";
              return ` ${icon} ${context.label}: ${count} (${pct}%)`;
            }
          }
        }
      }
    }
  });

  // Ensure center value text is updated
  const centerVal = document.getElementById("skillsChartCenterVal");
  if (centerVal) {
    centerVal.innerText = `${matchPct}%`;
  }
}

/**
 * Resume Keyword Highlighter & In-Context Preview (#430)
 * Binds toggle switch to show/hide keyword highlights on extracted resume text.
 */
function initResumeKeywordHighlighter() {
  const toggleBtn = document.getElementById("toggleKeywordHighlights");
  const resumeContainer = document.getElementById("resumeHighlightedContent");
  if (!toggleBtn || !resumeContainer) return;

  const categoryToggles = document.querySelectorAll(".resume-category-toggle");
  const statusEl = document.getElementById("resumeFindingMatchStatus");

  const syncCategoryToggleClasses = () => {
    categoryToggles.forEach((cb) => {
      const cat = cb.getAttribute("data-highlight-category");
      if (!cat) return;
      resumeContainer.classList.toggle(`hide-${cat}-highlights`, !cb.checked);
    });
  };

  toggleBtn.addEventListener("change", () => {
    if (toggleBtn.checked) {
      resumeContainer.classList.remove("highlights-hidden");
    } else {
      resumeContainer.classList.add("highlights-hidden");
    }
    categoryToggles.forEach((cb) => {
      cb.disabled = !toggleBtn.checked;
    });
  });

  categoryToggles.forEach((cb) => {
    cb.addEventListener("change", syncCategoryToggleClasses);
  });
  syncCategoryToggleClasses();

  // Make highlighted marks keyboard-focusable with descriptive aria-labels (not color-only)
  resumeContainer.querySelectorAll("mark").forEach((markEl) => {
    if (!markEl.hasAttribute("tabindex")) {
      markEl.setAttribute("tabindex", "0");
    }
    if (!markEl.hasAttribute("aria-label")) {
      const type = markEl.getAttribute("data-highlight-type") || "skill";
      const labelPrefix = type === "number" ? "Number" : type === "verb" ? "Action verb" : "Skill";
      markEl.setAttribute("aria-label", `${labelPrefix}: ${markEl.textContent.trim()}`);
    }
  });

  const clearTemporaryMatchTargets = () => {
    resumeContainer.querySelectorAll(".resume-finding-active-match").forEach((el) => {
      el.classList.remove("resume-finding-active-match");
    });
    resumeContainer.querySelectorAll("span.resume-finding-target").forEach((span) => {
      const parent = span.parentNode;
      if (!parent) return;
      parent.replaceChild(document.createTextNode(span.textContent || ""), span);
      parent.normalize();
    });
  };

  const findBestQueryTokens = (rawQuery) => {
    const cleaned = (rawQuery || "").trim();
    if (!cleaned) return [];
    const candidates = [cleaned];
    const stopWords = new Set([
      "the", "and", "for", "with", "that", "this", "from", "your", "have", "has",
      "are", "was", "were", "into", "more", "some", "such", "use", "using", "add",
      "include", "missing", "strong", "weak", "resume", "bullet", "section", "skills",
    ]);
    const words = cleaned
      .split(/[\s,;:()\[\]"'“”]+/)
      .map((w) => w.trim())
      .filter((w) => w.length >= 3 && !stopWords.has(w.toLowerCase()));
    words.sort((a, b) => b.length - a.length);
    return candidates.concat(words);
  };

  const scrollToTextInResume = (queryText) => {
    clearTemporaryMatchTargets();
    const tokens = findBestQueryTokens(queryText);
    if (!tokens.length) return false;

    const fullText = resumeContainer.textContent || "";
    const lowerFull = fullText.toLowerCase();

    let matchStart = -1;
    let matchLen = 0;
    for (const token of tokens) {
      const idx = lowerFull.indexOf(token.toLowerCase());
      if (idx !== -1) {
        matchStart = idx;
        matchLen = token.length;
        break;
      }
    }

    if (matchStart === -1) {
      if (statusEl) {
        statusEl.textContent = "No exact phrase match found in extracted text.";
      }
      resumeContainer.scrollIntoView({ behavior: "smooth", block: "center" });
      resumeContainer.focus({ preventScroll: true });
      return false;
    }

    // Walk text nodes to locate [matchStart, matchStart + matchLen)
    const walker = document.createTreeWalker(resumeContainer, NodeFilter.SHOW_TEXT, null);
    let offset = 0;
    let node;
    let targetEl = null;

    while ((node = walker.nextNode())) {
      const nodeLen = node.nodeValue ? node.nodeValue.length : 0;
      if (offset + nodeLen > matchStart) {
        const localStart = matchStart - offset;
        const localEnd = Math.min(nodeLen, localStart + matchLen);
        const parentEl = node.parentElement;

        if (parentEl && parentEl.tagName === "MARK" && localStart === 0 && localEnd === nodeLen) {
          targetEl = parentEl;
        } else {
          const range = document.createRange();
          range.setStart(node, localStart);
          range.setEnd(node, localEnd);
          const wrapper = document.createElement("span");
          wrapper.className = "resume-finding-target";
          wrapper.setAttribute("tabindex", "-1");
          range.surroundContents(wrapper);
          targetEl = wrapper;
        }
        break;
      }
      offset += nodeLen;
    }

    if (targetEl) {
      targetEl.classList.add("resume-finding-active-match");
      resumeContainer.scrollIntoView({ behavior: "smooth", block: "center" });
      targetEl.scrollIntoView({ behavior: "smooth", block: "center" });
      targetEl.focus({ preventScroll: true });
      if (statusEl) {
        statusEl.textContent = `Located "${(targetEl.textContent || "").trim()}" in resume.`;
      }
      return true;
    }
    return false;
  };

  document.addEventListener("click", (e) => {
    const trigger = e.target.closest(".btn-find-in-resume");
    if (!trigger) return;
    const queryText = trigger.getAttribute("data-finding-text") || trigger.textContent || "";
    scrollToTextInResume(queryText);
  });
}

/**
 * Back-to-Top Floating Action Button
 * Shows when scrolled down (> 300px), smoothly scrolls to top on click.
 * Ensures cross-browser compatibility and avoids interfering with touch devices.
 */
function initBackToTop() {
  let btn = document.getElementById("backToTopBtn");
  if (!btn) {
    btn = document.createElement("button");
    btn.type = "button";
    btn.id = "backToTopBtn";
    btn.className = "back-to-top-btn";
    btn.setAttribute("aria-label", "Back to top");
    btn.setAttribute("title", "Back to top");
    btn.innerHTML = '<i class="fa-solid fa-arrow-up"></i>';
    document.body.appendChild(btn);
  }

  const scrollThreshold = 300;
  let ticking = false;

  function updateBackToTopVisibility() {
    const currentScroll = window.scrollY || document.documentElement.scrollTop || document.body.scrollTop || 0;
    if (currentScroll > scrollThreshold) {
      btn.classList.add("show");
    } else {
      btn.classList.remove("show");
    }
    ticking = false;
  }

  window.addEventListener(
    "scroll",
    () => {
      if (!ticking) {
        window.requestAnimationFrame(updateBackToTopVisibility);
        ticking = true;
      }
    },
    { passive: true }
  );

  btn.addEventListener("click", (e) => {
    e.preventDefault();
    window.scrollTo({
      top: 0,
      behavior: "smooth"
    });
    btn.blur();
  });

  // Check initial scroll offset in case page was reloaded when scrolled
  updateBackToTopVisibility();
}

/**
 * Coding Practice Question Bookmarking (#234)
 * Allows students to bookmark and remove questions across desktop and mobile.
 * Optimistically toggles button UI, dynamically updates the Saved Questions list,
 * toggles empty state messaging, and synchronizes with server endpoints.
 */
function initCodingBookmarks() {
  const page = document.querySelector(".coding-practice-page");
  if (!page) return;

  function showBookmarkToast(message, isSuccess = true) {
    const toastEl = document.getElementById("bookmarkToast");
    const toastMsg = document.getElementById("bookmarkToastMsg");
    const toastIcon = document.getElementById("bookmarkToastIcon");
    if (!toastEl || !toastMsg) return;

    toastMsg.textContent = message;
    if (toastIcon) {
      toastIcon.className = isSuccess
        ? "fa-solid fa-bookmark text-warning me-2 fs-5"
        : "fa-solid fa-circle-exclamation text-danger me-2 fs-5";
    }

    if (window.bootstrap && window.bootstrap.Toast) {
      const toast = window.bootstrap.Toast.getOrCreateInstance(toastEl, { delay: 2800 });
      toast.show();
    }
  }

  function updateSavedCount() {
    const countBadge = document.getElementById("savedQuestionsCountBadge");
    const headerSavedCount = document.querySelectorAll(".header-saved-count");
    const grid = document.getElementById("savedQuestionsGrid");
    const emptyMsg = document.getElementById("noSavedQuestionsMessage");

    let currentCount = 0;
    if (grid) {
      currentCount = grid.querySelectorAll(".saved-problem-item").length;
    }

    if (countBadge) {
      countBadge.textContent = String(currentCount);
    }
    headerSavedCount.forEach((el) => {
      el.textContent = String(currentCount);
    });

    if (currentCount === 0) {
      if (emptyMsg) emptyMsg.classList.remove("d-none");
      if (grid) grid.classList.add("d-none");
    } else {
      if (emptyMsg) emptyMsg.classList.add("d-none");
      if (grid) grid.classList.remove("d-none");
    }
  }

  function createSavedCardElement(prob) {
    const col = document.createElement("div");
    col.className = "col-md-6 saved-problem-item";
    col.id = `saved-card-${prob.id}`;

    const diffClass =
      prob.difficulty === "Easy"
        ? "bg-success"
        : prob.difficulty === "Medium"
          ? "bg-warning text-dark"
          : "bg-danger";

    const companiesHtml =
      Array.isArray(prob.companies) && prob.companies.length > 0
        ? `<div class="mb-3">
             <div class="small fw-semibold text-muted mb-1">Target Companies:</div>
             <div class="d-flex flex-wrap gap-1">
               ${prob.companies
          .map((c) => `<span class="badge bg-light text-dark border rounded-pill small">${escapeHtml(c)}</span>`)
          .join("")}
             </div>
           </div>`
        : "";

    const complexityHtml =
      prob.time_complexity || prob.space_complexity
        ? `<i class="fa-solid fa-clock me-1"></i> ${escapeHtml(prob.time_complexity || "O(N)")} | <i class="fa-solid fa-memory me-1"></i> ${escapeHtml(prob.space_complexity || "O(1)")}`
        : `<i class="fa-solid fa-bookmark text-warning me-1"></i> Saved Question`;

    col.innerHTML = `
      <div class="card border border-warning-subtle shadow-sm rounded-4 h-100 p-4 d-flex flex-column justify-content-between bg-white position-relative">
        <div>
          <div class="d-flex justify-content-between align-items-start mb-2">
            <div>
              <span class="badge ${diffClass} rounded-pill me-2">
                ${escapeHtml(prob.difficulty || "Medium")}
              </span>
              <span class="badge bg-secondary-subtle text-secondary rounded-pill">${escapeHtml(prob.topic || "DSA")}</span>
            </div>
            <button type="button"
                    class="btn btn-sm btn-outline-danger btn-remove-bookmark rounded-circle p-2 d-inline-flex align-items-center justify-content-center"
                    data-problem-id="${escapeHtml(prob.id)}"
                    data-problem-title="${escapeHtml(prob.title)}"
                    title="Remove from Saved Questions"
                    aria-label="Remove ${escapeHtml(prob.title)} from Saved Questions"
                    style="width: 36px; height: 36px;">
              <i class="fa-solid fa-trash-can"></i>
            </button>
          </div>

          <h5 class="fw-bold text-dark mb-1">${escapeHtml(prob.title)}</h5>
          <p class="text-muted small mb-3">${escapeHtml(prob.description || "")}</p>
          ${companiesHtml}
        </div>

        <div class="pt-3 border-top d-flex flex-wrap justify-content-between align-items-center gap-2">
          <span class="small text-muted">
            ${complexityHtml}
          </span>
          <a href="${escapeHtml(prob.practice_url || "#")}" target="_blank" rel="noopener noreferrer" class="btn btn-outline-primary btn-sm rounded-pill px-3">
            Solve on ${escapeHtml(prob.platform || "LeetCode")} <i class="fa-solid fa-arrow-up-right-from-square ms-1"></i>
          </a>
        </div>
      </div>
    `;

    return col;
  }

  // Handle bookmark button click and remove button click via delegated listener
  document.addEventListener("click", async (e) => {
    const bookmarkBtn = e.target.closest(".btn-bookmark-question");
    const removeBtn = e.target.closest(".btn-remove-bookmark");

    if (bookmarkBtn) {
      e.preventDefault();
      const problemId = bookmarkBtn.dataset.problemId;
      if (!problemId) return;

      const isCurrentlyActive = bookmarkBtn.classList.contains("active");
      const title = bookmarkBtn.dataset.problemTitle || "Coding Problem";
      const difficulty = bookmarkBtn.dataset.problemDifficulty || "Medium";
      const topic = bookmarkBtn.dataset.problemTopic || "DSA";
      const platform = bookmarkBtn.dataset.problemPlatform || "LeetCode";
      const practiceUrl = bookmarkBtn.dataset.problemUrl || "";
      const timeComp = bookmarkBtn.dataset.problemTime || "";
      const spaceComp = bookmarkBtn.dataset.problemSpace || "";
      const desc = bookmarkBtn.dataset.problemDescription || "";
      const companiesRaw = bookmarkBtn.dataset.problemCompanies || "";
      const companies = companiesRaw ? companiesRaw.split(",") : [];

      // Optimistic update on all matching buttons across the page
      const matchingBtns = document.querySelectorAll(`.btn-bookmark-question[data-problem-id="${CSS.escape(problemId)}"]`);
      const grid = document.getElementById("savedQuestionsGrid");

      if (isCurrentlyActive) {
        // Toggle off
        matchingBtns.forEach((btn) => {
          btn.classList.remove("active", "btn-warning", "text-dark");
          btn.classList.add("btn-outline-secondary");
          const icon = btn.querySelector("i");
          if (icon) icon.className = "fa-regular fa-bookmark";
          btn.title = "Save to Bookmarks";
          btn.setAttribute("aria-label", `Bookmark ${title}`);
        });

        const existingCard = document.getElementById(`saved-card-${problemId}`);
        if (existingCard) {
          existingCard.remove();
        }
        updateSavedCount();
        showBookmarkToast(`Removed "${title}" from saved questions.`);

        try {
          const res = await fetch(`/api/coding-practice/bookmark/${encodeURIComponent(problemId)}`, {
            method: "DELETE",
            headers: {
              "Accept": "application/json",
              "X-Requested-With": "XMLHttpRequest"
            }
          });
          const data = await res.json();
          if (!data.success) {
            console.warn("Server bookmark removal returned failure:", data);
          }
        } catch (err) {
          console.error("Failed to sync bookmark removal with server:", err);
          showBookmarkToast("Failed to sync removal with server.", false);
        }
      } else {
        // Toggle on
        matchingBtns.forEach((btn) => {
          btn.classList.add("active", "btn-warning", "text-dark");
          btn.classList.remove("btn-outline-secondary");
          const icon = btn.querySelector("i");
          if (icon) icon.className = "fa-solid fa-bookmark";
          btn.title = "Remove from Saved Questions";
          btn.setAttribute("aria-label", `Remove ${title} from Saved Questions`);
        });

        if (grid && !document.getElementById(`saved-card-${problemId}`)) {
          const probObj = {
            id: problemId,
            title: title,
            difficulty: difficulty,
            topic: topic,
            platform: platform,
            practice_url: practiceUrl,
            time_complexity: timeComp,
            space_complexity: spaceComp,
            description: desc,
            companies: companies
          };
          const cardEl = createSavedCardElement(probObj);
          grid.prepend(cardEl);
        }
        updateSavedCount();
        showBookmarkToast(`Saved "${title}" to your bookmarks!`);

        try {
          const res = await fetch("/api/coding-practice/bookmark", {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "Accept": "application/json",
              "X-Requested-With": "XMLHttpRequest"
            },
            body: JSON.stringify({
              problem_id: problemId,
              title: title,
              difficulty: difficulty,
              topic: topic,
              platform: platform,
              practice_url: practiceUrl,
              time_complexity: timeComp,
              space_complexity: spaceComp,
              description: desc,
              companies: companies
            })
          });
          const data = await res.json();
          if (!data.success) {
            console.warn("Server bookmark save returned failure:", data);
          }
        } catch (err) {
          console.error("Failed to sync bookmark save with server:", err);
          showBookmarkToast("Saved locally, but server sync failed.", false);
        }
      }
    } else if (removeBtn) {
      e.preventDefault();
      const problemId = removeBtn.dataset.problemId;
      const title = removeBtn.dataset.problemTitle || "Coding Problem";
      if (!problemId) return;

      const card = document.getElementById(`saved-card-${problemId}`);
      if (card) {
        card.remove();
      }

      // Update matching button in recommended list if present
      const matchingBtns = document.querySelectorAll(`.btn-bookmark-question[data-problem-id="${CSS.escape(problemId)}"]`);
      matchingBtns.forEach((btn) => {
        btn.classList.remove("active", "btn-warning", "text-dark");
        btn.classList.add("btn-outline-secondary");
        const icon = btn.querySelector("i");
        if (icon) icon.className = "fa-regular fa-bookmark";
        btn.title = "Save to Bookmarks";
        btn.setAttribute("aria-label", `Bookmark ${title}`);
      });

      updateSavedCount();
      showBookmarkToast(`Removed "${title}" from saved questions.`);

      try {
        await fetch(`/api/coding-practice/bookmark/${encodeURIComponent(problemId)}`, {
          method: "DELETE",
          headers: {
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest"
          }
        });
      } catch (err) {
        console.error("Failed to sync bookmark delete with server:", err);
      }
    }
  });

  // Initial count verification on load
  updateSavedCount();
}


/**
 * Interview Question Bookmarks (#358)
 * Enables students to bookmark questions during or after mock interviews.
 */
function initInterviewBookmarks() {
  document.addEventListener("click", async (e) => {
    const btn = e.target.closest(".btn-bookmark-interview-q");
    if (!btn) return;

    e.preventDefault();
    const qId = btn.getAttribute("data-question-id") || "";
    const qText = btn.getAttribute("data-question") || "";
    const category = btn.getAttribute("data-category") || "Technical";
    const company = btn.getAttribute("data-company") || "General";

    if (!qText && !qId) return;

    const originalContent = btn.innerHTML;
    btn.disabled = true;

    try {
      const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";
      const res = await fetch("/api/interview/bookmark/toggle", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
          "X-Requested-With": "XMLHttpRequest"
        },
        body: JSON.stringify({
          question_id: qId,
          question_text: qText,
          category: category,
          company_name: company
        })
      });

      const data = await res.json();
      btn.disabled = false;
      if (data.success) {
        if (data.bookmarked) {
          btn.classList.remove("btn-outline-warning");
          btn.classList.add("btn-warning", "text-dark");
          btn.innerHTML = '<i class="fa-solid fa-bookmark me-1"></i> <span class="d-none d-sm-inline">Saved</span>';
          btn.title = "Saved in your bookmarks";
        } else {
          btn.classList.remove("btn-warning", "text-dark");
          btn.classList.add("btn-outline-warning");
          btn.innerHTML = '<i class="fa-regular fa-bookmark me-1"></i> <span class="d-none d-sm-inline">Save</span>';
          btn.title = "Bookmark question";
        }
      } else {
        btn.innerHTML = originalContent;
      }
    } catch (err) {
      console.error("Error toggling interview bookmark:", err);
      btn.disabled = false;
      btn.innerHTML = originalContent;
    }
  });
}


/**
 * Daily Preparation Streak Tracker (#236)
 * Handles interactive monthly calendar navigation, AJAX rendering of active preparation days,
 * and live updates for consistency tracking.
 */
function initStreakTracker() {
  const container = document.getElementById("streakCalendarContainer");
  if (!container) return;

  const btnPrev = document.getElementById("btnPrevMonth");
  const btnNext = document.getElementById("btnNextMonth");
  const btnToday = document.getElementById("btnCurrentMonth");
  const monthTitle = document.getElementById("calendarMonthTitle");
  const activeDaysCount = document.getElementById("monthActiveDaysCount");
  const daysGrid = document.getElementById("streakCalendarDays");

  let currentYear = parseInt(btnPrev?.getAttribute("data-year") || new Date().getFullYear(), 10);
  let currentMonth = parseInt(btnPrev?.getAttribute("data-month") || (new Date().getMonth() + 1), 10);

  async function loadCalendar(year, month) {
    if (!daysGrid) return;
    daysGrid.style.opacity = "0.5";

    try {
      const res = await fetch(`/api/streak/calendar?year=${year}&month=${month}`);
      const data = await res.json();
      if (!data.success || !data.calendar) {
        throw new Error("Invalid calendar response");
      }

      const cal = data.calendar;
      currentYear = cal.year;
      currentMonth = cal.month;

      if (monthTitle) {
        monthTitle.textContent = `${cal.month_name} ${cal.year}`;
      }
      if (activeDaysCount) {
        activeDaysCount.textContent = cal.active_days_in_month;
      }
      if (btnPrev) {
        let prevM = currentMonth - 1;
        let prevY = currentYear;
        if (prevM < 1) {
          prevM = 12;
          prevY -= 1;
        }
        btnPrev.setAttribute("data-year", prevY);
        btnPrev.setAttribute("data-month", prevM);
      }
      if (btnNext) {
        let nextM = currentMonth + 1;
        let nextY = currentYear;
        if (nextM > 12) {
          nextM = 1;
          nextY += 1;
        }
        btnNext.setAttribute("data-year", nextY);
        btnNext.setAttribute("data-month", nextM);
      }

      // Rebuild day cells
      daysGrid.innerHTML = "";
      cal.calendar_weeks.forEach((week) => {
        week.forEach((day) => {
          const cell = document.createElement("div");
          cell.className = "streak-day-cell";
          if (!day.is_current_month) cell.classList.add("other-month");
          if (day.is_today) cell.classList.add("today-cell");
          if (day.is_active) cell.classList.add("active-day");

          cell.setAttribute("data-date", day.date);

          let tooltip = day.date;
          if (day.is_active) {
            const actNames = (day.activities || []).map(a => a.replace(/_/g, " ").replace(/\b\w/g, l => l.toUpperCase())).join(", ");
            tooltip = `${day.date}: ${actNames} (${day.activity_count} activities)`;
          } else if (day.is_today) {
            tooltip = `Today (${day.date})`;
          }
          cell.setAttribute("title", tooltip);

          const numEl = document.createElement("div");
          numEl.className = "streak-day-number";
          numEl.textContent = day.day_number;
          cell.appendChild(numEl);

          if (day.is_active) {
            const flameEl = document.createElement("div");
            flameEl.className = "streak-day-flame";
            flameEl.innerHTML = '<span class="streak-flame-icon">🔥</span>';
            cell.appendChild(flameEl);
          } else if (day.is_today) {
            const dotEl = document.createElement("div");
            dotEl.className = "streak-day-dot today-dot";
            dotEl.setAttribute("title", "Today");
            cell.appendChild(dotEl);
          }

          daysGrid.appendChild(cell);
        });
      });
    } catch (err) {
      console.error("Failed to load streak calendar:", err);
    } finally {
      daysGrid.style.opacity = "1";
    }
  }

  if (btnPrev) {
    btnPrev.addEventListener("click", () => {
      let prevM = currentMonth - 1;
      let prevY = currentYear;
      if (prevM < 1) {
        prevM = 12;
        prevY -= 1;
      }
      loadCalendar(prevY, prevM);
    });
  }

  if (btnNext) {
    btnNext.addEventListener("click", () => {
      let nextM = currentMonth + 1;
      let nextY = currentYear;
      if (nextM > 12) {
        nextM = 1;
        nextY += 1;
      }
      loadCalendar(nextY, nextM);
    });
  }

  if (btnToday) {
    btnToday.addEventListener("click", () => {
      const now = new Date();
      loadCalendar(now.getFullYear(), now.getMonth() + 1);
    });
  }
}

/**
 * Accessibility & Keyboard Navigation Suite (#WCAG-2.1)
 * Ensures all interactive elements can be operated with keyboard alone,
 * traps focus within open modals/dialogs, restores focus upon closing,
 * enables Escape-to-close on all modals/drawers, and supports custom buttons.
 */
function initAccessibility() {
  // 1. Skip-To-Main-Content Keyboard Link
  const skipLinks = document.querySelectorAll(".skip-link");
  skipLinks.forEach((skipLink) => {
    skipLink.addEventListener("click", (e) => {
      const targetId = skipLink.getAttribute("href");
      if (targetId && targetId.startsWith("#")) {
        const target = document.querySelector(targetId);
        if (target) {
          e.preventDefault();
          target.setAttribute("tabindex", "-1");
          target.focus();
        }
      }
    });
  });

  // 2. Custom Buttons & Interactive Roles (Enter / Space activation)
  document.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      const target = e.target;
      if (!target) return;
      const role = target.getAttribute("role");
      const isCustomButton = role === "button" || target.classList.contains("custom-btn");
      if (isCustomButton && target.tagName !== "BUTTON" && target.tagName !== "A" && target.tagName !== "INPUT") {
        e.preventDefault();
        target.click();
      }
    }
  });

  // 3. Accessible Resume File Upload Area
  const uploadArea = document.getElementById("uploadArea");
  const resumeInput = document.getElementById("resumeInput");
  if (uploadArea && resumeInput) {
    // role="button" semantics are required for keyboard and assistive-technology access.
    if (!uploadArea.hasAttribute("role")) {
      uploadArea.setAttribute("role", "button");
    }
    if (!uploadArea.hasAttribute("tabindex")) {
      uploadArea.setAttribute("tabindex", "0");
    }
    if (!uploadArea.hasAttribute("aria-label")) {
      uploadArea.setAttribute("aria-label", "Upload resume file in PDF or DOCX format. Drag and drop or press enter to browse files.");
    }
    uploadArea.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        if (e.target.closest("#btnRemoveFile")) return;
        e.preventDefault();
        resumeInput.click();
      }
    });
  }

  // 4. Modal Dialogs: Focus Preservation, Trapping, and Escape Handling
  const focusableSelector = 'input:not([type="hidden"]):not([disabled]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]):not(.btn-close), .btn-close, a[href], [tabindex]:not([tabindex="-1"])';

  // Save element that had focus prior to opening modal
  document.addEventListener("show.bs.modal", (e) => {
    const modal = e.target;
    if (modal) {
      modal._triggerElement = document.activeElement;
      modal.setAttribute("aria-modal", "true");
      modal.setAttribute("role", "dialog");
    }
  });

  // Shift focus to first interactive field upon modal display
  document.addEventListener("shown.bs.modal", (e) => {
    const modal = e.target;
    if (modal) {
      const firstFocusable = modal.querySelector(focusableSelector);
      if (firstFocusable) {
        firstFocusable.focus();
      } else {
        modal.setAttribute("tabindex", "-1");
        modal.focus();
      }
    }
  });

  // Restore focus back to original trigger button when modal closes
  document.addEventListener("hidden.bs.modal", (e) => {
    const modal = e.target;
    if (modal && modal._triggerElement && typeof modal._triggerElement.focus === "function") {
      setTimeout(() => {
        try {
          modal._triggerElement.focus();
        } catch (_) { }
      }, 50);
    }
  });

  // 5. Offcanvas Drawers: Focus Preservation, Trapping, and Escape Handling
  document.addEventListener("show.bs.offcanvas", (e) => {
    const offcanvas = e.target;
    if (offcanvas) {
      offcanvas._triggerElement = document.activeElement;
      offcanvas.setAttribute("aria-modal", "true");
      offcanvas.setAttribute("role", "dialog");
    }
  });

  document.addEventListener("shown.bs.offcanvas", (e) => {
    const offcanvas = e.target;
    if (offcanvas) {
      const firstFocusable = offcanvas.querySelector(focusableSelector);
      if (firstFocusable) {
        firstFocusable.focus();
      } else {
        offcanvas.setAttribute("tabindex", "-1");
        offcanvas.focus();
      }
    }
  });

  document.addEventListener("hidden.bs.offcanvas", (e) => {
    const offcanvas = e.target;
    if (offcanvas && offcanvas._triggerElement && typeof offcanvas._triggerElement.focus === "function") {
      setTimeout(() => {
        try {
          offcanvas._triggerElement.focus();
        } catch (_) { }
      }, 50);
    }
  });

  // 6. Global Escape Key & Focus Trap within Modals and Drawers
  document.addEventListener("keydown", (e) => {
    // Escape key handling
    if (e.key === "Escape" || e.keyCode === 27) {
      const openModal = document.querySelector(".modal.show");
      if (openModal) {
        e.preventDefault();
        const bsModal = (window.bootstrap && window.bootstrap.Modal) ? window.bootstrap.Modal.getInstance(openModal) : null;
        if (bsModal) {
          bsModal.hide();
        } else {
          const closeBtn = openModal.querySelector('[data-bs-dismiss="modal"]');
          if (closeBtn) closeBtn.click();
        }
        return;
      }

      const openOffcanvas = document.querySelector(".offcanvas.show");
      if (openOffcanvas) {
        e.preventDefault();
        const bsOffcanvas = (window.bootstrap && window.bootstrap.Offcanvas) ? window.bootstrap.Offcanvas.getInstance(openOffcanvas) : null;
        if (bsOffcanvas) {
          bsOffcanvas.hide();
        } else {
          const closeBtn = openOffcanvas.querySelector('[data-bs-dismiss="offcanvas"]');
          if (closeBtn) closeBtn.click();
        }
        return;
      }
    }

    // Tab key trap inside open modal
    if (e.key === "Tab") {
      const openModal = document.querySelector(".modal.show");
      if (openModal) {
        const rawFocusables = Array.from(openModal.querySelectorAll(focusableSelector));
        const focusables = rawFocusables.filter((el) => {
          return el.offsetParent !== null || el === document.activeElement;
        });

        if (focusables.length > 0) {
          const firstFocusable = focusables[0];
          const lastFocusable = focusables[focusables.length - 1];

          if (e.shiftKey) {
            if (document.activeElement === firstFocusable || !openModal.contains(document.activeElement)) {
              e.preventDefault();
              lastFocusable.focus();
            }
          } else {
            if (document.activeElement === lastFocusable || !openModal.contains(document.activeElement)) {
              e.preventDefault();
              firstFocusable.focus();
            }
          }
        }
      }
    }
  });

  // 7. Accessibility Enhancements for Icon-Only Buttons and Accordions
  const iconButtons = document.querySelectorAll("button");
  iconButtons.forEach((btn) => {
    // If button has title but no aria-label, copy title to aria-label
    if (btn.hasAttribute("title") && !btn.hasAttribute("aria-label")) {
      const title = btn.getAttribute("title").trim();
      if (title) {
        btn.setAttribute("aria-label", title);
      }
    }
    // If close button missing aria-label
    if (btn.classList.contains("btn-close") && !btn.hasAttribute("aria-label")) {
      btn.setAttribute("aria-label", "Close");
    }
  });

  // 8. Tablist & Nav Pills ARIA State Synchronization
  const tabButtons = document.querySelectorAll('[role="tab"], [data-bs-toggle="tab"], [data-bs-toggle="pill"]');
  tabButtons.forEach((tab) => {
    tab.addEventListener("shown.bs.tab", (e) => {
      const activeTab = e.target;
      const prevTab = e.relatedTarget;
      if (activeTab) {
        activeTab.setAttribute("aria-selected", "true");
        activeTab.setAttribute("tabindex", "0");
      }
      if (prevTab) {
        prevTab.setAttribute("aria-selected", "false");
        prevTab.setAttribute("tabindex", "-1");
      }
    });
  });

  // 9. Accordion Collapses ARIA State Synchronization
  document.addEventListener("shown.bs.collapse", (e) => {
    const collapseEl = e.target;
    if (collapseEl && collapseEl.id) {
      const btn = document.querySelector(`[data-bs-target="#${collapseEl.id}"], [href="#${collapseEl.id}"]`);
      if (btn) btn.setAttribute("aria-expanded", "true");
    }
  });

  document.addEventListener("hidden.bs.collapse", (e) => {
    const collapseEl = e.target;
    if (collapseEl && collapseEl.id) {
      const btn = document.querySelector(`[data-bs-target="#${collapseEl.id}"], [href="#${collapseEl.id}"]`);
      if (btn) btn.setAttribute("aria-expanded", "false");
    }
  });

  // 10. Canvas Elements Image Role & Accessible Name Verification
  const canvases = document.querySelectorAll("canvas");
  canvases.forEach((canvas) => {
    if (!canvas.hasAttribute("role")) {
      canvas.setAttribute("role", "img");
    }
    if (!canvas.hasAttribute("aria-label")) {
      const label = canvas.id ? `${canvas.id.replace(/([A-Z])/g, " $1").toLowerCase()} chart` : "Data visualization chart";
      canvas.setAttribute("aria-label", label);
    }
  });

  // 11. Image Alt Text Verification
  const images = document.querySelectorAll("img");
  images.forEach((img) => {
    if (!img.hasAttribute("alt")) {
      img.setAttribute("alt", "");
    }
  });
}







/* ==============================================================================
   Password Strength Indicator & Show/Hide Password Toggle (#290)
   ============================================================================== */
function initPasswordStrengthIndicator() {
  const passwordInput = document.getElementById("regPassword");
  const toggleBtn = document.getElementById("togglePasswordBtn");
  const toggleIcon = document.getElementById("togglePasswordIcon");
  const container = document.getElementById("passwordStrengthContainer");
  const progressBar = document.getElementById("strengthProgressBar");
  const strengthLabel = document.getElementById("strengthLabel");
  const reqLength = document.getElementById("reqLength");
  const reqUpper = document.getElementById("reqUpper");
  const reqLower = document.getElementById("reqLower");
  const reqNumber = document.getElementById("reqNumber");
  const reqSpecial = document.getElementById("reqSpecial");
  const suggestionsBox = document.getElementById("passwordSuggestions");
  const suggestionsList = document.getElementById("suggestionsList");

  // Show / Hide Password toggle (buttons marked .toggle-password-visibility are
  // already handled by initPasswordToggle, skip them here so they do not flip twice)
  if (toggleBtn && passwordInput && !toggleBtn.classList.contains("toggle-password-visibility")) {
    toggleBtn.addEventListener("click", () => {
      const isPassword = passwordInput.getAttribute("type") === "password";
      const newType = isPassword ? "text" : "password";
      passwordInput.setAttribute("type", newType);
      toggleBtn.setAttribute("aria-label", isPassword ? "Hide password" : "Show password");
      toggleBtn.setAttribute("title", isPassword ? "Hide password" : "Show password");
      if (toggleIcon) {
        if (isPassword) {
          toggleIcon.classList.remove("fa-eye");
          toggleIcon.classList.add("fa-eye-slash");
        } else {
          toggleIcon.classList.remove("fa-eye-slash");
          toggleIcon.classList.add("fa-eye");
        }
      }
    });
  }

  if (!passwordInput) return;

  function evaluateStrength(val) {
    if (!val) {
      return {
        score: 0,
        percentage: 0,
        strength: "Empty",
        criteria: { length: false, upper: false, lower: false, number: false, special: false },
        suggestions: [
          "Use at least 8 characters.",
          "Include both uppercase and lowercase letters.",
          "Include at least one number (0-9).",
          "Include at least one special character (e.g. !@#$%^&*)."
        ]
      };
    }

    const hasLength = val.length >= 8;
    const hasUpper = /[A-Z]/.test(val);
    const hasLower = /[a-z]/.test(val);
    const hasNumber = /[0-9]/.test(val);
    const hasSpecial = /[!@#$%^&*()_+\-=\[\]{};':"\\|,.<>\/?~`]/.test(val);

    let count = 0;
    if (hasLength) count++;
    if (hasUpper) count++;
    if (hasLower) count++;
    if (hasNumber) count++;
    if (hasSpecial) count++;

    let score = count;
    if (!hasLength && score > 2) {
      score = 2;
    }

    let strength = "Weak";
    if (score >= 5) {
      strength = "Strong";
    } else if (score >= 3) {
      strength = "Medium";
    }

    const suggestions = [];
    if (!hasLength) suggestions.push("Use at least 8 characters.");
    if (!hasLower) suggestions.push("Add at least one lowercase letter (a-z).");
    if (!hasUpper) suggestions.push("Add at least one uppercase letter (A-Z).");
    if (!hasNumber) suggestions.push("Add at least one number (0-9).");
    if (!hasSpecial) suggestions.push("Add at least one special character (e.g. !@#$%^&*).");

    return {
      score: score,
      percentage: score * 20,
      strength: strength,
      criteria: {
        length: hasLength,
        upper: hasUpper,
        lower: hasLower,
        number: hasNumber,
        special: hasSpecial
      },
      suggestions: suggestions
    };
  }

  function setRequirementState(el, met) {
    if (!el) return;
    const icon = el.querySelector("i");
    if (met) {
      el.className = "req-item req-met";
      if (icon) {
        icon.className = "fa-solid fa-circle-check me-1";
      }
    } else {
      el.className = "req-item req-unmet";
      if (icon) {
        icon.className = "fa-regular fa-circle me-1";
      }
    }
  }

  function updateIndicator() {
    const val = passwordInput.value;
    if (!val) {
      if (container) container.classList.add("d-none");
      return;
    }

    if (container) container.classList.remove("d-none");

    const evaluation = evaluateStrength(val);

    // Update Progress Bar
    if (progressBar) {
      progressBar.style.width = evaluation.percentage + "%";
      progressBar.setAttribute("aria-valuenow", evaluation.percentage);
      progressBar.className = "progress-bar " + (
        evaluation.strength === "Strong" ? "strength-bar-strong" :
          evaluation.strength === "Medium" ? "strength-bar-medium" : "strength-bar-weak"
      );
    }

    // Update Strength Label
    if (strengthLabel) {
      strengthLabel.textContent = evaluation.strength;
      strengthLabel.className = "badge rounded-pill " + (
        evaluation.strength === "Strong" ? "strength-badge-strong" :
          evaluation.strength === "Medium" ? "strength-badge-medium" : "strength-badge-weak"
      );
    }

    // Update Requirement List
    setRequirementState(reqLength, evaluation.criteria.length);
    setRequirementState(reqUpper, evaluation.criteria.upper);
    setRequirementState(reqLower, evaluation.criteria.lower);
    setRequirementState(reqNumber, evaluation.criteria.number);
    setRequirementState(reqSpecial, evaluation.criteria.special);

    // Update Suggestions
    if (suggestionsBox && suggestionsList) {
      if (evaluation.suggestions.length > 0 && evaluation.strength !== "Strong") {
        suggestionsList.innerHTML = evaluation.suggestions.map(s => `<li>${s}</li>`).join("");
        suggestionsBox.classList.remove("d-none");
      } else {
        suggestionsList.innerHTML = "";
        suggestionsBox.classList.add("d-none");
      }
    }
  }

  passwordInput.addEventListener("input", updateIndicator);
  passwordInput.addEventListener("keyup", updateIndicator);
  passwordInput.addEventListener("paste", () => {
    setTimeout(updateIndicator, 20);
  });
}

/**
 * Session Expiration and Automatic Inactivity Logout Handler
 * - Monitors authenticated session duration and inactivity
 * - Displays accessible warning modal with real-time countdown before expiration
 * - Allows user to continue/extend session via Keep-Alive ping
 * - Automatically logs out and redirects to login on session expiration
 */
function initSessionTimeout() {
  if (window._sessionTimeoutInitialized) return;
  window._sessionTimeoutInitialized = true;

  let timeoutSeconds = 1800;
  let warningSeconds = 120;
  let keepAliveIntervalMs = 60000;
  let remainingSeconds = 1800;
  let countdownTimer = null;
  let isWarningVisible = false;
  let lastKeepAlivePing = Date.now();

  function formatTime(secs) {
    const m = Math.floor(secs / 60);
    const s = secs % 60;
    return `${m < 10 ? "0" : ""}${m}:${s < 10 ? "0" : ""}${s}`;
  }

  function ensureWarningBanner() {
    let bannerEl = document.getElementById("sessionExpiryBanner");
    if (!bannerEl) {
      bannerEl = document.createElement("aside");
      bannerEl.id = "sessionExpiryBanner";
      bannerEl.className = "session-warning-toast card border-warning shadow-lg d-none";
      bannerEl.setAttribute("role", "status");
      bannerEl.setAttribute("aria-live", "polite");
      bannerEl.setAttribute("aria-labelledby", "sessionExpiryBannerLabel");

      bannerEl.innerHTML = `
        <div class="card-body p-3">
          <div class="d-flex align-items-start justify-content-between gap-2 mb-2">
            <div class="d-flex align-items-center gap-2">
              <i class="fa-solid fa-clock text-warning fs-5" aria-hidden="true"></i>
              <h6 class="mb-0 fw-bold text-warning-emphasis" id="sessionExpiryBannerLabel">
                Session Expiring Soon
              </h6>
            </div>
            <button type="button" class="btn-close btn-sm" aria-label="Dismiss warning" id="btnSessionDismiss"></button>
          </div>
          <p class="small text-body mb-2" id="sessionExpiryModalDesc">
            Your session will expire in
            <strong class="text-danger session-countdown-timer-inline" id="sessionCountdownDisplay">${formatTime(warningSeconds)}</strong>
            due to inactivity. Unsaved text in this tab is saved automatically.
          </p>
          <div class="d-flex align-items-center justify-content-between gap-2">
            <a href="/logout?expired=0" class="btn btn-sm btn-outline-secondary" id="btnSessionLogout">
              Log Out
            </a>
            <button type="button" class="btn btn-sm btn-primary fw-semibold" id="btnExtendSession">
              <i class="fa-solid fa-rotate me-1" aria-hidden="true"></i> Stay signed in
            </button>
          </div>
        </div>
      `;
      document.body.appendChild(bannerEl);

      const btnExtend = bannerEl.querySelector("#btnExtendSession");
      if (btnExtend) {
        btnExtend.addEventListener("click", () => {
          extendSession();
        });
      }

      const btnDismiss = bannerEl.querySelector("#btnSessionDismiss");
      if (btnDismiss) {
        btnDismiss.addEventListener("click", () => {
          hideWarningBanner();
        });
      }
    }
    return bannerEl;
  }

  function showWarningBanner() {
    if (isWarningVisible) return;
    isWarningVisible = true;
    const bannerEl = ensureWarningBanner();
    bannerEl.classList.remove("d-none");
  }

  function hideWarningBanner() {
    if (!isWarningVisible) return;
    isWarningVisible = false;
    const bannerEl = document.getElementById("sessionExpiryBanner");
    if (bannerEl) {
      bannerEl.classList.add("d-none");
    }
  }

  function updateCountdownDisplay() {
    const displayEl = document.getElementById("sessionCountdownDisplay");
    if (displayEl) {
      displayEl.textContent = formatTime(Math.max(0, remainingSeconds));
      if (remainingSeconds <= 30) {
        displayEl.classList.add("text-danger");
      }
    }
  }

  function handleExpired() {
    if (countdownTimer) clearInterval(countdownTimer);
    if (window.SessionDraftManager && typeof window.SessionDraftManager.flushAllDrafts === "function") {
      window.SessionDraftManager.flushAllDrafts(window.location.pathname);
    }
    const nextPath = `${window.location.pathname || "/"}${window.location.search || ""}`;
    window.location.href = `/logout?expired=1&next=${encodeURIComponent(nextPath)}`;
  }

  function extendSession() {
    fetch("/api/session/keep-alive", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Requested-With": "XMLHttpRequest",
      },
    })
      .then((res) => {
        if (!res.ok) {
          throw new Error("Session expired");
        }
        return res.json();
      })
      .then((data) => {
        if (data.status === "ok") {
          remainingSeconds = data.remaining_seconds || timeoutSeconds;
          lastKeepAlivePing = Date.now();
          hideWarningBanner();
        } else {
          handleExpired();
        }
      })
      .catch(() => {
        handleExpired();
      });
  }

  fetch("/api/session/status", {
    headers: { "X-Requested-With": "XMLHttpRequest" }
  })
    .then((res) => res.json())
    .then((data) => {
      if (!data.authenticated) {
        return;
      }

      timeoutSeconds = data.timeout_seconds || 1800;
      warningSeconds = data.warning_seconds ?? 120;
      keepAliveIntervalMs = Math.max(5000, Number(data.keepalive_interval_seconds || 60) * 1000);
      remainingSeconds = data.remaining_seconds || timeoutSeconds;

      ensureWarningBanner();

      countdownTimer = setInterval(() => {
        remainingSeconds -= 1;

        if (remainingSeconds <= warningSeconds && remainingSeconds > 0) {
          showWarningBanner();
          updateCountdownDisplay();
        } else if (remainingSeconds <= 0) {
          updateCountdownDisplay();
          handleExpired();
        }
      }, 1000);

      const activityEvents = ["click", "keydown", "submit"];
      const onUserActivity = () => {
        if (isWarningVisible) return;
        const now = Date.now();
        if (now - lastKeepAlivePing >= keepAliveIntervalMs) {
          lastKeepAlivePing = now;
          fetch("/api/session/keep-alive", {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-Requested-With": "XMLHttpRequest",
            },
          })
            .then((r) => r.ok && r.json())
            .then((resData) => {
              if (resData && resData.status === "ok") {
                remainingSeconds = resData.remaining_seconds || timeoutSeconds;
              }
            })
            .catch(() => { });
        }
      };

      activityEvents.forEach((ev) => {
        window.addEventListener(ev, onUserActivity, { passive: true });
      });
    })
    .catch(() => { });
}

/**
 * Initializes thumbs-up / thumbs-down section feedback widgets on the dashboard (#302).
 * Allows students to rate sections, add optional comments, and later change their ratings.
 */
function initSectionFeedback() {
  const widgets = document.querySelectorAll(".section-feedback-widget");
  if (!widgets.length) return;

  const dashboardContainer = document.getElementById("dashboardContainer");
  const defaultAnalysisId = dashboardContainer ? dashboardContainer.dataset.analysisId : "";

  widgets.forEach((widget) => {
    const analysisId = widget.dataset.analysisId || defaultAnalysisId;
    const section = widget.dataset.section;
    if (!analysisId || !section) return;

    const rateBtns = widget.querySelectorAll(".btn-feedback-rate");
    const commentBox = widget.querySelector(".feedback-comment-box");
    const commentInput = widget.querySelector(".feedback-comment-input");
    const submitBtn = widget.querySelector(".btn-feedback-submit");
    const charCounter = widget.querySelector(".feedback-char-counter");
    const statusMsg = widget.querySelector(".feedback-status-msg");

    // Fetch existing user rating & comment if previously submitted
    fetch(`/api/analysis/${encodeURIComponent(analysisId)}/feedback?section=${encodeURIComponent(section)}`)
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data && data.success && data.feedback) {
          const fb = data.feedback;
          const currentRating = fb.rating; // 'up' or 'down'
          rateBtns.forEach((btn) => {
            const btnRating = btn.dataset.rating;
            if (btnRating === currentRating) {
              btn.classList.add("active");
              const icon = btn.querySelector("i");
              if (icon) {
                icon.className = btnRating === "up" ? "fa-solid fa-thumbs-up me-1" : "fa-solid fa-thumbs-down me-1";
              }
            } else {
              btn.classList.remove("active");
            }
          });

          if (fb.comment && commentInput) {
            commentInput.value = fb.comment;
            if (charCounter) charCounter.textContent = `${fb.comment.length}/500`;
            if (commentBox) commentBox.classList.remove("d-none");
          }
        }
      })
      .catch(() => { });

    // Live character counter on comment input
    if (commentInput && charCounter) {
      commentInput.addEventListener("input", () => {
        charCounter.textContent = `${commentInput.value.length}/500`;
      });
    }

    // Rate button click handler
    rateBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const rating = btn.dataset.rating;
        const comment = commentInput ? commentInput.value.trim() : "";

        fetch(`/api/analysis/${encodeURIComponent(analysisId)}/feedback`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            section: section,
            rating: rating,
            comment: comment || null,
          }),
        })
          .then((res) => res.json())
          .then((data) => {
            if (data.success) {
              rateBtns.forEach((b) => {
                b.classList.remove("active");
                const icon = b.querySelector("i");
                if (icon) {
                  icon.className = b.dataset.rating === "up" ? "fa-regular fa-thumbs-up me-1" : "fa-regular fa-thumbs-down me-1";
                }
              });

              btn.classList.add("active");
              const activeIcon = btn.querySelector("i");
              if (activeIcon) {
                activeIcon.className = rating === "up" ? "fa-solid fa-thumbs-up me-1" : "fa-solid fa-thumbs-down me-1";
              }

              if (commentBox) {
                if (rating === "down" || (commentInput && commentInput.value)) {
                  commentBox.classList.remove("d-none");
                }
              }

              if (statusMsg) {
                statusMsg.textContent = "Rating saved!";
                statusMsg.className = "feedback-status-msg text-success";
                setTimeout(() => {
                  if (statusMsg.textContent === "Rating saved!") statusMsg.textContent = "";
                }, 3000);
              }
            } else {
              if (statusMsg) {
                statusMsg.textContent = data.error || "Failed to save.";
                statusMsg.className = "feedback-status-msg text-danger";
              }
            }
          })
          .catch(() => {
            if (statusMsg) {
              statusMsg.textContent = "Error saving feedback.";
              statusMsg.className = "feedback-status-msg text-danger";
            }
          });
      });
    });

    // Save comment button click handler
    if (submitBtn) {
      submitBtn.addEventListener("click", () => {
        let activeRating = "up";
        rateBtns.forEach((b) => {
          if (b.classList.contains("active")) {
            activeRating = b.dataset.rating;
          }
        });

        const comment = commentInput ? commentInput.value.trim() : "";

        fetch(`/api/analysis/${encodeURIComponent(analysisId)}/feedback`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            section: section,
            rating: activeRating,
            comment: comment || null,
          }),
        })
          .then((res) => res.json())
          .then((data) => {
            if (data.success) {
              if (statusMsg) {
                statusMsg.textContent = "Comment saved!";
                statusMsg.className = "feedback-status-msg text-success";
                setTimeout(() => {
                  if (statusMsg.textContent === "Comment saved!") statusMsg.textContent = "";
                }, 3000);
              }
            } else {
              if (statusMsg) {
                statusMsg.textContent = data.error || "Failed to save comment.";
                statusMsg.className = "feedback-status-msg text-danger";
              }
            }
          })
          .catch(() => {
            if (statusMsg) {
              statusMsg.textContent = "Error saving comment.";
              statusMsg.className = "feedback-status-msg text-danger";
            }
          });
      });
    }
  });
}

/**
 * First-Time User Walkthrough & Feature Tour (#350).
 * Handles persistent dismissal via localStorage and session,
 * interactive multi-step navigation, direct jump to feature anchors, and reopening anytime.
 */
function initUserWalkthrough() {
  const walkthroughBanner = document.getElementById("userWalkthroughBanner");
  const dismissBtn = document.getElementById("btnDismissWalkthroughBanner");
  const openTourBtns = document.querySelectorAll(".btn-open-walkthrough");
  const walkthroughModalEl = document.getElementById("userWalkthroughModal");
  const modalDismissBtn = document.getElementById("btnDismissWalkthroughModal");
  const modalResetBtn = document.getElementById("btnResetWalkthroughState");
  const stepPanes = document.querySelectorAll(".walkthrough-step-pane");
  const stepIndicators = document.querySelectorAll(".walkthrough-step-indicator");
  const prevBtn = document.getElementById("btnWalkthroughPrev");
  const nextBtn = document.getElementById("btnWalkthroughNext");
  const actionNavBtns = document.querySelectorAll(".btn-walkthrough-nav");

  const STORAGE_KEY = "campus_placement_walkthrough_dismissed";

  // Check initial dismissal state from localStorage
  const isDismissed = localStorage.getItem(STORAGE_KEY) === "true";
  if (walkthroughBanner) {
    if (isDismissed) {
      walkthroughBanner.classList.add("d-none");
    } else {
      walkthroughBanner.classList.remove("d-none");
    }
  }

  function dismissWalkthrough() {
    localStorage.setItem(STORAGE_KEY, "true");
    if (walkthroughBanner) {
      walkthroughBanner.classList.add("d-none");
    }
    try {
      fetch("/api/walkthrough/dismiss", {
        method: "POST",
        headers: { "Content-Type": "application/json" }
      }).catch(() => { });
    } catch (e) { }
  }

  function resetWalkthrough() {
    localStorage.removeItem(STORAGE_KEY);
    if (walkthroughBanner) {
      walkthroughBanner.classList.remove("d-none");
    }
    try {
      fetch("/api/walkthrough/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" }
      }).catch(() => { });
    } catch (e) { }
  }

  if (dismissBtn) {
    dismissBtn.addEventListener("click", dismissWalkthrough);
  }

  if (modalDismissBtn) {
    modalDismissBtn.addEventListener("click", dismissWalkthrough);
  }

  if (modalResetBtn) {
    modalResetBtn.addEventListener("click", () => {
      resetWalkthrough();
      if (typeof bootstrap !== "undefined" && walkthroughModalEl) {
        const modal = bootstrap.Modal.getInstance(walkthroughModalEl);
        if (modal) modal.hide();
      }
    });
  }

  openTourBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      if (typeof bootstrap !== "undefined" && walkthroughModalEl) {
        const modal = bootstrap.Modal.getOrCreateInstance(walkthroughModalEl);
        modal.show();
      }
    });
  });

  // Multi-step modal navigation
  let currentStep = 1;
  const totalSteps = stepPanes.length || 4;

  function showStep(stepNum) {
    currentStep = Math.max(1, Math.min(stepNum, totalSteps));
    stepPanes.forEach((pane) => {
      const paneStep = parseInt(pane.dataset.step, 10);
      if (paneStep === currentStep) {
        pane.classList.remove("d-none");
        pane.classList.add("active");
      } else {
        pane.classList.add("d-none");
        pane.classList.remove("active");
      }
    });

    stepIndicators.forEach((ind) => {
      const indStep = parseInt(ind.dataset.step, 10);
      if (indStep === currentStep) {
        ind.classList.add("btn-primary", "text-white");
        ind.classList.remove("btn-outline-secondary", "bg-light");
      } else if (indStep < currentStep) {
        ind.classList.add("btn-outline-primary");
        ind.classList.remove("btn-primary", "text-white", "btn-outline-secondary");
      } else {
        ind.classList.add("btn-outline-secondary");
        ind.classList.remove("btn-primary", "text-white", "btn-outline-primary");
      }
    });

    if (prevBtn) {
      prevBtn.disabled = currentStep === 1;
    }
    if (nextBtn) {
      if (currentStep === totalSteps) {
        nextBtn.innerHTML = 'Finish Tour <i class="fa-solid fa-check ms-1"></i>';
        nextBtn.classList.remove("btn-primary");
        nextBtn.classList.add("btn-success");
      } else {
        nextBtn.innerHTML = 'Next Step <i class="fa-solid fa-arrow-right ms-1"></i>';
        nextBtn.classList.remove("btn-success");
        nextBtn.classList.add("btn-primary");
      }
    }
  }

  if (prevBtn) {
    prevBtn.addEventListener("click", () => {
      if (currentStep > 1) {
        showStep(currentStep - 1);
      }
    });
  }

  if (nextBtn) {
    nextBtn.addEventListener("click", () => {
      if (currentStep < totalSteps) {
        showStep(currentStep + 1);
      } else {
        dismissWalkthrough();
        if (typeof bootstrap !== "undefined" && walkthroughModalEl) {
          const modal = bootstrap.Modal.getInstance(walkthroughModalEl);
          if (modal) modal.hide();
        }
      }
    });
  }

  stepIndicators.forEach((btn) => {
    btn.addEventListener("click", () => {
      const stepNum = parseInt(btn.dataset.step, 10);
      if (!isNaN(stepNum)) {
        showStep(stepNum);
      }
    });
  });

  // Direct feature navigation buttons
  actionNavBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.target;
      if (target === "analysisForm" || target === "uploadArea") {
        if (typeof bootstrap !== "undefined" && walkthroughModalEl) {
          const modal = bootstrap.Modal.getInstance(walkthroughModalEl);
          if (modal) modal.hide();
        }
        const targetEl = document.getElementById("analysisForm") || document.getElementById("uploadArea");
        if (targetEl) {
          targetEl.scrollIntoView({ behavior: "smooth", block: "center" });
          const fileInput = document.getElementById("resumeInput");
          if (fileInput) fileInput.focus();
        }
      }
    });
  });

  if (stepPanes.length > 0) {
    showStep(1);
  }
}

/**
 * Password Visibility Toggle
 * Toggles input type between password and text with synchronized aria attributes and icons.
 */
function initPasswordToggle() {
  const toggleButtons = document.querySelectorAll(".toggle-password-visibility");
  toggleButtons.forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      const targetSelector = btn.getAttribute("data-target");
      const input = targetSelector
        ? document.querySelector(targetSelector)
        : btn.closest(".input-group")?.querySelector("input");

      if (!input) return;

      const isPassword = input.type === "password";
      input.type = isPassword ? "text" : "password";

      const icon = btn.querySelector("i");
      if (icon) {
        if (isPassword) {
          icon.classList.remove("fa-eye");
          icon.classList.add("fa-eye-slash");
        } else {
          icon.classList.remove("fa-eye-slash");
          icon.classList.add("fa-eye");
        }
      }

      const label = isPassword ? "Hide password" : "Show password";
      btn.setAttribute("aria-label", label);
      btn.setAttribute("title", label);
    });
  });
}

/**
 * Self-Introduction ('Tell Me About Yourself') Studio & Practice Coach (#432)
 * Manages 30s/60s/90s pitch length switching, real-time word count & speaking time updates,
 * script customization, and interactive practice evaluation.
 */
function initSelfIntroductionStudio() {
  const card = document.getElementById("selfIntroSectionCard");
  if (!card) return;

  // Hydrate initial data if available
  let selfIntroData = null;
  try {
    const raw = card.getAttribute("data-self-intro");
    if (raw) {
      selfIntroData = typeof raw === "string" ? JSON.parse(raw) : raw;
    }
  } catch (err) {
    console.warn("Failed to parse initial self-intro data:", err);
  }

  // Active state
  let currentDuration = 30; // 30, 60, or 90
  const scriptsState = {
    30: { script: "", structure: {} },
    60: { script: "", structure: {} },
    90: { script: "", structure: {} }
  };

  if (selfIntroData && selfIntroData.scripts) {
    if (selfIntroData.scripts["30s"]) {
      scriptsState[30].script = selfIntroData.scripts["30s"].script || "";
      scriptsState[30].structure = selfIntroData.scripts["30s"].structure_breakdown || {};
    }
    if (selfIntroData.scripts["60s"]) {
      scriptsState[60].script = selfIntroData.scripts["60s"].script || "";
      scriptsState[60].structure = selfIntroData.scripts["60s"].structure_breakdown || {};
    }
    if (selfIntroData.scripts["90s"]) {
      scriptsState[90].script = selfIntroData.scripts["90s"].script || "";
      scriptsState[90].structure = selfIntroData.scripts["90s"].structure_breakdown || {};
    }
  }

  // DOM Elements
  const lenBtns = card.querySelectorAll(".self-intro-len-btn");
  const scriptEditor = document.getElementById("selfIntroScriptEditor");
  const speakingTimeBadge = document.getElementById("selfIntroSpeakingTime");
  const wordCountBadge = document.getElementById("selfIntroWordCount");
  const focusText = document.getElementById("selfIntroFocusText");
  const btnCopyScript = document.getElementById("btnCopySelfIntroScript");
  const btnLoadPractice = document.getElementById("btnLoadIntoPractice");
  const practiceInput = document.getElementById("selfIntroPracticeInput");
  const practiceStats = document.getElementById("practiceInputStats");
  const btnAnalyzePractice = document.getElementById("btnAnalyzePracticePitch");
  const btnRegenerate = document.getElementById("btnRegenerateSelfIntro");
  const roleInput = document.getElementById("selfIntroRoleInput");
  const companyInput = document.getElementById("selfIntroCompanyInput");

  // Speaking time calculation helper (140 wpm rate)
  function computeLiveStats(text) {
    const words = (text || "").trim().split(/\s+/).filter(Boolean);
    const count = words.length;
    const seconds = count > 0 ? Math.round(count / (140 / 60)) : 0;
    let formatted = `${seconds}s`;
    if (seconds >= 60) {
      const m = Math.floor(seconds / 60);
      const s = seconds % 60;
      formatted = s > 0 ? `${m}m ${s}s` : `${m}m`;
    }
    return { wordCount: count, seconds, formatted };
  }

  // Update UI stats for the active editor
  function updateEditorStats() {
    if (!scriptEditor) return;
    const text = scriptEditor.value;
    scriptsState[currentDuration].script = text;
    const stats = computeLiveStats(text);
    if (speakingTimeBadge) speakingTimeBadge.textContent = stats.formatted;
    if (wordCountBadge) wordCountBadge.textContent = stats.wordCount;
  }

  // Duration length selector buttons
  lenBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      // Save current script before switching
      if (scriptEditor) {
        scriptsState[currentDuration].script = scriptEditor.value;
      }
      lenBtns.forEach((b) => {
        b.classList.remove("btn-primary", "active");
        b.classList.add("btn-outline-secondary");
      });
      btn.classList.remove("btn-outline-secondary");
      btn.classList.add("btn-primary", "active");

      currentDuration = parseInt(btn.getAttribute("data-duration"), 10) || 30;

      // Hydrate editor with target duration's script
      if (scriptEditor) {
        scriptEditor.value = scriptsState[currentDuration].script || "";
      }

      // Update focus hint
      if (focusText) {
        const struct = scriptsState[currentDuration].structure;
        let hint = "Present role, background, and alignment";
        if (struct && struct.present) {
          hint = struct.present;
        } else if (currentDuration === 30) {
          hint = "Present background & core value proposition";
        } else if (currentDuration === 60) {
          hint = "Present foundation & past top project impact";
        } else if (currentDuration === 90) {
          hint = "Full Present-Past-Future narrative with metrics and company alignment";
        }
        focusText.innerHTML = `<strong>Structure Focus:</strong> ${escapeHtml(hint)}`;
      }

      updateEditorStats();
    });
  });

  // Live input listener on the script editor
  if (scriptEditor) {
    scriptEditor.addEventListener("input", updateEditorStats);
  }

  // Copy Pitch to Clipboard
  if (btnCopyScript && scriptEditor) {
    btnCopyScript.addEventListener("click", () => {
      const text = scriptEditor.value.trim();
      if (!text) {
        if (typeof showToast === "function") showToast("Nothing to copy yet", "info");
        return;
      }
      navigator.clipboard.writeText(text).then(() => {
        const originalHtml = btnCopyScript.innerHTML;
        btnCopyScript.innerHTML = '<i class="fa-solid fa-check text-success me-1"></i> Copied!';
        setTimeout(() => {
          btnCopyScript.innerHTML = originalHtml;
        }, 2000);
      }).catch(() => {
        if (typeof showToast === "function") showToast("Failed to copy to clipboard", "error");
      });
    });
  }

  // Load into Practice Coach
  if (btnLoadPractice && practiceInput && scriptEditor) {
    btnLoadPractice.addEventListener("click", () => {
      practiceInput.value = scriptEditor.value;
      updatePracticeStats();
      practiceInput.focus();
      if (typeof showToast === "function") {
        showToast("Loaded pitch into Practice Coach! Adjust and click 'Analyze Pitch'.", "info");
      }
    });
  }

  // Practice input live stats
  function updatePracticeStats() {
    if (!practiceInput || !practiceStats) return;
    const text = practiceInput.value;
    const stats = computeLiveStats(text);
    practiceStats.textContent = `${stats.wordCount} words • ~${stats.formatted} speaking time`;
  }

  if (practiceInput) {
    practiceInput.addEventListener("input", updatePracticeStats);
  }

  // CSRF helper
  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  // Regenerate Button Handler
  if (btnRegenerate) {
    btnRegenerate.addEventListener("click", async () => {
      const analysisId = btnRegenerate.getAttribute("data-analysis-id");
      if (!analysisId) return;

      const role = roleInput ? roleInput.value.trim() : "";
      const company = companyInput ? companyInput.value.trim() : "";
      const spinner = document.getElementById("selfIntroSpinner");
      const icon = document.getElementById("selfIntroIcon");

      btnRegenerate.disabled = true;
      if (spinner) spinner.classList.remove("d-none");
      if (icon) icon.classList.add("d-none");

      try {
        const res = await fetch(`/api/self-introduction/${encodeURIComponent(analysisId)}/generate`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
            "X-Requested-With": "XMLHttpRequest"
          },
          body: JSON.stringify({ role_title: role, company_name: company })
        });
        const data = await res.json();
        if (res.ok && data.success && data.data && data.data.scripts) {
          const scripts = data.data.scripts;
          if (scripts["30s"]) {
            scriptsState[30].script = scripts["30s"].script || "";
            scriptsState[30].structure = scripts["30s"].structure_breakdown || {};
          }
          if (scripts["60s"]) {
            scriptsState[60].script = scripts["60s"].script || "";
            scriptsState[60].structure = scripts["60s"].structure_breakdown || {};
          }
          if (scripts["90s"]) {
            scriptsState[90].script = scripts["90s"].script || "";
            scriptsState[90].structure = scripts["90s"].structure_breakdown || {};
          }
          if (scriptEditor) {
            scriptEditor.value = scriptsState[currentDuration].script || "";
            updateEditorStats();
          }
          if (typeof showToast === "function") {
            showToast("Self-introduction scripts updated!", "success");
          }
        } else {
          if (typeof showToast === "function") {
            showToast(data.error || "Failed to regenerate self-introduction", "error");
          }
        }
      } catch (err) {
        console.error("Error regenerating self introduction:", err);
        if (typeof showToast === "function") {
          showToast("Network error while regenerating script.", "error");
        }
      } finally {
        btnRegenerate.disabled = false;
        if (spinner) spinner.classList.add("d-none");
        if (icon) icon.classList.remove("d-none");
      }
    });
  }

  // Analyze Practice Pitch
  if (btnAnalyzePractice) {
    btnAnalyzePractice.addEventListener("click", async () => {
      const analysisId = btnAnalyzePractice.getAttribute("data-analysis-id");
      if (!analysisId || !practiceInput) return;

      const text = practiceInput.value.trim();
      if (!text) {
        if (typeof showToast === "function") {
          showToast("Please enter or paste your practice pitch first.", "warning");
        }
        return;
      }

      const spinner = document.getElementById("practiceSpinner");
      const icon = document.getElementById("practiceIcon");
      const resultsPane = document.getElementById("practiceFeedbackResults");
      const placeholderPane = document.getElementById("practiceFeedbackPlaceholder");

      btnAnalyzePractice.disabled = true;
      if (spinner) spinner.classList.remove("d-none");
      if (icon) icon.classList.add("d-none");

      const role = roleInput ? roleInput.value.trim() : "";
      const company = companyInput ? companyInput.value.trim() : "";

      try {
        const res = await fetch(`/api/self-introduction/${encodeURIComponent(analysisId)}/practice`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
            "X-Requested-With": "XMLHttpRequest"
          },
          body: JSON.stringify({
            practice_text: text,
            target_duration: currentDuration,
            role_title: role,
            company_name: company
          })
        });

        const data = await res.json();
        if (res.ok && data.success && data.evaluation) {
          const evalData = data.evaluation;
          renderPracticeEvaluation(evalData);
          if (placeholderPane) placeholderPane.style.display = "none";
          if (resultsPane) resultsPane.style.display = "block";
          if (typeof showToast === "function") {
            showToast("Practice pitch evaluated successfully!", "success");
          }
        } else {
          if (typeof showToast === "function") {
            showToast(data.error || "Evaluation failed.", "error");
          }
        }
      } catch (err) {
        console.error("Error analyzing practice pitch:", err);
        if (typeof showToast === "function") {
          showToast("Network error while evaluating practice pitch.", "error");
        }
      } finally {
        btnAnalyzePractice.disabled = false;
        if (spinner) spinner.classList.add("d-none");
        if (icon) icon.classList.remove("d-none");
      }
    });
  }

  // Render Practice Feedback Helper
  function renderPracticeEvaluation(ev) {
    const scoreBadge = document.getElementById("practiceClarityScore");
    const verdictBadge = document.getElementById("practiceLengthVerdict");
    const overviewEl = document.getElementById("practiceFeedbackOverview");
    const strengthsEl = document.getElementById("practiceStrengthsList");
    const improvementsEl = document.getElementById("practiceImprovementsList");

    if (scoreBadge) {
      scoreBadge.textContent = `${ev.clarity_score || 85} / 100`;
    }
    if (verdictBadge) {
      verdictBadge.textContent = `${ev.length_verdict || 'Good Pacing'} (${ev.speaking_time_formatted || ''})`;
      if ((ev.length_verdict || "").toLowerCase().includes("ideal") || (ev.length_verdict || "").toLowerCase().includes("good")) {
        verdictBadge.className = "badge bg-success-subtle text-success border rounded-pill";
      } else {
        verdictBadge.className = "badge bg-warning-subtle text-warning border rounded-pill";
      }
    }

    // Structure checklist icons
    const struct = ev.structure_score || {};
    updateCheckmark("badgePresentCheck", struct.has_present);
    updateCheckmark("badgePastCheck", struct.has_past);
    updateCheckmark("badgeFutureCheck", struct.has_future);

    if (overviewEl) {
      overviewEl.textContent = ev.feedback_summary || "";
    }

    if (strengthsEl) {
      const items = ev.strengths || [];
      if (items.length > 0) {
        strengthsEl.innerHTML = `<h6 class="small fw-bold text-success mb-1"><i class="fa-solid fa-thumbs-up me-1"></i> Key Strengths:</h6><ul class="ps-3 mb-2 small text-secondary">${items.map(s => `<li>${escapeHtml(s)}</li>`).join("")}</ul>`;
      } else {
        strengthsEl.innerHTML = "";
      }
    }

    if (improvementsEl) {
      const items = ev.improvements || [];
      if (items.length > 0) {
        improvementsEl.innerHTML = `<h6 class="small fw-bold text-warning mb-1"><i class="fa-solid fa-lightbulb me-1"></i> Opportunities to Refine:</h6><ul class="ps-3 mb-0 small text-secondary">${items.map(s => `<li>${escapeHtml(s)}</li>`).join("")}</ul>`;
      } else {
        improvementsEl.innerHTML = "";
      }
    }
  }

  function updateCheckmark(elemId, isValid) {
    const el = document.getElementById(elemId);
    if (!el) return;
    if (isValid) {
      el.innerHTML = '<i class="fa-solid fa-circle-check text-success"></i>';
    } else {
      el.innerHTML = '<i class="fa-solid fa-circle-xmark text-danger"></i>';
    }
  }

  function escapeHtml(str) {
    if (!str) return "";
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
  }
}

/**
 * Company-Specific Interview Preparation Guide Selector & Dynamic Refresh (#541)
 * Enables students to select target companies and view contributor-maintained
 * typical hiring rounds, commonly tested topics, preparation tips, and freshness.
 */
export function initCompanyInterviewPrep() {
  const selector = document.getElementById("companyPrepSelector");
  if (!selector) return;

  selector.addEventListener("change", async function () {
    const selectedCompany = this.value;
    if (!selectedCompany) return;

    try {
      const resp = await fetch(`/api/interview/company-prep/${encodeURIComponent(selectedCompany)}`);
      if (!resp.ok) return;

      const payload = await resp.json();
      const prep = payload.data || {};
      const isFallback = Boolean(payload.is_fallback);

      // 1. Update Last Updated Date
      const lastUpdatedEl = document.getElementById("companyPrepLastUpdated");
      if (lastUpdatedEl) {
        lastUpdatedEl.textContent = prep.last_updated || "Unknown";
      }

      // 2. Update Fallback Indicators
      const fallbackBadge = document.getElementById("companyPrepFallbackBadge");
      const fallbackAlert = document.getElementById("companyPrepFallbackAlert");
      const fallbackTarget = document.getElementById("companyPrepFallbackTarget");

      if (isFallback) {
        if (fallbackBadge) fallbackBadge.classList.remove("d-none");
        if (fallbackAlert) fallbackAlert.classList.remove("d-none");
        if (fallbackTarget) fallbackTarget.textContent = prep.requested_company || selectedCompany;
      } else {
        if (fallbackBadge) fallbackBadge.classList.add("d-none");
        if (fallbackAlert) fallbackAlert.classList.add("d-none");
      }

      // 3. Render Typical Rounds
      const roundsList = document.getElementById("companyPrepRoundsList");
      if (roundsList && Array.isArray(prep.typical_rounds)) {
        roundsList.innerHTML = prep.typical_rounds
          .map(round => `<li class="list-group-item bg-transparent border-0 py-1 px-2 small text-secondary">${escapeHtml(round)}</li>`)
          .join("");
      }

      // 4. Render Commonly Tested Topics
      const topicsList = document.getElementById("companyPrepTopicsList");
      if (topicsList && Array.isArray(prep.commonly_tested_topics)) {
        topicsList.innerHTML = prep.commonly_tested_topics
          .map(topic => `<span class="badge bg-primary-subtle text-primary border border-primary-subtle rounded-pill py-1 px-2 small fw-normal">${escapeHtml(topic)}</span>`)
          .join("");
      }

      // 5. Render Preparation Tips
      const tipsList = document.getElementById("companyPrepTipsList");
      if (tipsList && Array.isArray(prep.preparation_tips)) {
        tipsList.innerHTML = prep.preparation_tips
          .map(tip => `<li class="small text-secondary mb-2 d-flex align-items-start"><i class="fa-solid fa-circle-check text-success me-2 mt-1 flex-shrink-0"></i><span>${escapeHtml(tip)}</span></li>`)
          .join("");
      }
    } catch (err) {
      console.error("Failed to fetch company prep guide:", err);
    }
  });
}
