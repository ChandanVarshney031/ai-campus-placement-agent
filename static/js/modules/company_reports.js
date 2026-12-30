/**
 * Company Information Issue Report Modal (Student-Facing).
 *
 * Opens from any `[data-report-company-btn]` trigger, pre-fills company context,
 * handles client/server validation, non-blocking recent-duplicate warnings, and
 * displays confirmation only after backend persistence succeeds (HTTP 201).
 * Uses safe DOM creation (`createElement` + `textContent`) exclusively.
 */

const MODAL_ID = "companyInfoReportModal";
const BACKDROP_CLASS = "company-report-fallback-backdrop";
const ENDPOINT = "/api/v1/company-reports";
const MIN_EXPLANATION = 10;
const MAX_EXPLANATION = 1500;

export const COMPANY_REPORT_CATEGORIES = [
  ["eligibility_criteria", "Eligibility Criteria"],
  ["cgpa_academic_requirements", "CGPA / Academic Requirements"],
  ["required_skills", "Required Skills"],
  ["interview_rounds", "Interview Rounds"],
  ["application_link", "Application Link"],
  ["application_deadline", "Application Deadline"],
  ["salary_package", "Salary / Package Information"],
  ["company_description", "Company Description"],
  ["job_internship_details", "Job / Internship Details"],
  ["other", "Other"],
];

function makeEl(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined && text !== null) el.textContent = String(text);
  return el;
}

function getCsrfToken() {
  return document.querySelector('meta[name="csrf-token"]')?.content || "";
}

function removeFallbackBackdrop() {
  document.querySelectorAll(`.${BACKDROP_CLASS}`).forEach((el) => el.remove());
}

function getOrCreateModal() {
  let modal = document.getElementById(MODAL_ID);
  if (modal) return modal;

  modal = makeEl("div", "modal fade company-report-modal");
  modal.id = MODAL_ID;
  modal.tabIndex = -1;
  modal.setAttribute("role", "dialog");
  modal.setAttribute("aria-modal", "true");
  modal.setAttribute("aria-labelledby", `${MODAL_ID}Title`);
  modal.setAttribute("aria-hidden", "true");

  const dialog = makeEl("div", "modal-dialog modal-dialog-centered");
  const content = makeEl("div", "modal-content shadow");

  const header = makeEl("div", "modal-header");
  const title = makeEl("h5", "modal-title fw-bold mb-0", "Report Company Information");
  title.id = `${MODAL_ID}Title`;
  const closeBtn = makeEl("button", "btn-close");
  closeBtn.type = "button";
  closeBtn.setAttribute("aria-label", "Close report dialog");
  closeBtn.dataset.reportAction = "cancel";
  header.append(title, closeBtn);

  const body = makeEl("div", "modal-body");

  // Form view
  const form = makeEl("form");
  form.id = `${MODAL_ID}Form`;
  form.noValidate = true;

  const companyChip = makeEl("div", "company-report-context-chip mb-3");
  const chipLabel = makeEl("span", "text-muted d-block small", "Reporting issue for");
  const chipName = makeEl("strong", "", "");
  chipName.id = `${MODAL_ID}CompanyName`;
  companyChip.append(chipLabel, chipName);

  const errorBox = makeEl("div", "alert alert-danger py-2 px-3 small d-none mb-3");
  errorBox.id = `${MODAL_ID}Error`;
  errorBox.setAttribute("role", "alert");

  const dupBox = makeEl("div", "company-report-dup-box d-none mb-3");
  dupBox.id = `${MODAL_ID}DuplicateBox`;
  dupBox.setAttribute("role", "alert");
  const dupMsg = makeEl("p", "small fw-semibold mb-1");
  dupMsg.id = `${MODAL_ID}DuplicateMsg`;
  const dupMeta = makeEl("p", "small text-muted mb-2");
  dupMeta.id = `${MODAL_ID}DuplicateMeta`;
  const dupActions = makeEl("div", "d-flex flex-wrap gap-2");
  const dupCancelBtn = makeEl("button", "btn btn-outline-secondary btn-sm rounded-pill px-3", "Cancel");
  dupCancelBtn.type = "button";
  dupCancelBtn.id = `${MODAL_ID}DupCancelBtn`;
  const dupConfirmBtn = makeEl(
    "button",
    "btn btn-warning btn-sm rounded-pill px-3 fw-semibold",
    "Submit Anyway",
  );
  dupConfirmBtn.type = "button";
  dupConfirmBtn.id = `${MODAL_ID}DupConfirmBtn`;
  dupActions.append(dupCancelBtn, dupConfirmBtn);
  dupBox.append(dupMsg, dupMeta, dupActions);

  // Field 1: Category
  const catGroup = makeEl("div", "mb-3");
  const catLabel = makeEl("label", "form-label small fw-semibold", "What information is incorrect? *");
  catLabel.setAttribute("for", `${MODAL_ID}Category`);
  const catSelect = makeEl("select", "form-select");
  catSelect.id = `${MODAL_ID}Category`;
  catSelect.name = "issue_category";
  catSelect.required = true;
  const defaultOpt = makeEl("option", "", "Select a category...");
  defaultOpt.value = "";
  catSelect.appendChild(defaultOpt);
  COMPANY_REPORT_CATEGORIES.forEach(([value, label]) => {
    const opt = makeEl("option", "", label);
    opt.value = value;
    catSelect.appendChild(opt);
  });
  catGroup.append(catLabel, catSelect);

  // Field 2: Explanation
  const expGroup = makeEl("div", "mb-3");
  const expLabel = makeEl("label", "form-label small fw-semibold", "Short Explanation (optional)");
  expLabel.id = `${MODAL_ID}ExplanationLabel`;
  expLabel.setAttribute("for", `${MODAL_ID}Explanation`);
  const expInput = makeEl("textarea", "form-control");
  expInput.id = `${MODAL_ID}Explanation`;
  expInput.name = "explanation";
  expInput.rows = 3;
  expInput.maxLength = MAX_EXPLANATION;
  expInput.placeholder = "Briefly explain what information is incorrect or outdated...";
  const expMeta = makeEl("div", "d-flex justify-content-between small text-muted mt-1");
  const expHint = makeEl("span", "", "Required when 'Other' is selected (10–1500 chars).");
  const expCount = makeEl("span", "", `0 / ${MAX_EXPLANATION}`);
  expCount.id = `${MODAL_ID}CharCount`;
  expMeta.append(expHint, expCount);
  expGroup.append(expLabel, expInput, expMeta);

  // Field 3: Optional Reference URL
  const urlGroup = makeEl("div", "mb-3");
  const urlLabel = makeEl("label", "form-label small fw-semibold", "Reference URL (optional)");
  urlLabel.setAttribute("for", `${MODAL_ID}ReferenceUrl`);
  const urlInput = makeEl("input", "form-control");
  urlInput.type = "url";
  urlInput.id = `${MODAL_ID}ReferenceUrl`;
  urlInput.name = "reference_url";
  urlInput.maxLength = 500;
  urlInput.placeholder = "https://official-careers.example.com/...";
  const urlHint = makeEl("div", "form-text", "Optional official source link (http:// or https://).");
  urlGroup.append(urlLabel, urlInput, urlHint);

  const privacyNote = makeEl(
    "p",
    "small text-muted mb-0",
    "Reports remain private for maintainer review and never automatically change the company guide.",
  );

  const footer = makeEl("div", "modal-footer");
  const cancelBtn = makeEl("button", "btn btn-outline-secondary rounded-pill px-4", "Cancel");
  cancelBtn.type = "button";
  cancelBtn.id = `${MODAL_ID}CancelBtn`;
  cancelBtn.dataset.reportAction = "cancel";
  const submitBtn = makeEl("button", "btn btn-primary rounded-pill px-4", "Submit Report");
  submitBtn.type = "submit";
  submitBtn.id = `${MODAL_ID}SubmitBtn`;
  footer.append(cancelBtn, submitBtn);

  form.append(companyChip, errorBox, dupBox, catGroup, expGroup, urlGroup, privacyNote, footer);

  // Success confirmation view (shown ONLY after HTTP 201 persistence confirmation)
  const successView = makeEl("div", "d-none text-center py-3");
  successView.id = `${MODAL_ID}Success`;
  const successTitle = makeEl("h6", "fw-bold mb-2", "Report Submitted Successfully!");
  const successText1 = makeEl(
    "p",
    "small mb-2",
    "Thank you for helping us improve company information. Your report has been submitted to the maintainer team for review.",
  );
  const successText2 = makeEl(
    "p",
    "small text-muted mb-3",
    "Your report has not been published or applied to the company guide.",
  );
  const successCloseBtn = makeEl("button", "btn btn-primary rounded-pill px-4", "Close");
  successCloseBtn.type = "button";
  successCloseBtn.id = `${MODAL_ID}SuccessCloseBtn`;
  successCloseBtn.dataset.reportAction = "cancel";
  successView.append(successTitle, successText1, successText2, successCloseBtn);

  body.append(form, successView);
  content.append(header, body);
  dialog.appendChild(content);
  modal.appendChild(dialog);
  document.body.appendChild(modal);
  return modal;
}

function showError(msg) {
  const el = document.getElementById(`${MODAL_ID}Error`);
  if (!el) return;
  if (!msg) {
    el.textContent = "";
    el.classList.add("d-none");
  } else {
    el.textContent = String(msg);
    el.classList.remove("d-none");
  }
}

function hideDuplicateBox() {
  const box = document.getElementById(`${MODAL_ID}DuplicateBox`);
  if (box) box.classList.add("d-none");
}

function showDuplicateBox(data) {
  const box = document.getElementById(`${MODAL_ID}DuplicateBox`);
  const msg = document.getElementById(`${MODAL_ID}DuplicateMsg`);
  const meta = document.getElementById(`${MODAL_ID}DuplicateMeta`);
  if (!box || !msg || !meta) return;
  msg.textContent =
    data?.message ||
    "You have recently submitted a similar report. Would you like to review it before submitting another?";
  const recent = data?.recent_report || {};
  const parts = [];
  if (recent.issue_category_label) parts.push(`Category: ${recent.issue_category_label}`);
  if (recent.status_label) parts.push(`Status: ${recent.status_label}`);
  if (recent.created_at) parts.push(`Submitted: ${recent.created_at.slice(0, 10)}`);
  meta.textContent = parts.join(" · ");
  box.classList.remove("d-none");
}

function validateClientPayload(payload) {
  if (!payload.issue_category) {
    return "Please select what information is incorrect.";
  }
  const exp = String(payload.explanation || "").trim();
  if (payload.issue_category === "other" && !exp) {
    return "Please provide a short explanation when selecting 'Other'.";
  }
  if (exp && exp.length < MIN_EXPLANATION) {
    return `Explanation must be at least ${MIN_EXPLANATION} characters long.`;
  }
  if (exp.length > MAX_EXPLANATION) {
    return `Explanation cannot exceed ${MAX_EXPLANATION} characters.`;
  }
  const url = String(payload.reference_url || "").trim();
  if (url) {
    try {
      const parsed = new URL(url);
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
        return "Reference URL must start with http:// or https://.";
      }
    } catch {
      return "Please enter a valid http:// or https:// reference URL.";
    }
  }
  return null;
}

/**
 * Open the Company Information Report modal pre-filled with company context.
 */
export function openCompanyReportModal(
  { companyId = "", companyName = "" } = {},
  { fetchImpl = (...args) => globalThis.fetch(...args), onSubmitted = () => {} } = {},
) {
  const triggerEl = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const modal = getOrCreateModal();
  const form = document.getElementById(`${MODAL_ID}Form`);
  const successView = document.getElementById(`${MODAL_ID}Success`);
  const companyNameEl = document.getElementById(`${MODAL_ID}CompanyName`);
  const catSelect = document.getElementById(`${MODAL_ID}Category`);
  const expLabel = document.getElementById(`${MODAL_ID}ExplanationLabel`);
  const expInput = document.getElementById(`${MODAL_ID}Explanation`);
  const charCount = document.getElementById(`${MODAL_ID}CharCount`);
  const urlInput = document.getElementById(`${MODAL_ID}ReferenceUrl`);
  const submitBtn = document.getElementById(`${MODAL_ID}SubmitBtn`);
  const cancelBtn = document.getElementById(`${MODAL_ID}CancelBtn`);
  const dupCancelBtn = document.getElementById(`${MODAL_ID}DupCancelBtn`);
  const dupConfirmBtn = document.getElementById(`${MODAL_ID}DupConfirmBtn`);
  const successCloseBtn = document.getElementById(`${MODAL_ID}SuccessCloseBtn`);
  const closeBtn = modal.querySelector(".btn-close");

  if (companyNameEl) companyNameEl.textContent = companyName || companyId || "Company";
  if (form) {
    form.reset();
    form.classList.remove("d-none");
  }
  if (successView) successView.classList.add("d-none");
  showError("");
  hideDuplicateBox();
  if (charCount) charCount.textContent = `0 / ${MAX_EXPLANATION}`;
  if (expLabel) expLabel.textContent = "Short Explanation (optional)";

  const hasBsModal = typeof window !== "undefined" && Boolean(window.bootstrap?.Modal);
  const bsModal = hasBsModal ? window.bootstrap.Modal.getOrCreateInstance(modal) : null;
  let busy = false;
  let closed = false;

  const setBusy = (nextBusy) => {
    busy = nextBusy;
    [submitBtn, cancelBtn, dupCancelBtn, dupConfirmBtn, closeBtn].forEach((btn) => {
      if (btn) btn.disabled = nextBusy;
    });
    if (submitBtn) submitBtn.textContent = nextBusy ? "Submitting..." : "Submit Report";
    if (dupConfirmBtn) dupConfirmBtn.textContent = nextBusy ? "Submitting..." : "Submit Anyway";
  };
  setBusy(false);

  const onKeyDown = (event) => {
    if (event.key === "Escape" && !busy) {
      event.preventDefault();
      close();
    }
  };

  const close = () => {
    if (closed) return;
    closed = true;
    document.removeEventListener("keydown", onKeyDown);
    if (bsModal) {
      bsModal.hide();
    } else {
      modal.classList.remove("show", "d-block");
      modal.setAttribute("aria-hidden", "true");
      removeFallbackBackdrop();
    }
    if (triggerEl && typeof triggerEl.focus === "function") {
      try {
        triggerEl.focus();
      } catch {
        // Ignore focus restoration issues.
      }
    }
  };

  const readPayload = (confirmDuplicate = false) => ({
    company_id: companyId || undefined,
    company_name: companyName || undefined,
    issue_category: catSelect?.value || "",
    explanation: (expInput?.value || "").trim(),
    reference_url: (urlInput?.value || "").trim(),
    confirm_duplicate: confirmDuplicate,
  });

  const submitReport = async (confirmDuplicate = false) => {
    if (busy) return;
    showError("");
    const payload = readPayload(confirmDuplicate);
    const clientErr = validateClientPayload(payload);
    if (clientErr) {
      showError(clientErr);
      return;
    }

    setBusy(true);
    try {
      const headers = { "Content-Type": "application/json" };
      const csrf = getCsrfToken();
      if (csrf) headers["X-CSRFToken"] = csrf;
      const resp = await fetchImpl(ENDPOINT, {
        method: "POST",
        headers,
        body: JSON.stringify(payload),
      });
      let data = {};
      try {
        data = await resp.json();
      } catch {
        data = {};
      }

      if (resp.status === 409 && data?.possible_duplicate) {
        setBusy(false);
        showDuplicateBox(data);
        return;
      }

      if (!resp.ok || !data?.success) {
        setBusy(false);
        showError(data?.error || "Could not submit report. Please try again.");
        return;
      }

      // Show confirmation only after backend confirms persistence.
      hideDuplicateBox();
      setBusy(false);
      if (form) form.classList.add("d-none");
      if (successView) successView.classList.remove("d-none");
      onSubmitted(data.report);
    } catch {
      setBusy(false);
      showError("Network error while submitting report. Please try again.");
    }
  };

  if (catSelect) {
    catSelect.onchange = () => {
      const required = catSelect.value === "other";
      if (expLabel) {
        expLabel.textContent = required ? "Short Explanation *" : "Short Explanation (optional)";
      }
      hideDuplicateBox();
    };
  }
  if (expInput && charCount) {
    expInput.oninput = () => {
      charCount.textContent = `${expInput.value.length} / ${MAX_EXPLANATION}`;
    };
  }
  if (form) {
    form.onsubmit = (e) => {
      e.preventDefault();
      submitReport(false);
    };
  }
  if (dupConfirmBtn) dupConfirmBtn.onclick = () => submitReport(true);
  if (dupCancelBtn) dupCancelBtn.onclick = () => hideDuplicateBox();
  if (cancelBtn) cancelBtn.onclick = close;
  if (closeBtn) closeBtn.onclick = close;
  if (successCloseBtn) successCloseBtn.onclick = close;
  document.addEventListener("keydown", onKeyDown);

  if (bsModal) {
    bsModal.show();
  } else {
    removeFallbackBackdrop();
    document.body.appendChild(makeEl("div", BACKDROP_CLASS));
    modal.classList.add("show", "d-block");
    modal.setAttribute("aria-hidden", "false");
  }

  if (catSelect && typeof catSelect.focus === "function") catSelect.focus();
  return { close };
}

export function initCompanyReportButtons() {
  document.addEventListener("click", (event) => {
    const trigger = event.target.closest("[data-report-company-btn]");
    if (!trigger) return;
    event.preventDefault();
    const companyId = trigger.getAttribute("data-company-id") || "";
    const companyName = trigger.getAttribute("data-company-name") || "";

    // If clicked from inside an open company profile modal, close it cleanly first.
    const openParentModal = trigger.closest(".modal.show");
    if (openParentModal && window.bootstrap?.Modal) {
      window.bootstrap.Modal.getInstance(openParentModal)?.hide();
    }
    openCompanyReportModal({ companyId, companyName });
  });
}

if (typeof document !== "undefined") {
  initCompanyReportButtons();
}
