import { describe, expect, it } from "vitest";

import {
  diffAddedTitles,
  formatWatchStatusBadge,
  normalizeLinesForDiff,
  validatePublicWatchUrl,
} from "../../../static/js/modules/careers_watcher.js";

describe("careers_watcher pure helpers", () => {
  it("validates public http/https watch URLs and rejects unsafe inputs", () => {
    expect(validatePublicWatchUrl("https://careers.example.com/jobs").ok).toBe(true);
    expect(validatePublicWatchUrl("").ok).toBe(false);
    expect(validatePublicWatchUrl("ftp://careers.example.com").ok).toBe(false);
    expect(validatePublicWatchUrl("http://localhost:5000/jobs").ok).toBe(false);
  });

  it("normalizes candidate lines and detects newly added role titles", () => {
    const baseline = normalizeLinesForDiff("Software Engineer\nProduct Designer\n");
    const next = normalizeLinesForDiff(
      "  Software   Engineer \nProduct Designer\nGraduate Backend Engineer\n"
    );

    expect(diffAddedTitles(null, next)).toEqual([]);
    expect(diffAddedTitles(baseline, next)).toEqual(["Graduate Backend Engineer"]);
    expect(diffAddedTitles(baseline, next, "frontend")).toEqual([]);
    expect(diffAddedTitles(baseline, next, "graduate")).toEqual(["Graduate Backend Engineer"]);
  });

  it("maps watch statuses to clean labels and badge classes", () => {
    expect(formatWatchStatusBadge("blocked_by_robots").label).toContain("robots.txt");
    expect(formatWatchStatusBadge("rate_limited").cls).toContain("bg-info");
    expect(formatWatchStatusBadge("paused").label).toBe("Paused");
  });
});
