import { formatWatchStatusBadge, validatePublicWatchUrl } from "./careers_watcher.js";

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

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("careersWatchForm");
  if (!form) {
    return;
  }

  const companyEl = document.getElementById("cwCompanyName");
  const urlEl = document.getElementById("cwCareersUrl");
  const keywordsEl = document.getElementById("cwRoleKeywords");
  const alertEl = document.getElementById("cwAlertBanner");
  const countBadgeEl = document.getElementById("cwCountBadge");
  const watchesListEl = document.getElementById("cwWatchesList");
  const notifListEl = document.getElementById("cwNotificationsList");
  const checkNowBtn = document.getElementById("btnRunCareersCheckNow");
  const markReadBtn = document.getElementById("btnMarkCareersNotifsRead");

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

  function renderNotifications(notifications) {
    if (!notifListEl) {
      return;
    }
    notifListEl.innerHTML = "";
    if (!Array.isArray(notifications) || notifications.length === 0) {
      notifListEl.appendChild(
        createTextEl(
          "p",
          "small text-muted mb-0",
          "No new role notifications yet. Add a careers page and run a check to establish baselines."
        )
      );
      return;
    }

    notifications.forEach((n) => {
      const card = createTextEl(
        "div",
        `border rounded p-3 vstack gap-1 ${n.is_read ? "bg-light" : "bg-white border-success"}`,
        ""
      );
      const top = createTextEl(
        "div",
        "d-flex justify-content-between align-items-center gap-2",
        ""
      );
      top.appendChild(createTextEl("strong", "small", n.company_name));
      if (!n.is_read) {
        top.appendChild(createTextEl("span", "badge bg-success", "New"));
      }
      card.appendChild(top);
      card.appendChild(createTextEl("div", "small", n.message));

      const link = document.createElement("a");
      link.href = n.careers_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.className = "small fw-semibold text-decoration-none";
      link.textContent = `Open ${n.company_name} Careers Page`;
      card.appendChild(link);
      notifListEl.appendChild(card);
    });
  }

  function renderWatches(watches, maxWatches) {
    if (countBadgeEl) {
      countBadgeEl.textContent = `${(watches || []).length} / ${maxWatches || 10} watched pages`;
    }
    if (!watchesListEl) {
      return;
    }
    watchesListEl.innerHTML = "";
    if (!Array.isArray(watches) || watches.length === 0) {
      watchesListEl.appendChild(
        createTextEl(
          "p",
          "small text-muted mb-0",
          "You are not watching any company careers pages yet."
        )
      );
      return;
    }

    watches.forEach((w) => {
      const card = createTextEl("div", "border rounded p-3 vstack gap-2", "");
      const header = createTextEl(
        "div",
        "d-flex flex-wrap justify-content-between align-items-start gap-2",
        ""
      );

      const left = createTextEl("div", "", "");
      left.appendChild(createTextEl("strong", "", w.company_name));
      const stateBadge = formatWatchStatusBadge(w.status === "paused" ? "paused" : w.last_check_status);
      left.appendChild(
        createTextEl("span", `badge ms-2 ${stateBadge.cls}`, stateBadge.label)
      );

      const urlRow = createTextEl("div", "small mt-1", "");
      const a = document.createElement("a");
      a.href = w.careers_url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = w.careers_url;
      urlRow.appendChild(a);
      left.appendChild(urlRow);

      if (w.role_keywords) {
        left.appendChild(
          createTextEl("div", "small text-muted", `Filter keywords: ${w.role_keywords}`)
        );
      }
      if (w.last_error) {
        left.appendChild(createTextEl("div", "small text-warning-emphasis", w.last_error));
      }

      const actions = createTextEl("div", "d-flex gap-2", "");
      const pauseBtn = createTextEl(
        "button",
        "btn btn-outline-secondary btn-sm py-0 px-2",
        w.status === "paused" ? "Resume" : "Pause"
      );
      pauseBtn.type = "button";
      pauseBtn.addEventListener("click", async () => {
        const nextStatus = w.status === "paused" ? "active" : "paused";
        const r = await fetch(`/api/careers-watcher/watches/${encodeURIComponent(w.id)}`, {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
            ...(readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {}),
          },
          body: JSON.stringify({ status: nextStatus }),
        });
        const d = await r.json().catch(() => ({}));
        if (r.ok && d.success) {
          renderState(d);
          showAlert("info", `${w.company_name} watch ${nextStatus}.`);
        }
      });

      const delBtn = createTextEl("button", "btn btn-outline-danger btn-sm py-0 px-2", "Delete");
      delBtn.type = "button";
      delBtn.addEventListener("click", async () => {
        const r = await fetch(`/api/careers-watcher/watches/${encodeURIComponent(w.id)}`, {
          method: "DELETE",
          headers: readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {},
        });
        const d = await r.json().catch(() => ({}));
        if (r.ok && d.success) {
          renderState(d);
          showAlert("info", `Deleted watch for ${w.company_name}.`);
        }
      });

      actions.appendChild(pauseBtn);
      actions.appendChild(delBtn);
      header.appendChild(left);
      header.appendChild(actions);
      card.appendChild(header);
      watchesListEl.appendChild(card);
    });
  }

  function renderState(data) {
    renderWatches(data.watches, data.max_watches);
    renderNotifications(data.notifications);
  }

  form.addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const companyName = companyEl ? companyEl.value : "";
    const careersUrl = urlEl ? urlEl.value : "";
    const check = validatePublicWatchUrl(careersUrl);
    if (!check.ok) {
      showAlert("danger", check.error);
      return;
    }

    const r = await fetch("/api/careers-watcher/watches", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {}),
      },
      body: JSON.stringify({
        company_name: companyName,
        careers_url: check.url,
        role_keywords: keywordsEl ? keywordsEl.value : "",
      }),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok || !d.success) {
      showAlert("danger", d.message || "Could not add careers watch.");
      return;
    }
    form.reset();
    renderState(d);
    showAlert("success", "Careers page watch added.");
  });

  if (checkNowBtn) {
    checkNowBtn.addEventListener("click", async () => {
      checkNowBtn.disabled = true;
      try {
        const r = await fetch("/api/careers-watcher/check-now", {
          method: "POST",
          headers: readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {},
        });
        const d = await r.json().catch(() => ({}));
        if (r.ok && d.success) {
          renderState(d);
          const sum = d.summary || {};
          showAlert(
            "info",
            `Checked ${sum.checked_count || 0} active watch(es); created ${sum.notifications_created || 0} notification(s).`
          );
        }
      } finally {
        checkNowBtn.disabled = false;
      }
    });
  }

  if (markReadBtn) {
    markReadBtn.addEventListener("click", async () => {
      const r = await fetch("/api/careers-watcher/notifications/read", {
        method: "POST",
        headers: readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {},
      });
      const d = await r.json().catch(() => ({}));
      if (r.ok && d.success) {
        renderState(d);
      }
    });
  }

  fetch("/api/careers-watcher/watches")
    .then((r) => (r.ok ? r.json() : null))
    .then((d) => {
      if (d && d.success) {
        renderState(d);
      }
    })
    .catch(() => {});
});
