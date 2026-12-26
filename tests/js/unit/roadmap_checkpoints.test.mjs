import { describe, expect, it } from "vitest";

import {
  normalizeMissedResources,
  summarizeCheckpointResult,
  validateCheckpointAnswers,
} from "../../../static/js/modules/roadmap_checkpoints.js";

describe("roadmap_checkpoints pure helpers", () => {
  it("recommends moving on at 4/5 or higher and repeating below 4/5", () => {
    const passRes = summarizeCheckpointResult(4, 5);
    expect(passRes.passed).toBe(true);
    expect(passRes.recommendation).toBe("move_on");
    expect(passRes.percentage).toBe(80);
    expect(passRes.badgeLabel).toContain("Ready to move on");

    const repeatRes = summarizeCheckpointResult(3, 5);
    expect(repeatRes.passed).toBe(false);
    expect(repeatRes.recommendation).toBe("repeat_week");
    expect(repeatRes.percentage).toBe(60);
    expect(repeatRes.badgeLabel).toContain("Repeat week");
  });

  it("validates that all 5 checkpoint answers are selected", () => {
    const qids = ["q1", "q2", "q3", "q4", "q5"];
    const incomplete = validateCheckpointAnswers(qids, { q1: "0", q2: 2 });
    expect(incomplete.complete).toBe(false);
    expect(incomplete.missingIds).toEqual(["q3", "q4", "q5"]);

    const complete = validateCheckpointAnswers(qids, {
      q1: "0",
      q2: "1",
      q3: "2",
      q4: "3",
      q5: "0",
    });
    expect(complete.complete).toBe(true);
    expect(complete.normalized).toEqual({ q1: 0, q2: 1, q3: 2, q4: 3, q5: 0 });
  });

  it("normalizes missed question resources safely", () => {
    const cleaned = normalizeMissedResources([
      { title: "  Python Docs ", url: " https://docs.python.org/3/ ", type: "documentation" },
      { title: "", url: "https://example.com" },
      null,
    ]);
    expect(cleaned).toEqual([
      { title: "Python Docs", url: "https://docs.python.org/3/", type: "documentation" },
    ]);
  });
});
