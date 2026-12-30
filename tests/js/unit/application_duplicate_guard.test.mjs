import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  showDuplicateWarningModal,
  submitApplicationWithDuplicateGuard,
} from "../../../static/js/modules/application_duplicate_guard.js";

function sampleWarning(overrides = {}) {
  return {
    success: false,
    possible_duplicate: true,
    duplicate: true,
    requires_confirmation: true,
    match_level: "high",
    matched_fields: ["company", "role", "application_date"],
    existing_application: {
      id: "app-1",
      company: "Google",
      role: "Software Engineer Intern",
      application_date: "2026-12-28",
      status: "Applied",
    },
    new_application: {
      company: "Google",
      role: "Software Engineer Intern",
      application_date: "2026-12-28",
    },
    confirmation_token: "tok-abc-123",
    message: "A very similar application already exists with the same company, role, and application date.",
    ...overrides,
  };
}

describe("application_duplicate_guard", () => {
  beforeEach(() => {
    document.body.innerHTML = "";
    delete window.bootstrap;
  });

  it("renders high-confidence comparison modal and highlights matched fields", () => {
    const controller = showDuplicateWarningModal(sampleWarning());

    const modal = document.getElementById("duplicateApplicationWarningModal");
    expect(modal).not.toBeNull();
    expect(modal.classList.contains("show")).toBe(true);
    expect(modal.getAttribute("aria-hidden")).toBe("false");

    const badge = document.getElementById("duplicateApplicationWarningModalBadge");
    expect(badge.textContent).toBe("High Confidence");

    const matchedRows = modal.querySelectorAll('[data-matched="true"]');
    // company, role, application_date in BOTH existing and new cards = 6
    expect(matchedRows.length).toBe(6);

    const text = modal.textContent;
    expect(text).toContain("Existing Application");
    expect(text).toContain("New Application");
    expect(text).toContain("Applied");
    controller.close();
  });

  it("renders possible duplicate warning without highlighting date when date is missing", () => {
    const controller = showDuplicateWarningModal(
      sampleWarning({
        match_level: "possible",
        matched_fields: ["company", "role"],
        new_application: {
          company: "Google",
          role: "Software Engineer Intern",
          application_date: null,
        },
        date_comparison_note: "The new application date is missing.",
      }),
    );

    const modal = document.getElementById("duplicateApplicationWarningModal");
    expect(document.getElementById("duplicateApplicationWarningModalBadge").textContent).toBe(
      "Possible Duplicate",
    );
    expect(document.getElementById("duplicateApplicationWarningModalNote").textContent).toContain(
      "missing",
    );
    // company + role in both cards = 4
    expect(modal.querySelectorAll('[data-matched="true"]').length).toBe(4);
    expect(modal.textContent).toContain("Not specified");
    controller.close();
  });

  it("escapes untrusted HTML in company and role values", () => {
    const xss = '<img src=x onerror="window.__xss=1">';
    const controller = showDuplicateWarningModal(
      sampleWarning({
        existing_application: {
          id: "app-x",
          company: xss,
          role: xss,
          application_date: "2026-12-28",
          status: "Applied",
        },
      }),
    );

    const modal = document.getElementById("duplicateApplicationWarningModal");
    expect(modal.querySelector("img")).toBeNull();
    expect(modal.textContent).toContain(xss);
    expect(window.__xss).toBeUndefined();
    controller.close();
  });

  it("calls onCancel and closes modal on Cancel click and Escape key", () => {
    const onCancel = vi.fn();
    showDuplicateWarningModal(sampleWarning(), { onCancel });

    document.getElementById("duplicateApplicationWarningModalCancelBtn").click();
    expect(onCancel).toHaveBeenCalledTimes(1);
    const modal = document.getElementById("duplicateApplicationWarningModal");
    expect(modal.classList.contains("show")).toBe(false);

    showDuplicateWarningModal(sampleWarning(), { onCancel });
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(onCancel).toHaveBeenCalledTimes(2);
    expect(modal.classList.contains("show")).toBe(false);
  });

  it("disables buttons during confirm to prevent accidental double submission", async () => {
    let resolveConfirm;
    const onConfirm = vi.fn(
      () => new Promise((resolve) => { resolveConfirm = resolve; }),
    );
    showDuplicateWarningModal(sampleWarning(), { onConfirm });

    const continueBtn = document.getElementById("duplicateApplicationWarningModalContinueBtn");
    const cancelBtn = document.getElementById("duplicateApplicationWarningModalCancelBtn");

    continueBtn.click();
    continueBtn.click();

    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(onConfirm).toHaveBeenCalledWith("tok-abc-123");
    expect(continueBtn.disabled).toBe(true);
    expect(cancelBtn.disabled).toBe(true);
    expect(continueBtn.textContent).toBe("Saving...");

    resolveConfirm({ ok: true });
    await Promise.resolve();
    await Promise.resolve();
    expect(document.getElementById("duplicateApplicationWarningModal").classList.contains("show")).toBe(false);
  });

  it("submitApplicationWithDuplicateGuard preserves inputs on cancel and resubmits token on continue", async () => {
    const payload = {
      company_name: "Google",
      role_title: "Software Engineer Intern",
      application_date: "2026-12-28",
    };

    // Cancel path
    const fetchCancel = vi.fn().mockResolvedValueOnce({
      status: 409,
      ok: false,
      json: async () => sampleWarning(),
    });
    const onCancel = vi.fn();
    const onSuccessCancel = vi.fn();
    const cancelPromise = submitApplicationWithDuplicateGuard({
      payload,
      csrfToken: "csrf-1",
      fetchImpl: fetchCancel,
      onCancel,
      onSuccess: onSuccessCancel,
    });
    await new Promise((r) => setTimeout(r, 0));
    document.getElementById("duplicateApplicationWarningModalCancelBtn").click();
    const cancelResult = await cancelPromise;
    expect(cancelResult.status).toBe("cancelled");
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onSuccessCancel).not.toHaveBeenCalled();
    expect(fetchCancel).toHaveBeenCalledTimes(1);

    // Continue Anyway path
    const fetchConfirm = vi
      .fn()
      .mockResolvedValueOnce({
        status: 409,
        ok: false,
        json: async () => sampleWarning({ confirmation_token: "tok-confirm-999" }),
      })
      .mockResolvedValueOnce({
        status: 201,
        ok: true,
        json: async () => ({ success: true, app_id: "app-2", application: payload }),
      });
    const onSuccess = vi.fn();
    const confirmPromise = submitApplicationWithDuplicateGuard({
      payload,
      csrfToken: "csrf-1",
      fetchImpl: fetchConfirm,
      onSuccess,
    });
    await new Promise((r) => setTimeout(r, 0));
    document.getElementById("duplicateApplicationWarningModalContinueBtn").click();
    const confirmResult = await confirmPromise;

    expect(confirmResult.status).toBe("created");
    expect(confirmResult.confirmedDuplicate).toBe(true);
    expect(onSuccess).toHaveBeenCalledTimes(1);
    expect(fetchConfirm).toHaveBeenCalledTimes(2);
    const secondBody = JSON.parse(fetchConfirm.mock.calls[1][1].body);
    expect(secondBody.duplicate_confirmation_token).toBe("tok-confirm-999");
    expect(fetchConfirm.mock.calls[1][1].headers["X-CSRFToken"]).toBe("csrf-1");
  });

  it("shows error inside modal when confirmed submission fails", async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce({
        status: 409,
        ok: false,
        json: async () => sampleWarning(),
      })
      .mockResolvedValueOnce({
        status: 400,
        ok: false,
        json: async () => ({ success: false, error: "Duplicate confirmation expired." }),
      });

    submitApplicationWithDuplicateGuard({
      payload: { company_name: "Google", role_title: "SWE" },
      fetchImpl,
    });
    await new Promise((r) => setTimeout(r, 0));
    document.getElementById("duplicateApplicationWarningModalContinueBtn").click();
    await new Promise((r) => setTimeout(r, 0));

    const errBox = document.getElementById("duplicateApplicationWarningModalError");
    expect(errBox.classList.contains("d-none")).toBe(false);
    expect(errBox.textContent).toContain("expired");
    expect(document.getElementById("duplicateApplicationWarningModalContinueBtn").disabled).toBe(false);
  });
});
