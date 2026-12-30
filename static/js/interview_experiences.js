document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("logInterviewExpForm");
    const listContainer = document.getElementById("interviewExperiencesList");
    const alertBanner = document.getElementById("expAlertBanner");
    const matchedBadge = document.getElementById("expMatchedCountBadge");

    const filterCompany = document.getElementById("filterExpCompany");
    const filterRole = document.getElementById("filterExpRole");
    const filterDiff = document.getElementById("filterExpDifficulty");
    const filterVerdict = document.getElementById("filterExpVerdict");

    const exportMdLink = document.getElementById("btnExportExpMarkdown");
    const exportJsonLink = document.getElementById("btnExportExpJson");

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

    function buildFilterParams() {
        return new URLSearchParams({
            company: filterCompany ? filterCompany.value.trim() : "",
            role: filterRole ? filterRole.value.trim() : "",
            difficulty: filterDiff ? filterDiff.value : "all",
            verdict: filterVerdict ? filterVerdict.value : "all",
        });
    }

    function renderExperiences(archive) {
        if (!listContainer || !archive) return;

        document.getElementById("statExpTotal").textContent = String(archive.total_archive_count ?? 0);
        document.getElementById("statExpSelected").textContent = String(archive.summary?.selected ?? 0);
        document.getElementById("statExpWaitlisted").textContent = String(archive.summary?.waitlisted ?? 0);
        document.getElementById("statExpNotSelected").textContent = String(archive.summary?.not_selected ?? 0);

        if (matchedBadge) {
            matchedBadge.textContent = `${archive.matched_count} Logs`;
        }

        const items = archive.experiences || [];
        if (!items.length) {
            listContainer.innerHTML =
                '<p class="text-center text-muted py-4 mb-0">No interview experiences match the selected filters.</p>';
            return;
        }

        listContainer.innerHTML = items
            .map((exp) => {
                const verdictBadge =
                    exp.verdict === "Selected"
                        ? "bg-success"
                        : exp.verdict === "Waitlisted"
                            ? "bg-warning text-dark"
                            : "bg-danger";
                const qsHtml = (exp.questions_asked || [])
                    .map((q) => `<li>${escapeHtml(q)}</li>`)
                    .join("");

                return `
          <article class="border rounded p-3" data-exp-id="${escapeHtml(exp.id)}">
            <div class="d-flex flex-wrap justify-content-between align-items-start gap-2 mb-2 pb-2 border-bottom">
              <div>
                <h3 class="h6 fw-bold mb-0">${escapeHtml(exp.company_name)} — ${escapeHtml(
                    exp.role_title
                )} (${exp.drive_year})</h3>
                <small class="text-muted">Logged by ${escapeHtml(exp.contributor_alias)}${exp.ctc_lpa ? ` • CTC: ₹${exp.ctc_lpa} LPA` : ""
                    }</small>
              </div>
              <div class="d-flex align-items-center gap-2">
                <span class="badge bg-light text-dark border">${escapeHtml(exp.difficulty)}</span>
                <span class="badge ${verdictBadge}">${escapeHtml(exp.verdict)}</span>
                <button type="button" class="btn btn-outline-danger btn-sm py-0 px-2 btn-delete-exp" data-id="${escapeHtml(
                        exp.id
                    )}">Delete</button>
              </div>
            </div>
            <p class="small mb-2"><strong>Round Structure:</strong> ${escapeHtml(exp.rounds_summary)}</p>
            <div class="small mb-2">
              <strong>Questions Asked:</strong>
              <ul class="mb-0 ps-3">${qsHtml}</ul>
            </div>
            ${exp.prep_tips
                        ? `<div class="p-2 rounded bg-body-tertiary border small text-muted">
                     <strong>Prep Tip:</strong> ${escapeHtml(exp.prep_tips)}
                   </div>`
                        : ""
                    }
          </article>`;
            })
            .join("");
    }

    const archiveRequestGuard =
        window.SkeletonLoader && typeof window.SkeletonLoader.createRequestGuard === "function"
            ? window.SkeletonLoader.createRequestGuard()
            : null;

    async function refreshArchive() {
        const params = buildFilterParams();
        if (exportMdLink) {
            exportMdLink.href = `/api/interview-experiences/export?format=markdown&${params.toString()}`;
        }
        if (exportJsonLink) {
            exportJsonLink.href = `/api/interview-experiences/export?format=json&${params.toString()}`;
        }

        const req = archiveRequestGuard ? archiveRequestGuard.next() : null;
        if (listContainer && window.SkeletonLoader) {
            window.SkeletonLoader.show(listContainer, "list", {
                rows: 3,
                label: "Loading interview experiences...",
            });
        }

        try {
            const resp = await fetch(`/api/interview-experiences?${params.toString()}`, {
                signal: req ? req.signal : undefined,
            });
            const data = await resp.json();
            if (req && !req.isCurrent()) return;
            if (resp.ok && data.success) {
                if (listContainer && window.SkeletonLoader) {
                    window.SkeletonLoader.hide(listContainer);
                }
                renderExperiences(data);
            } else {
                throw new Error((data && data.message) || "Unable to load interview experiences.");
            }
        } catch (err) {
            if ((req && !req.isCurrent()) || (err && err.name === "AbortError")) return;
            if (listContainer && window.SkeletonLoader) {
                window.SkeletonLoader.showError(
                    listContainer,
                    "Unable to load interview experiences. Please try again.",
                    refreshArchive
                );
            } else {
                showBanner("danger", "Unable to load interview experiences. Please try again.");
            }
        }
    }

    [filterCompany, filterRole].forEach((el) => {
        if (el) el.addEventListener("input", refreshArchive);
    });
    [filterDiff, filterVerdict].forEach((el) => {
        if (el) el.addEventListener("change", refreshArchive);
    });

    if (form) {
        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            const formData = new FormData(form);
            const payload = Object.fromEntries(formData.entries());

            const resp = await fetch("/api/interview-experiences", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
                },
                body: JSON.stringify(payload),
            });
            const data = await resp.json();
            if (!resp.ok || !data.success) {
                showBanner("danger", data.message || "Could not save interview experience.");
                return;
            }

            form.reset();
            showBanner("success", `Logged interview experience for ${data.experience.company_name}.`);
            await refreshArchive();
        });
    }

    if (listContainer) {
        listContainer.addEventListener("click", async (e) => {
            const delBtn = e.target.closest(".btn-delete-exp");
            if (!delBtn) return;
            const eid = delBtn.dataset.id;

            const resp = await fetch(`/api/interview-experiences/${encodeURIComponent(eid)}`, {
                method: "DELETE",
                headers: {
                    ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
                },
            });
            if (resp.ok) {
                showBanner("info", "Interview experience deleted.");
                await refreshArchive();
            }
        });
    }
});
