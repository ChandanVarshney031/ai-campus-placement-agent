/**
 * Duplicate Job/Internship Application Confirmation Guard.
 *
 * Shows an accessible confirmation modal when the backend returns a
 * `possible_duplicate` / `requires_confirmation` warning (HTTP 409).
 * Uses safe DOM creation (`createElement` + `textContent`) exclusively so
 * untrusted company/role values can never inject HTML.
 */

const MODAL_ID = "duplicateApplicationWarningModal";
const BACKDROP_CLASS = "dup-warning-fallback-backdrop";

const FIELD_LABELS = {
  company: "Company",
  role: "Role",
  application_date: "Application Date",
};

function makeEl(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined && text !== null) el.textContent = String(text);
  return el;
}

function buildFieldRow(label, value, isMatched) {
  const row = makeEl(
    "div",
    isMatched ? "dup-warning-field dup-warning-field-matched" : "dup-warning-field",
  );
  if (isMatched) {
    row.dataset.matched = "true";
  }
  const labelText = isMatched ? `${label} (Matched)` : label;
  row.appendChild(makeEl("span", "dup-warning-field-label", labelText));
  row.appendChild(makeEl("span", "dup-warning-field-value", value || "Not specified"));
  return row;
}

function buildComparisonCard(title, fields) {
  const card = makeEl("div", "dup-warning-card");
  card.appendChild(makeEl("div", "dup-warning-card-title", title));
  fields.forEach(({ label, value, matched }) => {
    card.appendChild(buildFieldRow(label, value, matched));
  });
  return card;
}

function getOrCreateModalElement() {
  let modal = document.getElementById(MODAL_ID);
  if (modal) return modal;

  modal = makeEl("div", "modal fade dup-warning-modal");
  modal.id = MODAL_ID;
  modal.tabIndex = -1;
  modal.setAttribute("role", "dialog");
  modal.setAttribute("aria-modal", "true");
  modal.setAttribute("aria-labelledby", `${MODAL_ID}Title`);
  modal.setAttribute("aria-describedby", `${MODAL_ID}Desc`);
  modal.setAttribute("aria-hidden", "true");

  const dialog = makeEl("div", "modal-dialog modal-dialog-centered modal-lg");
  const content = makeEl("div", "modal-content shadow");

  const header = makeEl("div", "modal-header");
  const titleWrap = makeEl("div", "d-flex flex-wrap align-items-center gap-2");
  const title = makeEl("h5", "modal-title fw-bold mb-0", "Possible Duplicate Application Found");
  title.id = `${MODAL_ID}Title`;
  const badge = makeEl("span", "badge");
  badge.id = `${MODAL_ID}Badge`;
  titleWrap.append(title, badge);

  const closeBtn = makeEl("button", "btn-close");
  closeBtn.type = "button";
  closeBtn.setAttribute("aria-label", "Cancel and return to form");
  closeBtn.dataset.dupAction = "cancel";
  header.append(titleWrap, closeBtn);

  const body = makeEl("div", "modal-body");
  const desc = makeEl("p", "mb-2");
  desc.id = `${MODAL_ID}Desc`;
  const note = makeEl("p", "small text-muted mb-3");
  note.id = `${MODAL_ID}Note`;
  const matchedSummary = makeEl("p", "small fw-semibold mb-3");
  matchedSummary.id = `${MODAL_ID}MatchedSummary`;

  const comparison = makeEl("div", "dup-warning-comparison mb-3");
  comparison.id = `${MODAL_ID}Comparison`;

  const question = makeEl(
    "p",
    "small mb-2",
    "No existing application will be modified or deleted. What would you like to do?",
  );

  const errorBox = makeEl("div", "alert alert-danger py-2 px-3 small d-none mb-0");
  errorBox.id = `${MODAL_ID}Error`;
  errorBox.setAttribute("role", "alert");

  body.append(desc, note, matchedSummary, comparison, question, errorBox);

  const footer = makeEl("div", "modal-footer");
  const cancelBtn = makeEl("button", "btn btn-outline-secondary rounded-pill px-4", "Cancel");
  cancelBtn.type = "button";
  cancelBtn.id = `${MODAL_ID}CancelBtn`;
  cancelBtn.dataset.dupAction = "cancel";

  const continueBtn = makeEl("button", "btn btn-warning rounded-pill px-4 fw-semibold", "Continue Anyway");
  continueBtn.type = "button";
  continueBtn.id = `${MODAL_ID}ContinueBtn`;
  continueBtn.dataset.dupAction = "continue";

  footer.append(cancelBtn, continueBtn);
  content.append(header, body, footer);
  dialog.appendChild(content);
  modal.appendChild(dialog);
  document.body.appendChild(modal);
  return modal;
}

function removeFallbackBackdrop() {
  document.querySelectorAll(`.${BACKDROP_CLASS}`).forEach((el) => el.remove());
}

/**
 * Display the duplicate application confirmation modal.
 *
 * Returns a controller with `close()` and `setError(message)`.
 */
export function showDuplicateWarningModal(warningPayload, options = {}) {
  const { onCancel = () => {}, onConfirm = async () => {} } = options;
  const triggerEl = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const modal = getOrCreateModalElement();

  const matchLevel = warningPayload?.match_level === "high" ? "high" : "possible";
  const matchedFields = Array.isArray(warningPayload?.matched_fields)
    ? warningPayload.matched_fields
    : [];
  const matchedSet = new Set(matchedFields);
  const existing = warningPayload?.existing_application || {};
  const incoming = warningPayload?.new_application || {};
  const confirmationToken = String(warningPayload?.confirmation_token || "");

  const badge = document.getElementById(`${MODAL_ID}Badge`);
  if (badge) {
    badge.textContent = matchLevel === "high" ? "High Confidence" : "Possible Duplicate";
    badge.className = matchLevel === "high"
      ? "badge bg-danger-subtle text-danger border border-danger-subtle"
      : "badge bg-warning-subtle text-warning-emphasis border border-warning-subtle";
  }

  const desc = document.getElementById(`${MODAL_ID}Desc`);
  if (desc) {
    desc.textContent =
      warningPayload?.message ||
      "You may have already added a similar application. Please review before saving.";
  }

  const note = document.getElementById(`${MODAL_ID}Note`);
  if (note) {
    const noteText = warningPayload?.date_comparison_note || "";
    note.textContent = noteText;
    note.classList.toggle("d-none", !noteText);
  }

  const matchedSummary = document.getElementById(`${MODAL_ID}MatchedSummary`);
  if (matchedSummary) {
    const labels = matchedFields.map((key) => FIELD_LABELS[key] || key);
    matchedSummary.textContent = labels.length
      ? `Matched fields: ${labels.join(", ")}`
      : "Matched fields: Company, Role";
  }

  const comparison = document.getElementById(`${MODAL_ID}Comparison`);
  if (comparison) {
    comparison.replaceChildren(
      buildComparisonCard("Existing Application", [
        { label: "Company", value: existing.company, matched: matchedSet.has("company") },
        { label: "Role", value: existing.role, matched: matchedSet.has("role") },
        {
          label: "Application Date",
          value: existing.application_date,
          matched: matchedSet.has("application_date"),
        },
        { label: "Status", value: existing.status || "Applied", matched: false },
      ]),
      buildComparisonCard("New Application", [
        { label: "Company", value: incoming.company, matched: matchedSet.has("company") },
        { label: "Role", value: incoming.role, matched: matchedSet.has("role") },
        {
          label: "Application Date",
          value: incoming.application_date,
          matched: matchedSet.has("application_date"),
        },
      ]),
    );
  }

  const errorBox = document.getElementById(`${MODAL_ID}Error`);
  const setError = (msg) => {
    if (!errorBox) return;
    if (!msg) {
      errorBox.textContent = "";
      errorBox.classList.add("d-none");
    } else {
      errorBox.textContent = String(msg);
      errorBox.classList.remove("d-none");
    }
  };
  setError("");

  const cancelBtn = document.getElementById(`${MODAL_ID}CancelBtn`);
  const continueBtn = document.getElementById(`${MODAL_ID}ContinueBtn`);
  const closeBtn = modal.querySelector(".btn-close");
  let isSubmitting = false;
  let closed = false;

  const hasBootstrapModal = typeof window !== "undefined" && Boolean(window.bootstrap?.Modal);
  const bsModal = hasBootstrapModal
    ? window.bootstrap.Modal.getOrCreateInstance(modal, { backdrop: "static", keyboard: false })
    : null;

  const setBusy = (busy) => {
    isSubmitting = busy;
    if (cancelBtn) cancelBtn.disabled = busy;
    if (closeBtn) closeBtn.disabled = busy;
    if (continueBtn) {
      continueBtn.disabled = busy;
      continueBtn.textContent = busy ? "Saving..." : "Continue Anyway";
    }
  };
  setBusy(false);

  const onKeyDown = (event) => {
    if (event.key === "Escape" && !isSubmitting) {
      event.preventDefault();
      handleCancel();
    }
  };

  const cleanup = () => {
    if (closed) return;
    closed = true;
    document.removeEventListener("keydown", onKeyDown);
    if (cancelBtn) cancelBtn.onclick = null;
    if (closeBtn) closeBtn.onclick = null;
    if (continueBtn) continueBtn.onclick = null;
  };

  const close = () => {
    cleanup();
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
        // Ignore focus errors when trigger element is no longer mounted.
      }
    }
  };

  const handleCancel = () => {
    if (isSubmitting) return;
    close();
    onCancel();
  };

  const handleConfirm = async () => {
    if (isSubmitting) return;
    setError("");
    setBusy(true);
    try {
      const outcome = await onConfirm(confirmationToken);
      if (outcome && outcome.ok === false) {
        setBusy(false);
        setError(outcome.error || "Could not save application. Please try again.");
        return;
      }
      close();
    } catch (err) {
      setBusy(false);
      setError(err?.message || "Network error while saving application. Please try again.");
    }
  };

  if (cancelBtn) cancelBtn.onclick = handleCancel;
  if (closeBtn) closeBtn.onclick = handleCancel;
  if (continueBtn) continueBtn.onclick = handleConfirm;
  document.addEventListener("keydown", onKeyDown);

  if (bsModal) {
    bsModal.show();
  } else {
    removeFallbackBackdrop();
    const backdrop = makeEl("div", BACKDROP_CLASS);
    document.body.appendChild(backdrop);
    modal.classList.add("show", "d-block");
    modal.setAttribute("aria-hidden", "false");
  }

  if (cancelBtn && typeof cancelBtn.focus === "function") {
    cancelBtn.focus();
  }

  return { close, setError };
}

/**
 * Submit an application payload with built-in duplicate warning confirmation.
 */
export async function submitApplicationWithDuplicateGuard({
  url = "/api/applications",
  payload,
  csrfToken = "",
  fetchImpl = (...args) => globalThis.fetch(...args),
  onBeforeWarning = () => {},
  onCancel = () => {},
  onSuccess = () => {},
  onError = () => {},
}) {
  const send = async (body) => {
    const headers = { "Content-Type": "application/json" };
    if (csrfToken) headers["X-CSRFToken"] = csrfToken;
    const response = await fetchImpl(url, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
    });
    let data = {};
    try {
      data = await response.json();
    } catch {
      data = {};
    }
    return { response, data };
  };

  let firstAttempt;
  try {
    firstAttempt = await send(payload);
  } catch {
    onError("Network error while saving application. Your edits have been preserved.");
    return { status: "error" };
  }

  const { response, data } = firstAttempt;
  if (response.status === 409 && data?.possible_duplicate && data?.requires_confirmation) {
    onBeforeWarning(data);
    return new Promise((resolve) => {
      showDuplicateWarningModal(data, {
        onCancel: () => {
          onCancel(data);
          resolve({ status: "cancelled", warning: data });
        },
        onConfirm: async (confirmationToken) => {
          try {
            const confirmed = await send({
              ...payload,
              duplicate_confirmation_token: confirmationToken,
            });
            if (!confirmed.response.ok || !confirmed.data?.success) {
              const message =
                confirmed.data?.message ||
                confirmed.data?.error ||
                "Could not save application. Please review and try again.";
              return { ok: false, error: message };
            }
            await onSuccess(confirmed.data);
            resolve({ status: "created", data: confirmed.data, confirmedDuplicate: true });
            return { ok: true };
          } catch {
            return {
              ok: false,
              error: "Network error while saving application. Your edits have been preserved.",
            };
          }
        },
      });
    });
  }

  if (!response.ok || !data?.success) {
    onError(data?.message || data?.error || "Could not record application.");
    return { status: "error", data };
  }

  await onSuccess(data);
  return { status: "created", data, confirmedDuplicate: false };
}
