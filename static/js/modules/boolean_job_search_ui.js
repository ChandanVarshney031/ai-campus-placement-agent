import { buildBooleanJobSearches } from "./boolean_job_search.js";

function readCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") || "" : "";
}

function createTextEl(tag, className, text) {
  const el = document.createElement(tag);
  if (className) {
    el.className = className;
  }
  el.textContent = text;
  return el;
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
  const form = document.getElementById("booleanSearchForm");
  if (!form) {
    return;
  }

  const roleEl = document.getElementById("bsTargetRole");
  const skillsEl = document.getElementById("bsSkills");
  const locationEl = document.getElementById("bsLocation");
  const exclusionsEl = document.getElementById("bsExclusions");
  const modeEl = document.getElementById("bsSkillsMode");
  const labelEl = document.getElementById("bsLabel");
  const alertEl = document.getElementById("bsAlertBanner");
  const saveBtn = document.getElementById("btnSaveBooleanSearch");

  const liOut = document.getElementById("bsLinkedinQuery");
  const indOut = document.getElementById("bsIndeedQuery");
  const gOut = document.getElementById("bsGoogleQuery");

  const liLink = document.getElementById("bsLinkedinLink");
  const indLink = document.getElementById("bsIndeedLink");
  const gLink = document.getElementById("bsGoogleLink");
  const savedContainer = document.getElementById("bsSavedSearchesList");

  function collectPayload() {
    return {
      target_role: roleEl ? roleEl.value : "",
      skills: skillsEl ? skillsEl.value : "",
      location: locationEl ? locationEl.value : "",
      exclusions: exclusionsEl ? exclusionsEl.value : "",
      skills_mode: modeEl ? modeEl.value : "any",
      label: labelEl ? labelEl.value : "",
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

  function updateBoardOutputs(res) {
    if (liOut) liOut.value = res.linkedin.query;
    if (indOut) indOut.value = res.indeed.query;
    if (gOut) gOut.value = res.google_jobs.query;
    if (liLink) liLink.href = res.linkedin.launch_url;
    if (indLink) indLink.href = res.indeed.launch_url;
    if (gLink) gLink.href = res.google_jobs.launch_url;
  }

  function renderSavedSearches(saved) {
    if (!savedContainer) {
      return;
    }
    savedContainer.innerHTML = "";
    if (!Array.isArray(saved) || saved.length === 0) {
      savedContainer.appendChild(
        createTextEl(
          "p",
          "small text-muted mb-0",
          "No saved search strings yet. Generate strings above and click 'Save Search Strings' to keep them handy."
        )
      );
      return;
    }

    saved.forEach((item) => {
      const card = createTextEl("div", "border rounded p-3 vstack gap-2", "");
      const header = createTextEl(
        "div",
        "d-flex flex-wrap justify-content-between align-items-center gap-2",
        ""
      );
      header.appendChild(createTextEl("strong", "small", item.label || item.target_role));

      const actions = createTextEl("div", "d-flex gap-2", "");
      const loadBtn = createTextEl("button", "btn btn-outline-primary btn-sm py-0 px-2", "Load");
      loadBtn.type = "button";
      loadBtn.addEventListener("click", () => {
        if (roleEl) roleEl.value = item.target_role || "";
        if (skillsEl) skillsEl.value = Array.isArray(item.skills) ? item.skills.join(", ") : "";
        if (locationEl) locationEl.value = item.location || "";
        if (exclusionsEl) exclusionsEl.value = Array.isArray(item.exclusions) ? item.exclusions.join(", ") : "";
        if (modeEl) modeEl.value = item.skills_mode || "any";
        if (labelEl) labelEl.value = item.label || "";
        const local = buildBooleanJobSearches(collectPayload());
        if (local.ok) {
          updateBoardOutputs(local);
          showAlert("info", `Loaded saved search '${item.label}'.`);
        }
      });

      const delBtn = createTextEl("button", "btn btn-outline-danger btn-sm py-0 px-2", "Delete");
      delBtn.type = "button";
      delBtn.addEventListener("click", async () => {
        const resp = await fetch(`/api/boolean-search/saved/${encodeURIComponent(item.id)}`, {
          method: "DELETE",
          headers: readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {},
        });
        const data = await resp.json().catch(() => ({}));
        if (resp.ok && data.success) {
          renderSavedSearches(data.saved);
          showAlert("info", "Saved search removed.");
        }
      });

      actions.appendChild(loadBtn);
      actions.appendChild(delBtn);
      header.appendChild(actions);
      card.appendChild(header);

      [
        ["LinkedIn", item.linkedin_query],
        ["Indeed", item.indeed_query],
        ["Google Jobs", item.google_jobs_query],
      ].forEach(([boardLabel, qStr]) => {
        const row = createTextEl("div", "small bg-light p-2 rounded font-monospace", `${boardLabel}: ${qStr}`);
        card.appendChild(row);
      });

      savedContainer.appendChild(card);
    });
  }

  function applyLocalPreview() {
    const res = buildBooleanJobSearches(collectPayload());
    if (!res.ok) {
      if (roleEl && roleEl.value.trim()) {
        showAlert("warning", res.error);
      }
      return;
    }
    showAlert("", "");
    updateBoardOutputs(res);
  }

  form.addEventListener("input", applyLocalPreview);
  form.addEventListener("change", applyLocalPreview);

  form.addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const payload = collectPayload();
    const local = buildBooleanJobSearches(payload);
    if (!local.ok) {
      showAlert("danger", local.error);
      return;
    }

    try {
      const resp = await fetch("/api/boolean-search/generate", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {}),
        },
        body: JSON.stringify(payload),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || !data.success) {
        showAlert("danger", data.message || "Invalid search inputs.");
        return;
      }
      updateBoardOutputs({
        linkedin: data.variants.linkedin,
        indeed: data.variants.indeed,
        google_jobs: data.variants.google_jobs,
      });
      showAlert("success", "Boolean search strings updated for LinkedIn, Indeed, and Google Jobs.");
    } catch {
      updateBoardOutputs(local);
    }
  });

  if (saveBtn) {
    saveBtn.addEventListener("click", async () => {
      const payload = collectPayload();
      const resp = await fetch("/api/boolean-search/saved", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {}),
        },
        body: JSON.stringify(payload),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || !data.success) {
        showAlert("danger", data.message || "Enter valid search details before saving.");
        return;
      }
      renderSavedSearches(data.saved);
      updateBoardOutputs({
        linkedin: data.generated.variants.linkedin,
        indeed: data.generated.variants.indeed,
        google_jobs: data.generated.variants.google_jobs,
      });
      showAlert("success", `Saved search '${data.record.label}'.`);
    });
  }

  [
    ["btnCopyLinkedin", liOut, "Copied LinkedIn"],
    ["btnCopyIndeed", indOut, "Copied Indeed"],
    ["btnCopyGoogle", gOut, "Copied Google Jobs"],
  ].forEach(([btnId, outEl, label]) => {
    const btn = document.getElementById(btnId);
    if (btn && outEl) {
      btn.addEventListener("click", () => copyText(outEl.value, btn, label));
    }
  });

  fetch("/api/boolean-search/saved")
    .then((r) => (r.ok ? r.json() : null))
    .then((d) => {
      if (d && d.success && Array.isArray(d.saved)) {
        renderSavedSearches(d.saved);
      }
    })
    .catch(() => {});
});
