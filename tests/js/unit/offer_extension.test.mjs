import { describe, expect, it } from "vitest";

import {
  assessExtensionWindow,
  buildExtensionDraft,
  computeExtensionDays,
  containsAcceptancePromise,
  formatReadableDate,
} from "../../../static/js/modules/offer_extension.js";

describe("offer_extension pure helpers", () => {
  it("formats ISO dates nicely and handles non-ISO strings gracefully", () => {
    expect(formatReadableDate("2026-05-22")).toBe("May 22, 2026");
    expect(formatReadableDate("next Friday")).toBe("next Friday");
    expect(formatReadableDate("")).toBe("");
  });

  it("computes extension window days and classifies risk tiers", () => {
    expect(computeExtensionDays("2026-05-15", "2026-05-21")).toBe(6);
    expect(assessExtensionWindow(5).level).toBe("ideal");
    expect(assessExtensionWindow(10).level).toBe("moderate");
    expect(assessExtensionWindow(21).level).toBe("caution");
    expect(assessExtensionWindow(0).level).toBe("error");
    expect(assessExtensionWindow(null).level).toBe("info");
  });

  it("builds a polite draft with proposed new date, thank-you, and zero acceptance promises", () => {
    const res = buildExtensionDraft({
      student_name: "Priya Nair",
      recipient_name: "Rohan",
      company: "Acme Corp",
      role: "Software Engineer",
      current_deadline: "2026-05-15",
      proposed_new_date: "2026-05-22",
      reason_key: "ongoing_processes",
      tone: "warm_professional",
    });

    expect(res.ok).toBe(true);
    expect(res.subject).toContain("Acme Corp");
    expect(res.subject).toContain("Software Engineer");
    expect(res.body).toContain("May 22, 2026");
    expect(res.body.toLowerCase()).toContain("thank you");
    expect(containsAcceptancePromise(res.body)).toBe(false);
    expect(res.assessment.days).toBe(7);
  });

  it("works when reason is omitted and rejects promises of acceptance in custom reason", () => {
    const noReason = buildExtensionDraft({
      company: "Beta Systems",
      role: "Analyst",
      proposed_new_date: "2026-06-01",
      reason_key: "none",
    });
    expect(noReason.ok).toBe(true);
    expect(noReason.body).toContain("June 1, 2026");
    expect(noReason.body.toLowerCase()).toContain("thank you");
    expect(containsAcceptancePromise(noReason.body)).toBe(false);

    const blocked = buildExtensionDraft({
      company: "Beta Systems",
      role: "Analyst",
      proposed_new_date: "2026-06-01",
      reason_key: "custom",
      custom_reason: "I promise I will accept the offer next week",
    });
    expect(blocked.ok).toBe(false);
    expect(blocked.error).toContain("promising");
  });
});
