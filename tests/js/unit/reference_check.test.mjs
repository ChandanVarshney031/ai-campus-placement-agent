import { describe, expect, it } from "vitest";

import {
  buildRefereeBriefingNote,
  computeChecklistStats,
  formatDeadlineText,
  parseKeyPoints,
} from "../../../static/js/modules/reference_check.js";

describe("reference_check pure helpers", () => {
  it("formats deadlines cleanly and falls back gracefully on non-ISO input", () => {
    expect(formatDeadlineText("2026-07-15")).toBe("July 15, 2026");
    expect(formatDeadlineText("Friday evening")).toBe("Friday evening");
    expect(formatDeadlineText("")).toBe("");
  });

  it("parses custom key points or provides role-relevant defaults", () => {
    expect(parseKeyPoints("Built CI runner\nShipped caching layer", "SDE")).toEqual([
      "Built CI runner",
      "Shipped caching layer",
    ]);
    const fallback = parseKeyPoints("", "Data Engineer");
    expect(fallback.length).toBe(2);
    expect(fallback[0]).toContain("Data Engineer");
  });

  it("computes bounded checklist completion stats", () => {
    expect(computeChecklistStats(6, ["a", "b", "a"])).toEqual({
      checkedCount: 2,
      totalCount: 6,
      completionPct: 33.3,
    });
    expect(computeChecklistStats(0, [])).toEqual({
      checkedCount: 0,
      totalCount: 0,
      completionPct: 0,
    });
  });

  it("builds briefing note containing referee, role, company, key points, and deadline", () => {
    const res = buildRefereeBriefingNote({
      referee_name: "Dr. Ananya Kulkarni",
      referee_title: "Professor",
      relationship: "Capstone Guide",
      target_role: "Software Engineer",
      target_company: "Vertex Labs",
      key_points: "Designed microservice tests\nPresented final demo",
      deadline: "2026-07-20",
      student_name: "Rohan",
    });

    expect(res.ok).toBe(true);
    expect(res.subject).toContain("Software Engineer");
    expect(res.note).toContain("Dr. Ananya Kulkarni");
    expect(res.note).toContain("Vertex Labs");
    expect(res.note).toContain("July 20, 2026");
    expect(res.note).toContain("Designed microservice tests");
    expect(res.note.toLowerCase()).toContain("vary by company");
  });
});
