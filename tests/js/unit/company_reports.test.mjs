import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  openCompanyReportModal,
  COMPANY_REPORT_CATEGORIES,
} from "../../../static/js/modules/company_reports.js";
import {
  renderReportsTable,
  updateStatsCards,
} from "../../../static/js/modules/admin_company_reports.js";

describe("company_reports student modal", () => {
  beforeEach(() => {
    document.body.innerHTML = '<meta name="csrf-token" content="csrf-abc">';
    delete window.bootstrap;
  });

  it("opens pre-filled with company context and all 10 categories", () => {
    const controller = openCompanyReportModal({
      companyId: "comp-google",
      companyName: "Google",
    });

    const modal = document.getElementById("companyInfoReportModal");
    expect(modal).not.toBeNull();
    expect(modal.classList.contains("show")).toBe(true);
    expect(document.getElementById("companyInfoReportModalCompanyName").textContent).toBe("Google");

    const options = Array.from(document.getElementById("companyInfoReportModalCategory").options);
    expect(options.length).toBe(COMPANY_REPORT_CATEGORIES.length + 1);
    expect(COMPANY_REPORT_CATEGORIES.length).toBe(10);
    controller.close();
  });

  it("enforces required explanation for 'other' and validates reference URL client-side", async () => {
    const fetchImpl = vi.fn();
    openCompanyReportModal({ companyId: "comp-google", companyName: "Google" }, { fetchImpl });

    const cat = document.getElementById("companyInfoReportModalCategory");
    const exp = document.getElementById("companyInfoReportModalExplanation");
    const url = document.getElementById("companyInfoReportModalReferenceUrl");
    const form = document.getElementById("companyInfoReportModalForm");

    cat.value = "other";
    cat.dispatchEvent(new Event("change"));
    form.dispatchEvent(new Event("submit", { cancelable: true }));
    expect(document.getElementById("companyInfoReportModalError").textContent).toContain("Other");
    expect(fetchImpl).not.toHaveBeenCalled();

    exp.value = "Valid detailed explanation of the issue.";
    url.value = "javascript:alert(1)";
    form.dispatchEvent(new Event("submit", { cancelable: true }));
    expect(document.getElementById("companyInfoReportModalError").textContent).toContain("http://");
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it("handles recent-duplicate 409 warning and allows Submit Anyway", async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce({
        status: 409,
        ok: false,
        json: async () => ({
          success: false,
          possible_duplicate: true,
          message: "You have recently submitted a similar report.",
          recent_report: {
            issue_category_label: "Eligibility Criteria",
            status_label: "Pending",
            created_at: "2026-12-30T10:00:00+00:00",
          },
        }),
      })
      .mockResolvedValueOnce({
        status: 201,
        ok: true,
        json: async () => ({
          success: true,
          report: { id: "cir-2", status: "pending" },
        }),
      });

    const onSubmitted = vi.fn();
    openCompanyReportModal(
      { companyId: "comp-google", companyName: "Google" },
      { fetchImpl, onSubmitted },
    );

    document.getElementById("companyInfoReportModalCategory").value = "eligibility_criteria";
    document.getElementById("companyInfoReportModalExplanation").value =
      "Updated eligibility requirement for 2026 batch.";
    document
      .getElementById("companyInfoReportModalForm")
      .dispatchEvent(new Event("submit", { cancelable: true }));
    await new Promise((r) => setTimeout(r, 0));

    const dupBox = document.getElementById("companyInfoReportModalDuplicateBox");
    expect(dupBox.classList.contains("d-none")).toBe(false);
    expect(document.getElementById("companyInfoReportModalSuccess").classList.contains("d-none")).toBe(true);

    document.getElementById("companyInfoReportModalDupConfirmBtn").click();
    await new Promise((r) => setTimeout(r, 0));

    expect(fetchImpl).toHaveBeenCalledTimes(2);
    const secondBody = JSON.parse(fetchImpl.mock.calls[1][1].body);
    expect(secondBody.confirm_duplicate).toBe(true);
    expect(fetchImpl.mock.calls[1][1].headers["X-CSRFToken"]).toBe("csrf-abc");
    expect(document.getElementById("companyInfoReportModalSuccess").classList.contains("d-none")).toBe(false);
    expect(onSubmitted).toHaveBeenCalledTimes(1);
  });

  it("never shows success confirmation when backend returns an error", async () => {
    const fetchImpl = vi.fn().mockResolvedValueOnce({
      status: 500,
      ok: false,
      json: async () => ({ success: false, error: "Could not save your report." }),
    });

    openCompanyReportModal({ companyId: "comp-google", companyName: "Google" }, { fetchImpl });
    document.getElementById("companyInfoReportModalCategory").value = "application_link";
    document
      .getElementById("companyInfoReportModalForm")
      .dispatchEvent(new Event("submit", { cancelable: true }));
    await new Promise((r) => setTimeout(r, 0));

    expect(document.getElementById("companyInfoReportModalSuccess").classList.contains("d-none")).toBe(true);
    expect(document.getElementById("companyInfoReportModalError").textContent).toContain("Could not save");
  });
});

describe("admin_company_reports rendering", () => {
  beforeEach(() => {
    document.body.innerHTML = `
      <span id="stat-total">0</span>
      <span id="stat-pending">0</span>
      <span id="stat-under-review">0</span>
      <span id="stat-resolved">0</span>
      <span id="stat-dismissed">0</span>
      <table><tbody id="tbody"></tbody></table>
    `;
  });

  it("updates summary cards and escapes untrusted explanation text safely", () => {
    updateStatsCards({ total: 4, pending: 2, under_review: 1, resolved: 1, dismissed: 0 });
    expect(document.getElementById("stat-total").textContent).toBe("4");
    expect(document.getElementById("stat-pending").textContent).toBe("2");

    const xss = '<img src=x onerror="window.__adminXss=1">';
    const onOpen = vi.fn();
    const tbody = document.getElementById("tbody");
    renderReportsTable(
      tbody,
      [
        {
          id: "cir-1",
          company_name: "Google",
          issue_category_label: "Company Description",
          explanation: xss,
          created_at: "2026-12-30T09:00:00+00:00",
          status: "pending",
          status_label: "Pending",
        },
      ],
      onOpen,
    );

    expect(tbody.querySelector("img")).toBeNull();
    expect(tbody.textContent).toContain(xss);
    expect(window.__adminXss).toBeUndefined();

    tbody.querySelector("button").click();
    expect(onOpen).toHaveBeenCalledWith("cir-1");
  });
});
