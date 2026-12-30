import {
    STATUS_OPTIONS,
    buildFilterSummaryState,
    computeUrgentCount,
    escapeHtmlText as escapeHtml,
} from "./modules/application_filters.js";
import { submitApplicationWithDuplicateGuard } from "./modules/application_duplicate_guard.js";

function initApplicationsTracker() {
    const form = document.getElementById("applicationTrackerForm");
    const tableBody = document.getElementById("applicationsTableBody");
    const filterSelect = document.getElementById("filterApplicationStatus");
    const importInput = document.getElementById("inputImportApplicationsJson");
    const alertBanner = document.getElementById("trackerAlertBanner");
    const urgentCounter = document.getElementById("urgentDeadlineCounter");

    let currentSortBy = "deadline";
    let currentSortDir = "asc";
    let currentStatusFilter = "all";
    let currentSearchQuery = "";
    let searchDebounceTimer = null;
    let unfilteredTotalCount = tableBody
        ? tableBody.querySelectorAll("tr[data-id]").length
        : 0;

    const searchInput = document.getElementById("searchApplicationsInput");
    const btnClearSearch = document.getElementById("btnClearSearch");
    const resultsCountSummary = document.getElementById("resultsCountSummary");
    const activeFilterChips = document.getElementById("activeFilterChips");
    const btnResetAllFilters = document.getElementById("btnResetAllFilters");

    function updateFilterSummary(filteredCount) {
        const state = buildFilterSummaryState(
            filteredCount,
            unfilteredTotalCount,
            currentStatusFilter,
            currentSearchQuery
        );
        if (!state.hasStatusFilter) {
            unfilteredTotalCount = filteredCount;
        }
        const total = state.totalCount;
        const isFiltered = state.hasStatusFilter;

        if (resultsCountSummary) {
            if (isFiltered) {
                resultsCountSummary.innerHTML = `Showing <strong>${state.filteredCount}</strong> of <strong>${total}</strong> applications <span class="badge bg-info-subtle text-info-emphasis ms-1">Filtered</span>`;
            } else {
                resultsCountSummary.innerHTML = `Showing <strong>${total}</strong> applications (unfiltered)`;
            }
        }

        if (activeFilterChips) {
            activeFilterChips.innerHTML = "";
            if (isFiltered) {
                const selectedOption = filterSelect
                    ? filterSelect.options[filterSelect.selectedIndex]
                    : null;
                const label = selectedOption ? selectedOption.textContent : currentStatusFilter;
                const chip = document.createElement("span");
                chip.className = "badge rounded-pill text-bg-primary d-inline-flex align-items-center gap-1 px-2 py-1";
                chip.innerHTML = `Status: ${escapeHtml(label)} <button type="button" class="btn-close btn-close-white ms-1" style="font-size: 0.6rem;" aria-label="Remove status filter"></button>`;
                const removeBtn = chip.querySelector("button");
                if (removeBtn) {
                    removeBtn.addEventListener("click", async () => {
                        currentStatusFilter = "all";
                        if (filterSelect) filterSelect.value = "all";
                        await refreshApplications();
                    });
                }
                activeFilterChips.appendChild(chip);
            }
        }

        if (btnResetAllFilters) {
            btnResetAllFilters.classList.toggle("d-none", !isFiltered);
        }
    }

    if (btnResetAllFilters) {
        btnResetAllFilters.addEventListener("click", async () => {
            currentStatusFilter = "all";
            if (filterSelect) filterSelect.value = "all";
            await refreshApplications();
        });
    }

    function getCsrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute("content") : "";
    }

    function formatUnambiguousDate(dateStr) {
        if (!dateStr) return "";
        const match = String(dateStr).trim().match(/^(\d{4})-(\d{2})-(\d{2})/);
        if (!match) return String(dateStr);
        const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
        const year = match[1];
        const monthIdx = parseInt(match[2], 10) - 1;
        const day = parseInt(match[3], 10);
        if (monthIdx < 0 || monthIdx > 11 || isNaN(day)) return String(dateStr);
        return `${String(day).padStart(2, "0")} ${months[monthIdx]} ${year}`;
    }

    function showAlert(type, message) {
        if (!alertBanner) return;
        alertBanner.className = `alert alert-${type}`;
        alertBanner.textContent = message;
    }

    function renderRows(applications) {
        if (!tableBody) return;

        updateFilterSummary(applications.length);

        const urgentTotal = computeUrgentCount(applications);
        if (urgentCounter) {
            urgentCounter.textContent = `${urgentTotal} Due Within 3 Days`;
        }

        if (!applications.length) {
            const emptyMsg = currentSearchQuery
                ? `No applications matched "<strong>${escapeHtml(currentSearchQuery)}</strong>". Try a different keyword or clear the search.`
                : "No matching applications found.";
            const clearBtnHtml = currentSearchQuery
                ? `<div class="mt-2"><button type="button" class="btn btn-sm btn-outline-secondary rounded-pill" id="btnEmptyClearSearch">Clear Search</button></div>`
                : "";
            tableBody.innerHTML = `
        <tr id="emptyApplicationsRow">
          <td colspan="7" class="text-center text-muted py-4">
            <div>${emptyMsg}</div>
            ${clearBtnHtml}
          </td>
        </tr>`;
            const emptyClearBtn = document.getElementById("btnEmptyClearSearch");
            if (emptyClearBtn) {
                emptyClearBtn.addEventListener("click", async () => {
                    currentSearchQuery = "";
                    if (searchInput) searchInput.value = "";
                    if (btnClearSearch) btnClearSearch.classList.add("d-none");
                    await refreshApplications();
                });
            }
            return;
        }

        tableBody.innerHTML = applications
            .map((item) => {
                const rowClass = item.is_due_within_3_days
                    ? "table-warning"
                    : item.is_overdue
                        ? "table-danger"
                        : "";

                const statusOptionsHtml = STATUS_OPTIONS.map(
                    ([key, label]) =>
                        `<option value="${key}" ${item.status === key ? "selected" : ""}>${label}</option>`
                ).join("");

                let deadlineHtml = `<span class="text-muted">—</span>`;
                if (item.deadline) {
                    let badge = "";
                    if (item.is_due_within_3_days) {
                        badge = `<span class="badge bg-warning text-dark ms-1">${escapeHtml(item.urgency_label)}</span>`;
                    } else if (item.is_overdue) {
                        badge = `<span class="badge bg-danger ms-1">${escapeHtml(item.urgency_label)}</span>`;
                    }
                    deadlineHtml = `<span title="${escapeHtml(item.deadline)}">${escapeHtml(formatUnambiguousDate(item.deadline))}</span>${badge}`;
                }

                const linkHtml = item.link
                    ? `<a href="${escapeHtml(item.link)}" target="_blank" rel="noopener noreferrer" class="btn btn-outline-secondary btn-sm">Open</a>`
                    : `<span class="text-muted">—</span>`;

                return `
          <tr data-id="${escapeHtml(item.id)}" data-status="${escapeHtml(item.status)}" class="${rowClass}">
            <td class="fw-semibold">${escapeHtml(item.company)}</td>
            <td>${escapeHtml(item.role)}</td>
            <td>
              <select
                class="form-select form-select-sm inline-status-select"
                aria-label="Update status for ${escapeHtml(item.company)} ${escapeHtml(item.role)}"
                data-id="${escapeHtml(item.id)}">
                ${statusOptionsHtml}
              </select>
            </td>
            <td>${deadlineHtml}</td>
            <td>${linkHtml}</td>
            <td class="small text-muted" style="max-width: 240px;">${escapeHtml(item.notes || "—")}</td>
            <td class="text-end">
              <button
                type="button"
                class="btn btn-outline-danger btn-sm btn-delete-app"
                data-id="${escapeHtml(item.id)}"
                aria-label="Delete ${escapeHtml(item.company)} ${escapeHtml(item.role)}">
                Delete
              </button>
            </td>
          </tr>`;
            })
            .join("");
    }

    const filterStartDate = document.getElementById("filterStartDate");
    const filterEndDate = document.getElementById("filterEndDate");
    const btnResetDateRange = document.getElementById("btnResetDateRange");

    const appsRequestGuard =
        typeof window !== "undefined" &&
        window.SkeletonLoader &&
        typeof window.SkeletonLoader.createRequestGuard === "function"
            ? window.SkeletonLoader.createRequestGuard()
            : null;

    async function refreshApplications() {
        const startVal = filterStartDate ? filterStartDate.value.trim() : "";
        const endVal = filterEndDate ? filterEndDate.value.trim() : "";
        if (btnResetDateRange) {
            btnResetDateRange.classList.toggle("d-none", !startVal && !endVal);
        }
        if (startVal && endVal && startVal > endVal) {
            showAlert("danger", "Filter error: Start date must be on or before end date.");
            return;
        }
        const params = new URLSearchParams({
            status: currentStatusFilter,
            sort_by: currentSortBy,
            sort_dir: currentSortDir,
        });
        if (startVal) params.set("start_date", startVal);
        if (endVal) params.set("end_date", endVal);
        if (currentSearchQuery) {
            params.set("search", currentSearchQuery);
        }
        if (btnClearSearch) {
            btnClearSearch.classList.toggle("d-none", !currentSearchQuery);
        }

        const req = appsRequestGuard ? appsRequestGuard.next() : null;
        if (tableBody && typeof window !== "undefined" && window.SkeletonLoader) {
            window.SkeletonLoader.show(tableBody, "table", {
                rows: 5,
                cols: 7,
                tableBodyMode: true,
                label: "Loading applications...",
            });
        }

        try {
            const resp = await fetch(`/api/applications?${params.toString()}`, {
                signal: req ? req.signal : undefined,
            });
            const data = await resp.json();
            if (req && !req.isCurrent()) return;
            if (!resp.ok || !data.success) {
                if (tableBody && typeof window !== "undefined" && window.SkeletonLoader) {
                    window.SkeletonLoader.showError(
                        tableBody,
                        data.error || "Unable to load applications. Please try again.",
                        refreshApplications,
                        { cols: 7, tableBodyMode: true }
                    );
                } else {
                    showAlert("danger", data.error || "Invalid filter parameters.");
                }
                return;
            }
            if (tableBody && typeof window !== "undefined" && window.SkeletonLoader) {
                window.SkeletonLoader.hide(tableBody);
            }
            renderRows(data.applications);
            const counts = data.stage_counts || {};
            const setStat = (id, val) => {
                const el = document.getElementById(id);
                if (el && val !== undefined && val !== null) el.textContent = String(val);
            };
            setStat("stat-total", data.total ?? counts.Total ?? data.applications.length);
            setStat("stat-applied", counts.Applied ?? 0);
            setStat("stat-assessment", counts.Assessment ?? 0);
            setStat("stat-interview", counts.Interview ?? 0);
            setStat("stat-selected", counts.Selected ?? 0);
            setStat("stat-rejected", counts.Rejected ?? 0);
        } catch (err) {
            if ((req && !req.isCurrent()) || (err && err.name === "AbortError")) return;
            if (tableBody && typeof window !== "undefined" && window.SkeletonLoader) {
                window.SkeletonLoader.showError(
                    tableBody,
                    "Unable to load applications. Please try again.",
                    refreshApplications,
                    { cols: 7, tableBodyMode: true }
                );
            } else {
                showAlert("danger", "Unable to load applications. Please try again.");
            }
        }
    }

    let isFormDirty = false;

    if (form) {
        const markDirty = () => {
            isFormDirty = true;
        };
        form.addEventListener("input", markDirty);
        form.addEventListener("change", markDirty);
        form.addEventListener("reset", () => {
            isFormDirty = false;
        });

        window.addEventListener("beforeunload", (e) => {
            if (isFormDirty) {
                e.preventDefault();
                e.returnValue = "";
            }
        });

        document.addEventListener("click", (e) => {
            if (!isFormDirty) return;
            const link = e.target.closest("a[href]");
            if (!link) return;
            const href = link.getAttribute("href") || "";
            if (!href || href.startsWith("#") || link.target === "_blank") return;
            if (!window.confirm("You have unsaved edits in your application form. Stay on this page or discard changes?")) {
                e.preventDefault();
            } else {
                isFormDirty = false;
            }
        });

        let isSubmittingApplication = false;
        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            if (isSubmittingApplication) return;
            const formData = new FormData(form);
            const payload = Object.fromEntries(formData.entries());
            const submitBtn = form.querySelector('button[type="submit"]');
            const originalText = submitBtn ? submitBtn.textContent : "";

            isSubmittingApplication = true;
            if (submitBtn) {
                submitBtn.disabled = true;
                submitBtn.textContent = "Saving...";
            }

            try {
                await submitApplicationWithDuplicateGuard({
                    url: "/api/applications",
                    payload,
                    csrfToken: getCsrfToken(),
                    onCancel: () => {
                        // Preserve dirty state and entered form values when cancelled.
                        showAlert("info", "Duplicate warning dismissed. Your form entries were kept.");
                    },
                    onSuccess: async (data) => {
                        // Clear dirty state only after confirmed successful save.
                        isFormDirty = false;
                        form.reset();
                        const app = data.application || {};
                        const company = app.company || app.company_name || payload.company || payload.company_name || "";
                        const role = app.role || app.role_title || payload.role || payload.role_title || "";
                        showAlert("success", `Recorded application for ${company} (${role}).`);
                        await refreshApplications();
                    },
                    onError: (message) => {
                        // Preserve dirty state and form edits on failed save.
                        showAlert("danger", message);
                    },
                });
            } finally {
                isSubmittingApplication = false;
                if (submitBtn) {
                    submitBtn.disabled = false;
                    submitBtn.textContent = originalText || "Add Application";
                }
            }
        });
    }

    if (filterSelect) {
        filterSelect.addEventListener("change", async () => {
            currentStatusFilter = filterSelect.value;
            await refreshApplications();
        });
    }

    if (filterStartDate) {
        filterStartDate.addEventListener("change", refreshApplications);
    }
    if (filterEndDate) {
        filterEndDate.addEventListener("change", refreshApplications);
    }
    if (btnResetDateRange) {
        btnResetDateRange.addEventListener("click", async () => {
            if (filterStartDate) filterStartDate.value = "";
            if (filterEndDate) filterEndDate.value = "";
            btnResetDateRange.classList.add("d-none");
            await refreshApplications();
        });
    }

    if (searchInput) {
        searchInput.addEventListener("input", () => {
            currentSearchQuery = searchInput.value.trim();
            if (btnClearSearch) {
                btnClearSearch.classList.toggle("d-none", !currentSearchQuery);
            }
            clearTimeout(searchDebounceTimer);
            searchDebounceTimer = setTimeout(() => {
                refreshApplications();
            }, 250);
        });
    }

    if (btnClearSearch) {
        btnClearSearch.addEventListener("click", async () => {
            currentSearchQuery = "";
            if (searchInput) {
                searchInput.value = "";
                searchInput.focus();
            }
            btnClearSearch.classList.add("d-none");
            await refreshApplications();
        });
    }

    document.querySelectorAll(".sort-header").forEach((btn) => {
        btn.addEventListener("click", async () => {
            const targetSort = btn.dataset.sort;
            if (currentSortBy === targetSort) {
                currentSortDir = currentSortDir === "asc" ? "desc" : "asc";
            } else {
                currentSortBy = targetSort;
                currentSortDir = "asc";
            }

            document.querySelectorAll(".sort-header .sort-indicator").forEach((el) => {
                el.textContent = "↕";
            });
            const indicator = btn.querySelector(".sort-indicator");
            if (indicator) {
                indicator.textContent = currentSortDir === "asc" ? "↑" : "↓";
            }

            await refreshApplications();
        });
    });

    if (tableBody) {
        tableBody.addEventListener("change", async (e) => {
            const select = e.target.closest(".inline-status-select");
            if (!select) return;

            const appId = select.dataset.id;
            const resp = await fetch(`/api/applications/${encodeURIComponent(appId)}`, {
                method: "PATCH",
                headers: {
                    "Content-Type": "application/json",
                    ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
                },
                body: JSON.stringify({ status: select.value }),
            });
            const data = await resp.json();
            if (!resp.ok || !data.success) {
                showAlert("danger", data.message || "Failed to update status.");
                return;
            }
            await refreshApplications();
        });

        tableBody.addEventListener("click", async (e) => {
            const delBtn = e.target.closest(".btn-delete-app");
            if (!delBtn) return;

            const appId = delBtn.dataset.id;
            const resp = await fetch(`/api/applications/${encodeURIComponent(appId)}`, {
                method: "DELETE",
                headers: {
                    ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
                },
            });
            if (resp.ok) {
                showAlert("info", "Application removed.");
                await refreshApplications();
            }
        });
    }

    if (importInput) {
        importInput.addEventListener("change", async () => {
            const file = importInput.files && importInput.files[0];
            if (!file) return;

            const formData = new FormData();
            formData.append("file", file);

            const resp = await fetch("/api/applications/import", {
                method: "POST",
                headers: {
                    ...(getCsrfToken() ? { "X-CSRFToken": getCsrfToken() } : {}),
                },
                body: formData,
            });
            const data = await resp.json();
            importInput.value = "";

            if (!resp.ok || !data.success) {
                showAlert("danger", data.message || "JSON import failed.");
                return;
            }

            showAlert("success", `Successfully imported ${data.imported_count} application(s).`);
            await refreshApplications();
        });
    }
}

if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initApplicationsTracker);
    } else {
        initApplicationsTracker();
    }
}
