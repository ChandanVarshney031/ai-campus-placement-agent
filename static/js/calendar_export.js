document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("calendarExportForm");
    const drivesContainer = document.getElementById("drivesContainer");
    const addDriveBtn = document.getElementById("btnAddDriveRow");
    const previewBtn = document.getElementById("btnPreviewSchedule");
    const downloadBtn = document.getElementById("btnDownloadIcs");
    const alertBanner = document.getElementById("calendarAlertBanner");
    const previewSection = document.getElementById("schedulePreviewSection");
    const previewTableBody = document.getElementById("schedulePreviewTableBody");
    const previewBadge = document.getElementById("previewCountsBadge");

    let rowCounter = 1;

    function getCsrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute("content") : "";
    }

    function escapeHtml(val) {
        const div = document.createElement("div");
        div.textContent = val == null ? "" : String(val);
        return div.innerHTML;
    }

    function showBanner(type, message) {
        if (!alertBanner) return;
        alertBanner.className = `alert alert-${type}`;
        alertBanner.textContent = message;
    }

    function syncRemoveButtons() {
        const rows = document.querySelectorAll(".drive-entry-row");
        rows.forEach((row) => {
            const btn = row.querySelector(".btn-remove-drive");
            if (btn) btn.disabled = rows.length <= 1;
        });
    }

    function ensureRowIdentity(row, fallbackIdx) {
        if (!row.dataset.driveId) {
            row.dataset.driveId = `drive-row-${fallbackIdx}-${Date.now()}`;
        }
        if (row.dataset.sequence === undefined) {
            row.dataset.sequence = "0";
        }
    }

    if (drivesContainer) {
        Array.from(drivesContainer.querySelectorAll(".drive-entry-row")).forEach((row, idx) => {
            ensureRowIdentity(row, idx);
        });
        drivesContainer.addEventListener("input", (e) => {
            const row = e.target.closest(".drive-entry-row");
            if (!row) return;
            const prevSeq = parseInt(row.dataset.sequence || "0", 10);
            if (row.dataset.exported === "1") {
                row.dataset.sequence = String(prevSeq + 1);
                row.dataset.exported = "0";
            }
        });
    }

    if (addDriveBtn && drivesContainer) {
        addDriveBtn.addEventListener("click", () => {
            const idx = rowCounter++;
            const defaultDate = document.getElementById("driveDate-0")?.value || "";
            const wrapper = document.createElement("div");
            wrapper.className = "row g-2 align-items-end border rounded p-3 drive-entry-row";
            wrapper.dataset.driveId = `drive-row-${idx}-${Date.now()}`;
            wrapper.dataset.sequence = "0";
            wrapper.innerHTML = `
        <div class="col-md-3">
          <label class="form-label small fw-semibold" for="driveCompany-${idx}">Company <span class="text-danger">*</span></label>
          <input type="text" class="form-control form-control-sm drive-company" id="driveCompany-${idx}" placeholder="e.g., Microsoft" required>
        </div>
        <div class="col-md-3">
          <label class="form-label small fw-semibold" for="driveRound-${idx}">Round / Event</label>
          <input type="text" class="form-control form-control-sm drive-round" id="driveRound-${idx}" value="Technical Interview">
        </div>
        <div class="col-md-2">
          <label class="form-label small fw-semibold" for="driveDate-${idx}">Date <span class="text-danger">*</span></label>
          <input type="date" class="form-control form-control-sm drive-date" id="driveDate-${idx}" value="${escapeHtml(defaultDate)}" required>
        </div>
        <div class="col-md-2">
          <label class="form-label small fw-semibold" for="driveTime-${idx}">Start Time</label>
          <input type="time" class="form-control form-control-sm drive-time" id="driveTime-${idx}" value="10:00">
        </div>
        <div class="col-md-2 d-grid">
          <button type="button" class="btn btn-outline-danger btn-sm btn-remove-drive">Remove</button>
        </div>
        <div class="col-md-6">
          <label class="form-label small fw-semibold" for="driveLocation-${idx}">Location / Link</label>
          <input type="text" class="form-control form-control-sm drive-location" id="driveLocation-${idx}" value="Campus Placement Cell / Online">
        </div>
        <div class="col-md-6">
          <label class="form-label small fw-semibold" for="driveNotes-${idx}">Prep Notes</label>
          <input type="text" class="form-control form-control-sm drive-notes" id="driveNotes-${idx}" placeholder="Key focus areas...">
        </div>`;
            drivesContainer.appendChild(wrapper);
            syncRemoveButtons();
        });

        drivesContainer.addEventListener("click", (e) => {
            const remBtn = e.target.closest(".btn-remove-drive");
            if (!remBtn) return;
            const row = remBtn.closest(".drive-entry-row");
            if (row && document.querySelectorAll(".drive-entry-row").length > 1) {
                row.remove();
                syncRemoveButtons();
            }
        });
    }

    function collectPayload() {
        const drives = Array.from(document.querySelectorAll(".drive-entry-row")).map((row, idx) => {
            ensureRowIdentity(row, idx);
            return {
                id: row.dataset.driveId,
                sequence: parseInt(row.dataset.sequence || "0", 10) || 0,
                company: row.querySelector(".drive-company")?.value || "",
                round_name: row.querySelector(".drive-round")?.value || "",
                drive_date: row.querySelector(".drive-date")?.value || "",
                drive_time: row.querySelector(".drive-time")?.value || "09:30",
                location: row.querySelector(".drive-location")?.value || "",
                notes: row.querySelector(".drive-notes")?.value || "",
            };
        });

        const reminder_minutes = Array.from(
            document.querySelectorAll(".reminder-checkbox:checked")
        ).map((cb) => parseInt(cb.value, 10));

        return {
            drives,
            study_start_date: document.getElementById("studyStartDate")?.value || "",
            daily_study_hours: parseFloat(document.getElementById("dailyStudyHours")?.value || "0"),
            study_start_time: document.getElementById("studyStartTime")?.value || "19:00",
            reminder_minutes,
        };
    }

    function formatReminderLabel(mins) {
        if (mins % 1440 === 0) return `${mins / 1440}d before`;
        if (mins % 60 === 0) return `${mins / 60}h before`;
        return `${mins}m before`;
    }

    if (previewBtn) {
        previewBtn.addEventListener("click", async () => {
            const payload = collectPayload();
            const resp = await fetch("/api/calendar/preview", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
                },
                body: JSON.stringify(payload),
            });
            const data = await resp.json();
            if (!resp.ok || !data.success) {
                showBanner("danger", data.message || "Could not generate calendar preview.");
                return;
            }

            if (alertBanner) alertBanner.classList.add("d-none");
            if (previewSection) previewSection.classList.remove("d-none");
            if (previewBadge) {
                previewBadge.textContent = `${data.total_events} Events (${data.drive_events_count} Drives, ${data.study_events_count} Study Blocks)`;
            }

            if (previewTableBody) {
                previewTableBody.innerHTML = (data.events || [])
                    .map((ev) => {
                        const isDrive = ev.category === "COMPANY_DRIVE";
                        const badge = isDrive
                            ? '<span class="badge bg-primary">Drive</span>'
                            : '<span class="badge bg-secondary">Study</span>';
                        const reminders = (ev.reminder_minutes || []).map(formatReminderLabel).join(", ") || "None";
                        return `
              <tr>
                <td>${badge}</td>
                <td class="fw-semibold">${escapeHtml(ev.summary)}</td>
                <td class="small">${escapeHtml(ev.start)}</td>
                <td class="small">${escapeHtml(ev.end)}</td>
                <td class="small text-muted">${escapeHtml(reminders)}</td>
              </tr>`;
                    })
                    .join("");
            }
        });
    }

    if (form) {
        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            const payload = collectPayload();
            downloadBtn.disabled = true;
            const origText = downloadBtn.textContent;
            downloadBtn.textContent = "Building .ics...";

            try {
                const resp = await fetch("/api/calendar/export-ics", {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
                    },
                    body: JSON.stringify(payload),
                });

                if (!resp.ok) {
                    const errData = await resp.json().catch(() => ({}));
                    showBanner("danger", errData.message || "Could not export .ics file.");
                    return;
                }

                const blob = await resp.blob();
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement("a");
                a.href = url;
                a.download = "campus_placement_schedule.ics";
                document.body.appendChild(a);
                a.click();
                a.remove();
                window.URL.revokeObjectURL(url);
                document.querySelectorAll(".drive-entry-row").forEach((row) => {
                    row.dataset.exported = "1";
                });

                showBanner(
                    "success",
                    "Downloaded campus_placement_schedule.ics! Import it directly into Google Calendar, Outlook, or Apple Calendar."
                );
            } catch (err) {
                showBanner("danger", "Network error while generating .ics calendar file.");
            } finally {
                downloadBtn.disabled = false;
                downloadBtn.textContent = origText;
            }
        });
    }
});
