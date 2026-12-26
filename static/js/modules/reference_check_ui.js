import { buildRefereeBriefingNote, computeChecklistStats } from "./reference_check.js";

function readCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") || "" : "";
}

function getIsoDateOffset(days) {
  const dt = new Date();
  dt.setDate(dt.getDate() + days);
  const y = dt.getFullYear();
  const m = String(dt.getMonth() + 1).padStart(2, "0");
  const d = String(dt.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

async function copyText(text, btn, feedbackLabel) {
  if (!text) {
    return;
  }
  const orig = btn.textContent;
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
    btn.textContent = feedbackLabel || "Copied!";
    setTimeout(() => {
      btn.textContent = orig;
    }, 1800);
  } catch {
    btn.textContent = "Copy failed";
    setTimeout(() => {
      btn.textContent = orig;
    }, 1800);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const briefingForm = document.getElementById("refBriefingForm");
  if (!briefingForm) {
    return;
  }

  const refNameEl = document.getElementById("rcRefereeName");
  const refTitleEl = document.getElementById("rcRefereeTitle");
  const relEl = document.getElementById("rcRelationship");
  const contactEl = document.getElementById("rcContactNote");
  const roleEl = document.getElementById("rcTargetRole");
  const companyEl = document.getElementById("rcTargetCompany");
  const keyPointsEl = document.getElementById("rcKeyPoints");
  const deadlineEl = document.getElementById("rcDeadline");
  const studentNameEl = document.getElementById("rcStudentName");

  const alertEl = document.getElementById("rcAlertBanner");
  const subjectOut = document.getElementById("rcBriefingSubject");
  const noteOut = document.getElementById("rcBriefingOutput");
  const saveRefereeBtn = document.getElementById("btnSavePrivateReferee");
  const copyNoteBtn = document.getElementById("btnCopyBriefingNote");
  const copyFullBtn = document.getElementById("btnCopyBriefingFull");

  const checklistContainer = document.getElementById("rcChecklistContainer");
  const checklistStatusEl = document.getElementById("rcChecklistStatus");
  const progressBarEl = document.getElementById("rcProgressBar");
  const refereeListEl = document.getElementById("rcPrivateRefereesList");

  if (deadlineEl && !deadlineEl.value) {
    deadlineEl.value = getIsoDateOffset(5);
  }

  function collectPayload() {
    return {
      referee_name: refNameEl ? refNameEl.value : "",
      referee_title: refTitleEl ? refTitleEl.value : "",
      relationship: relEl ? relEl.value : "internship_manager",
      contact_note: contactEl ? contactEl.value : "",
      target_role: roleEl ? roleEl.value : "",
      target_company: companyEl ? companyEl.value : "",
      key_points: keyPointsEl ? keyPointsEl.value : "",
      deadline: deadlineEl ? deadlineEl.value : "",
      student_name: studentNameEl ? studentNameEl.value : "",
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

  function applyLocalBriefingPreview() {
    const res = buildRefereeBriefingNote(collectPayload());
    if (!res.ok) {
      return;
    }
    if (subjectOut) subjectOut.value = res.subject;
    if (noteOut) noteOut.value = res.note;
  }

  briefingForm.addEventListener("input", applyLocalBriefingPreview);
  briefingForm.addEventListener("change", applyLocalBriefingPreview);

  briefingForm.addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const payload = collectPayload();
    try {
      const resp = await fetch("/api/reference-check/briefing", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {}),
        },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      if (!resp.ok || !data.success) {
        showAlert("danger", data.message || "Enter referee name, role, and deadline.");
        return;
      }
      showAlert("success", "Briefing note generated. You can edit, copy, or save this referee privately.");
      if (subjectOut) subjectOut.value = data.briefing.subject;
      if (noteOut) noteOut.value = data.briefing.note;
    } catch {
      applyLocalBriefingPreview();
    }
  });

  function createSafeTextEl(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    el.textContent = text;
    return el;
  }

  function renderPrivateReferees(referees) {
    if (!refereeListEl) {
      return;
    }
    refereeListEl.innerHTML = "";
    if (!Array.isArray(referees) || referees.length === 0) {
      const empty = createSafeTextEl(
        "p",
        "small text-muted mb-0",
        "No referees saved yet. Fill out a referee's details above and click 'Save Private Referee' to track their confirmation privately."
      );
      refereeListEl.appendChild(empty);
      return;
    }

    referees.forEach((ref) => {
      const card = document.createElement("div");
      card.className = "border rounded p-3";
      card.dataset.refereeId = ref.id;

      const header = document.createElement("div");
      header.className = "d-flex flex-wrap justify-content-between align-items-start gap-2 mb-2";

      const titleWrap = document.createElement("div");
      titleWrap.appendChild(createSafeTextEl("strong", "", ref.referee_name));
      if (ref.referee_title) {
        titleWrap.appendChild(createSafeTextEl("span", " text-muted small ms-1", `(${ref.referee_title})`));
      }
      const metaText = [
        ref.target_company ? `${ref.target_role} @ ${ref.target_company}` : ref.target_role,
        ref.deadline_display ? `Due ${ref.deadline_display}` : "",
      ]
        .filter(Boolean)
        .join(" · ");
      titleWrap.appendChild(createSafeTextEl("div", "small text-muted", metaText));
      if (ref.contact_note) {
        titleWrap.appendChild(createSafeTextEl("div", "small text-secondary", `Private contact note: ${ref.contact_note}`));
      }

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-outline-danger btn-sm py-0 px-2";
      delBtn.textContent = "Remove";
      delBtn.addEventListener("click", async () => {
        const r = await fetch(`/api/reference-check/referees/${encodeURIComponent(ref.id)}`, {
          method: "DELETE",
          headers: readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {},
        });
        const d = await r.json().catch(() => ({}));
        if (r.ok && d.success) {
          renderPrivateReferees(d.referees);
          showAlert("info", "Private referee entry removed.");
        }
      });

      header.appendChild(titleWrap);
      header.appendChild(delBtn);
      card.appendChild(header);

      const checksRow = document.createElement("div");
      checksRow.className = "d-flex flex-wrap gap-3 pt-1";

      [
        ["permission_confirmed", "Permission confirmed"],
        ["briefing_sent", "Briefing sent"],
        ["check_completed", "Reference confirmed / submitted"],
      ].forEach(([fieldKey, labelText]) => {
        const wrap = document.createElement("label");
        wrap.className = "form-check-label small d-flex align-items-center gap-1";
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.className = "form-check-input mt-0";
        cb.checked = Boolean(ref[fieldKey]);
        cb.addEventListener("change", async () => {
          const r = await fetch(`/api/reference-check/referees/${encodeURIComponent(ref.id)}`, {
            method: "PATCH",
            headers: {
              "Content-Type": "application/json",
              ...(readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {}),
            },
            body: JSON.stringify({ [fieldKey]: cb.checked }),
          });
          const d = await r.json().catch(() => ({}));
          if (r.ok && d.success) {
            renderPrivateReferees(d.referees);
          }
        });
        wrap.appendChild(cb);
        wrap.appendChild(document.createTextNode(labelText));
        checksRow.appendChild(wrap);
      });

      card.appendChild(checksRow);
      refereeListEl.appendChild(card);
    });
  }

  if (saveRefereeBtn) {
    saveRefereeBtn.addEventListener("click", async () => {
      const payload = collectPayload();
      const r = await fetch("/api/reference-check/referees", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {}),
        },
        body: JSON.stringify(payload),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok || !data.success) {
        showAlert("danger", data.message || "Enter referee name, role, and deadline before saving.");
        return;
      }
      renderPrivateReferees(data.state.referees);
      if (noteOut && data.entry && data.entry.briefing_note) {
        noteOut.value = data.entry.briefing_note;
      }
      showAlert("success", `Saved private referee ${data.entry.referee_name} to your confirmation tracker.`);
    });
  }

  function updateChecklistProgressUi(checkedIds, total) {
    const stats = computeChecklistStats(total, checkedIds);
    if (progressBarEl) {
      progressBarEl.style.width = `${stats.completionPct}%`;
      progressBarEl.setAttribute("aria-valuenow", String(stats.completionPct));
      progressBarEl.textContent = `${stats.checkedCount}/${stats.totalCount} (${stats.completionPct}%)`;
    }
  }

  if (checklistContainer) {
    checklistContainer.addEventListener("change", async (evt) => {
      const target = evt.target;
      if (!target || !target.classList.contains("rc-checklist-checkbox")) {
        return;
      }
      const allBoxes = Array.from(checklistContainer.querySelectorAll(".rc-checklist-checkbox"));
      const checkedIds = allBoxes.filter((cb) => cb.checked).map((cb) => cb.value);
      updateChecklistProgressUi(checkedIds, allBoxes.length);

      try {
        const resp = await fetch("/api/reference-check/checklist", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {}),
          },
          body: JSON.stringify({ checked_ids: checkedIds }),
        });
        const data = await resp.json();
        if (resp.ok && data.success && checklistStatusEl) {
          checklistStatusEl.textContent = `Saved (${data.checked_count}/${data.total_count} complete)`;
        }
      } catch {
        if (checklistStatusEl) {
          checklistStatusEl.textContent = "Unable to save right now";
        }
      }
    });
  }

  if (copyNoteBtn && noteOut) {
    copyNoteBtn.addEventListener("click", () => {
      copyText(noteOut.value, copyNoteBtn, "Copied Note");
    });
  }
  if (copyFullBtn && subjectOut && noteOut) {
    copyFullBtn.addEventListener("click", () => {
      copyText(`Subject: ${subjectOut.value}\n\n${noteOut.value}`, copyFullBtn, "Copied Full Email");
    });
  }

  // Hydrate client handlers onto server-rendered referee cards on load
  fetch("/api/reference-check/state")
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => {
      if (data && data.success && Array.isArray(data.referees)) {
        renderPrivateReferees(data.referees);
      }
    })
    .catch(() => {});
});
