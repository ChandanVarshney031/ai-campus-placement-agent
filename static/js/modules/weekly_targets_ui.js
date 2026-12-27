import { calculateTargetPct } from "./weekly_targets.js";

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
  const targetForm = document.getElementById("weeklyTargetsForm");
  if (!targetForm) {
    return;
  }

  const appTargetInput = document.getElementById("wtAppsTarget");
  const netTargetInput = document.getElementById("wtNetTarget");
  const reminderToggle = document.getElementById("wtMidweekReminder");
  const clearBtn = document.getElementById("btnClearWeeklyTargets");
  const alertEl = document.getElementById("wtAlertBanner");

  const streakValueEl = document.getElementById("wtStreakValue");
  const weekRangeEl = document.getElementById("wtWeekRange");
  const appsCountLabelEl = document.getElementById("wtAppsCountLabel");
  const netCountLabelEl = document.getElementById("wtNetCountLabel");
  const appsBarEl = document.getElementById("wtAppsBar");
  const netBarEl = document.getElementById("wtNetBar");
  const statusBadgeEl = document.getElementById("wtCurrentWeekBadge");

  const netLogForm = document.getElementById("wtNetworkingLogForm");
  const recipientEl = document.getElementById("wtNetRecipient");
  const companyEl = document.getElementById("wtNetCompany");
  const channelEl = document.getElementById("wtNetChannel");
  const notesEl = document.getElementById("wtNetNotes");
  const logsContainer = document.getElementById("wtRecentLogs");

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

  function renderLogs(logs) {
    if (!logsContainer) {
      return;
    }
    logsContainer.innerHTML = "";
    if (!Array.isArray(logs) || logs.length === 0) {
      logsContainer.appendChild(
        createTextEl(
          "p",
          "small text-muted mb-0",
          "No networking messages logged yet this week."
        )
      );
      return;
    }

    logs.forEach((item) => {
      const row = createTextEl(
        "div",
        "border rounded p-2 d-flex justify-content-between align-items-center gap-2 small",
        ""
      );
      const who = [item.recipient_name || "Contact", item.company ? `@ ${item.company}` : ""]
        .filter(Boolean)
        .join(" ");
      const left = createTextEl("div", "", "");
      left.appendChild(createTextEl("strong", "", who));
      if (item.notes) {
        left.appendChild(createTextEl("div", "text-muted", item.notes));
      }
      const right = createTextEl(
        "span",
        "badge bg-light text-secondary border",
        `${item.channel || "LinkedIn"} · ${item.sent_date || ""}`
      );
      row.appendChild(left);
      row.appendChild(right);
      logsContainer.appendChild(row);
    });
  }

  function renderState(state) {
    if (!state) {
      return;
    }
    if (appTargetInput) {
      appTargetInput.value = state.applications_target || "";
    }
    if (netTargetInput) {
      netTargetInput.value = state.networking_target || "";
    }
    if (reminderToggle) {
      reminderToggle.checked = Boolean(state.midweek_reminder_enabled);
    }
    if (streakValueEl) {
      streakValueEl.textContent = `${state.streak_weeks || 0} week(s)`;
    }
    if (weekRangeEl && state.week_start && state.week_end) {
      weekRangeEl.textContent = `${state.week_start} to ${state.week_end} (${state.week_key})`;
    }

    const appTarget = state.applications_target;
    const netTarget = state.networking_target;
    const appPct = calculateTargetPct(state.applications_this_week, appTarget);
    const netPct = calculateTargetPct(state.networking_this_week, netTarget);

    if (appsCountLabelEl) {
      appsCountLabelEl.textContent = appTarget
        ? `${state.applications_this_week} / ${appTarget} logged`
        : `${state.applications_this_week} logged (no target set)`;
    }
    if (netCountLabelEl) {
      netCountLabelEl.textContent = netTarget
        ? `${state.networking_this_week} / ${netTarget} sent`
        : `${state.networking_this_week} sent (no target set)`;
    }
    if (appsBarEl) {
      appsBarEl.style.width = `${appPct}%`;
      appsBarEl.setAttribute("aria-valuenow", String(appPct));
    }
    if (netBarEl) {
      netBarEl.style.width = `${netPct}%`;
      netBarEl.setAttribute("aria-valuenow", String(netPct));
    }
    if (statusBadgeEl) {
      if (!state.targets_configured) {
        statusBadgeEl.className = "badge bg-secondary";
        statusBadgeEl.textContent = "No targets active";
      } else if (state.current_week_met) {
        statusBadgeEl.className = "badge bg-success";
        statusBadgeEl.textContent = "Weekly targets met";
      } else {
        statusBadgeEl.className = "badge bg-warning text-dark";
        statusBadgeEl.textContent = "In progress this week";
      }
    }

    renderLogs(state.recent_networking_logs);
  }

  targetForm.addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const resp = await fetch("/api/weekly-targets/targets", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {}),
      },
      body: JSON.stringify({
        applications_target: appTargetInput ? appTargetInput.value : "",
        networking_target: netTargetInput ? netTargetInput.value : "",
        midweek_reminder_enabled: reminderToggle ? reminderToggle.checked : false,
      }),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || !data.success) {
      showAlert("danger", data.message || "Could not update weekly targets.");
      return;
    }
    renderState(data.state);
    showAlert("success", "Weekly targets saved.");
  });

  if (clearBtn) {
    clearBtn.addEventListener("click", async () => {
      const resp = await fetch("/api/weekly-targets/clear", {
        method: "POST",
        headers: readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {},
      });
      const data = await resp.json().catch(() => ({}));
      if (resp.ok && data.success) {
        renderState(data.state);
        showAlert("info", "Weekly targets cleared. Logged activity history is unchanged.");
      }
    });
  }

  if (netLogForm) {
    netLogForm.addEventListener("submit", async (evt) => {
      evt.preventDefault();
      const resp = await fetch("/api/weekly-targets/networking", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {}),
        },
        body: JSON.stringify({
          recipient_name: recipientEl ? recipientEl.value : "",
          company: companyEl ? companyEl.value : "",
          channel: channelEl ? channelEl.value : "LinkedIn",
          notes: notesEl ? notesEl.value : "",
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (resp.ok && data.success) {
        renderState(data.state);
        netLogForm.reset();
        showAlert("success", "Networking message logged for this week.");
      }
    });
  }
});
