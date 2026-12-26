import {
  buildRejectionFeedbackDrafts,
  containsArgumentativeOrAccusingLanguage,
} from "./rejection_feedback.js";

function readCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") || "" : "";
}

async function copyText(text, buttonEl, successLabel) {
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
    buttonEl.textContent = successLabel || "Copied!";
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
  const form = document.getElementById("rejectionFeedbackForm");
  if (!form) {
    return;
  }

  const companyEl = document.getElementById("rfCompany");
  const roleEl = document.getElementById("rfRole");
  const roundSelectEl = document.getElementById("rfRoundSelect");
  const customRoundGroup = document.getElementById("rfCustomRoundGroup");
  const customRoundEl = document.getElementById("rfCustomRound");
  const studentNameEl = document.getElementById("rfStudentName");
  const recruiterNameEl = document.getElementById("rfRecruiterName");
  const interviewerNameEl = document.getElementById("rfInterviewerName");
  const topicEl = document.getElementById("rfDiscussionTopic");
  const toneEl = document.getElementById("rfTone");

  const alertEl = document.getElementById("rfAlertBanner");
  const accuseWarningEl = document.getElementById("rfToneWarning");

  const recSubjectEl = document.getElementById("rfRecruiterSubject");
  const recBodyEl = document.getElementById("rfRecruiterBody");
  const intSubjectEl = document.getElementById("rfInterviewerSubject");
  const intBodyEl = document.getElementById("rfInterviewerBody");

  const copyPairs = [
    ["btnCopyRecruiterSubject", recSubjectEl, "Copied Subject"],
    ["btnCopyRecruiterBody", recBodyEl, "Copied Email"],
    ["btnCopyRecruiterFull", null, "Copied Full Email"],
    ["btnCopyInterviewerSubject", intSubjectEl, "Copied Subject"],
    ["btnCopyInterviewerBody", intBodyEl, "Copied Email"],
    ["btnCopyInterviewerFull", null, "Copied Full Email"],
  ];

  function toggleCustomRoundVisibility() {
    if (!customRoundGroup || !roundSelectEl) {
      return;
    }
    customRoundGroup.classList.toggle("d-none", roundSelectEl.value !== "custom");
  }

  function collectPayload() {
    const selectedRound = roundSelectEl ? roundSelectEl.value : "technical_round_1";
    const resolvedRound =
      selectedRound === "custom" ? (customRoundEl ? customRoundEl.value : "") : selectedRound;
    return {
      company: companyEl ? companyEl.value : "",
      role: roleEl ? roleEl.value : "",
      round: resolvedRound,
      round_key: selectedRound,
      custom_round: customRoundEl ? customRoundEl.value : "",
      student_name: studentNameEl ? studentNameEl.value : "",
      recruiter_name: recruiterNameEl ? recruiterNameEl.value : "",
      interviewer_name: interviewerNameEl ? interviewerNameEl.value : "",
      discussion_topic: topicEl ? topicEl.value : "",
      tone: toneEl ? toneEl.value : "gracious_humble",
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

  function checkEditedToneSafety() {
    if (!accuseWarningEl) {
      return;
    }
    const texts = [
      recSubjectEl ? recSubjectEl.value : "",
      recBodyEl ? recBodyEl.value : "",
      intSubjectEl ? intSubjectEl.value : "",
      intBodyEl ? intBodyEl.value : "",
    ];
    const flagged = texts.some((t) => containsArgumentativeOrAccusingLanguage(t));
    accuseWarningEl.classList.toggle("d-none", !flagged);
  }

  function applyLocalDrafts() {
    toggleCustomRoundVisibility();
    const res = buildRejectionFeedbackDrafts(collectPayload());
    if (!res.ok) {
      if (companyEl.value.trim() && roleEl.value.trim()) {
        showAlert("warning", res.error);
      }
      return;
    }
    showAlert("", "");
    if (recSubjectEl) recSubjectEl.value = res.recruiter.subject;
    if (recBodyEl) recBodyEl.value = res.recruiter.body;
    if (intSubjectEl) intSubjectEl.value = res.interviewer.subject;
    if (intBodyEl) intBodyEl.value = res.interviewer.body;
    checkEditedToneSafety();
  }

  form.addEventListener("input", applyLocalDrafts);
  form.addEventListener("change", applyLocalDrafts);

  form.addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const payload = collectPayload();
    try {
      const resp = await fetch("/api/rejection-feedback/generate", {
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
      showAlert(
        "success",
        "Both drafts are ready below. Edit any line freely and remember a reply is not guaranteed."
      );
      if (recSubjectEl) recSubjectEl.value = data.drafts.recruiter_version.subject;
      if (recBodyEl) recBodyEl.value = data.drafts.recruiter_version.body;
      if (intSubjectEl) intSubjectEl.value = data.drafts.interviewer_version.subject;
      if (intBodyEl) intBodyEl.value = data.drafts.interviewer_version.body;
      checkEditedToneSafety();
    } catch {
      applyLocalDrafts();
    }
  });

  [recSubjectEl, recBodyEl, intSubjectEl, intBodyEl].forEach((el) => {
    if (el) {
      el.addEventListener("input", checkEditedToneSafety);
    }
  });

  copyPairs.forEach(([btnId, sourceEl, label]) => {
    const btn = document.getElementById(btnId);
    if (!btn) {
      return;
    }
    btn.addEventListener("click", () => {
      if (btnId === "btnCopyRecruiterFull" && recSubjectEl && recBodyEl) {
        copyText(`Subject: ${recSubjectEl.value}\n\n${recBodyEl.value}`, btn, label);
      } else if (btnId === "btnCopyInterviewerFull" && intSubjectEl && intBodyEl) {
        copyText(`Subject: ${intSubjectEl.value}\n\n${intBodyEl.value}`, btn, label);
      } else if (sourceEl) {
        copyText(sourceEl.value, btn, label);
      }
    });
  });

  toggleCustomRoundVisibility();
});
