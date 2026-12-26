import { describe, expect, it } from "vitest";

import {
  calculateTargetPct,
  calculateWeeklyStreakFromFlags,
  isBehindMidweek,
} from "../../../static/js/modules/weekly_targets.js";

describe("weekly_targets pure helpers", () => {
  it("computes bounded percentage toward weekly target", () => {
    expect(calculateTargetPct(3, 5)).toBe(60);
    expect(calculateTargetPct(8, 5)).toBe(100);
    expect(calculateTargetPct(2, null)).toBe(0);
    expect(calculateTargetPct(2, 0)).toBe(0);
  });

  it("detects when a student is behind midweek (Wed..Sun) and safe early week (Mon..Tue)", () => {
    expect(
      isBehindMidweek({
        appsCount: 1,
        appsTarget: 4,
        netCount: 0,
        netTarget: 2,
        utcDay: 1, // Monday
      })
    ).toBe(false);

    expect(
      isBehindMidweek({
        appsCount: 2,
        appsTarget: 4,
        netCount: 2,
        netTarget: 2,
        utcDay: 3, // Wednesday
      })
    ).toBe(true);

    expect(
      isBehindMidweek({
        appsCount: 4,
        appsTarget: 4,
        netCount: 2,
        netTarget: 2,
        utcDay: 4, // Thursday, already met
      })
    ).toBe(false);
  });

  it("preserves prior completed streak during an in-progress week and resets only after a missed week", () => {
    // Current week unfinished (false), but prior 3 weeks met -> keeps streak of 3
    expect(calculateWeeklyStreakFromFlags([false, true, true, true, false], true)).toBe(3);

    // Current week met (+1) on top of prior 2 weeks -> streak of 3
    expect(calculateWeeklyStreakFromFlags([true, true, true, false], true)).toBe(3);

    // Previous completed week missed (index 1 is false), current unfinished -> 0
    expect(calculateWeeklyStreakFromFlags([false, false, true, true], true)).toBe(0);

    // Previous completed week missed (index 1 is false), current already met -> 1
    expect(calculateWeeklyStreakFromFlags([true, false, true, true], true)).toBe(1);
  });
});
