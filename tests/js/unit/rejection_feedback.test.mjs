import { describe, expect, it } from "vitest";

import {
  buildRejectionFeedbackDrafts,
  containsArgumentativeOrAccusingLanguage,
  resolveRoundLabel,
} from "../../../static/js/modules/rejection_feedback.js";

describe("rejection_feedback pure helpers", () => {
  it("resolves preset round keys and custom round names", () => {
    expect(resolveRoundLabel("technical_round_1")).toBe("Technical Interview (Round 1)");
    expect(resolveRoundLabel("custom", "Live Debugging Round")).toBe("Live Debugging Round");
    expect(resolveRoundLabel("Hiring Manager Chat")).toBe("Hiring Manager Chat");
  });

  it("generates both recruiter and interviewer versions from entered fields without accusing", () => {
    const res = buildRejectionFeedbackDrafts({
      company: "Horizon Systems",
      role: "Software Engineer",
      round_key: "technical_round_2",
      student_name: "Kavya Rao",
      recruiter_name: "Sneha",
      interviewer_name: "Arjun",
      discussion_topic: "caching architecture",
      tone: "gracious_humble",
    });

    expect(res.ok).toBe(true);
    expect(res.recruiter.subject).toContain("Horizon Systems");
    expect(res.interviewer.subject).toContain("Horizon Systems");

    expect(res.recruiter.body).toContain("Sneha");
    expect(res.recruiter.body).toContain("Technical / System Design Interview (Round 2+)");
    expect(res.recruiter.body).toContain("caching architecture");

    expect(res.interviewer.body).toContain("Arjun");
    expect(res.interviewer.body).toContain("Technical / System Design Interview (Round 2+)");
    expect(res.interviewer.body).toContain("caching architecture");

    expect(containsArgumentativeOrAccusingLanguage(res.recruiter.body)).toBe(false);
    expect(containsArgumentativeOrAccusingLanguage(res.interviewer.body)).toBe(false);
  });

  it("blocks accusing or argumentative wording and requires company, role, and round", () => {
    const missing = buildRejectionFeedbackDrafts({ company: "Acme", role: "SDE" });
    expect(missing.ok).toBe(false);

    const accusing = buildRejectionFeedbackDrafts({
      company: "Acme",
      role: "SDE",
      round: "Final Round",
      discussion_topic: "why did you reject me when it was an unfair decision",
    });
    expect(accusing.ok).toBe(false);
    expect(containsArgumentativeOrAccusingLanguage("You made a mistake")).toBe(true);
  });
});
