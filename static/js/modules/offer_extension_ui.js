import { buildExtensionDraft, containsAcceptancePromise } from "./offer_extension.js";

function readCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") || "" : "";
}

function getIsoDateOffset(offsetDays) {
  const dt = new Date();
  dt.setDate(dt.getDate() + offsetDays);
  const y = dt.getFullYear();
  const m = String(dt.getMonth() + 1).padStart(2, "0");
  const d = String(dt.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

async function copyText(text, buttonEl, feedbackLabel) {
  if (!text) {
    return;
  }
  const original = buttonEl.textContent;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const tmp = document.createElement("textarea");
      tmp.value = text;
      tmp.setAttribute("readonly", "");
      tmp.style.position = "absolute";
      tmp.style.left = "-9999px";
      document.body.appendChild(tmp);
      tmp.select();
      document.execCommand("copy");
      tmp.remove();
    }
    buttonEl.textContent = feedbackLabel || "Copied!";
    setTimeout(() => {
      buttonEl.textContent = original;
    }, 1800);
  } catch {
    buttonEl.textContent = "Copy failed";
    setTimeout(() => {
      buttonEl.textContent = original;
    }, 1800);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("offerExtensionForm");
  if (!form) {
    return;
  }

  const studentNameEl = document.getElementById("extStudentName");
  const recipientEl = document.getElementById("extRecipientName");
  const companyEl = document.getElementById("extCompany");
  const roleEl = document.getElementById("extRole");
  const currentDeadlineEl = document.getElementById("extCurrentDeadline");
  const proposedDateEl = document.getElementById("extProposedDate");
  const toneEl = document.getElementById("extTone");
  const reasonEl = document.getElementById("extReasonKey");
  const customReasonGroup = document.getElementById("extCustomReasonGroup");
  const customReasonEl = document.getElementById("extCustomReason");
  const subjectOut = document.getElementById("extSubjectOutput");
  const bodyOut = document.getElementById("extBodyOutput");
  const alertEl = document.getElementById("offerExtensionAlert");
  const badgeEl = document.getElementById("extWindowBadge");
  const noteEl = document.getElementById("extWindowNote");
  const promiseWarningEl = document.getElementById("extPromiseWarning");
  const copySubjectBtn = document.getElementById("btnCopyExtSubject");
  const copyBodyBtn = document.getElementById("btnCopyExtBody");
  const copyFullBtn = document.getElementById("btnCopyExtFull");

  if (currentDeadlineEl && !currentDeadlineEl.value) {
    currentDeadlineEl.value = getIsoDateOffset(3);
  }
  if (proposedDateEl && !proposedDateEl.value) {
    proposedDateEl.value = getIsoDateOffset(9);
  }

  function collectPayload() {
    return {
      student_name: studentNameEl ? studentNameEl.value : "",
      recipient_name: recipientEl ? recipientEl.value : "",
      company: companyEl ? companyEl.value : "",
      role: roleEl ? roleEl.value : "",
      current_deadline: currentDeadlineEl ? currentDeadlineEl.value : "",
      proposed_new_date: proposedDateEl ? proposedDateEl.value : "",
      tone: toneEl ? toneEl.value : "warm_professional",
      reason_key: reasonEl ? reasonEl.value : "none",
      custom_reason: customReasonEl ? customReasonEl.value : "",
    };
  }

  function showAlert(kind, msg) {
    if (!alertEl) {
      return;
    }
    if (!msg) {
      alertEl.className = "alert d-none";
      alertEl.textContent = "";
      return;
    }
    alertEl.className = `alert alert-${kind}`;
    alertEl.textContent = msg;
  }

  function updateAssessmentBadge(assessment) {
    if (!badgeEl || !noteEl || !assessment) {
      return;
    }
    const levelClass = {
      ideal: "bg-success",
      moderate: "bg-primary",
      caution: "bg-warning text-dark",
      error: "bg-danger",
      info: "bg-secondary",
    };
    badgeEl.className = `badge ${levelClass[assessment.level] || "bg-secondary"}`;
    badgeEl.textContent = assessment.label || "";
    noteEl.textContent = assessment.note || "";
  }

  function checkEditedPromiseSafety() {
    if (!promiseWarningEl) {
      return;
    }
    const unsafe =
      containsAcceptancePromise(subjectOut ? subjectOut.value : "") ||
      containsAcceptancePromise(bodyOut ? bodyOut.value : "");
    promiseWarningEl.classList.toggle("d-none", !unsafe);
  }

  function toggleCustomReasonVisibility() {
    if (!customReasonGroup || !reasonEl) {
      return;
    }
    customReasonGroup.classList.toggle("d-none", reasonEl.value !== "custom");
  }

  function applyLocalDraft() {
    toggleCustomReasonVisibility();
    const res = buildExtensionDraft(collectPayload());
    if (!res.ok) {
      if (companyEl.value.trim() && roleEl.value.trim() && proposedDateEl.value.trim()) {
        showAlert("warning", res.error);
      }
      return;
    }
    showAlert("", "");
    if (subjectOut) {
      subjectOut.value = res.subject;
    }
    if (bodyOut) {
      bodyOut.value = res.body;
    }
    updateAssessmentBadge(res.assessment);
    checkEditedPromiseSafety();
  }

  form.addEventListener("input", applyLocalDraft);
  form.addEventListener("change", applyLocalDraft);

  form.addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const payload = collectPayload();
    try {
      const resp = await fetch("/api/offer-extension/generate", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {}),
        },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      if (!resp.ok || !data.success) {
        showAlert("danger", data.message || "Please review your inputs.");
        return;
      }
      showAlert("success", "Draft generated below. Feel free to edit any line before copying.");
      if (subjectOut) {
        subjectOut.value = data.draft.subject;
      }
      if (bodyOut) {
        bodyOut.value = data.draft.body;
      }
      updateAssessmentBadge(data.draft.extension_assessment);
      checkEditedPromiseSafety();
    } catch {
      applyLocalDraft();
    }
  });

  if (subjectOut) {
    subjectOut.addEventListener("input", checkEditedPromiseSafety);
  }
  if (bodyOut) {
    bodyOut.addEventListener("input", checkEditedPromiseSafety);
  }

  if (copySubjectBtn && subjectOut) {
    copySubjectBtn.addEventListener("click", () => {
      copyText(subjectOut.value, copySubjectBtn, "Copied Subject");
    });
  }
  if (copyBodyBtn && bodyOut) {
    copyBodyBtn.addEventListener("click", () => {
      copyText(bodyOut.value, copyBodyBtn, "Copied Body");
    });
  }
  if (copyFullBtn && subjectOut && bodyOut) {
    copyFullBtn.addEventListener("click", () => {
      const full = `Subject: ${subjectOut.value}\n\n${bodyOut.value}`;
      copyText(full, copyFullBtn, "Copied Full Email");
    });
  }

  toggleCustomReasonVisibility();
});
