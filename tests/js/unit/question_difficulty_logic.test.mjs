import { describe, expect, it } from "vitest";

import {
  computeClientCalibration,
  MIN_RATINGS_FOR_ADJUSTMENT,
  normalizeNominalDifficulty,
} from "../../../static/js/modules/question_difficulty_logic.js";

describe("question_difficulty_logic pure helpers", () => {
  it("normalizes nominal labels and requires minimum ratings before adjusting difficulty", () => {
    expect(normalizeNominalDifficulty("beginner")).toBe("Easy");
    expect(normalizeNominalDifficulty("hard")).toBe("Hard");

    const belowMin = computeClientCalibration({
      nominalDifficulty: "Easy",
      tooHard: MIN_RATINGS_FOR_ADJUSTMENT - 1,
      aboutRight: 0,
      tooEasy: 0,
    });
    expect(belowMin.displayedDifficulty).toBe("Easy");
    expect(belowMin.isAdjusted).toBe(false);
    expect(belowMin.confidenceLevel).toBe("low");

    const atMin = computeClientCalibration({
      nominalDifficulty: "Easy",
      tooHard: MIN_RATINGS_FOR_ADJUSTMENT,
      aboutRight: 0,
      tooEasy: 0,
    });
    expect(atMin.displayedDifficulty).toBe("Medium");
    expect(atMin.isAdjusted).toBe(true);
    expect(atMin.confidencePct).toBeGreaterThanOrEqual(50);
  });

  it("flags large disagreement and suppresses auto-adjustment on polarized ratings", () => {
    const split = computeClientCalibration({
      nominalDifficulty: "Medium",
      tooEasy: 4,
      aboutRight: 0,
      tooHard: 4,
    });
    expect(split.disagreementIndex).toBe(1);
    expect(split.largeDisagreement).toBe(true);
    expect(split.displayedDifficulty).toBe("Medium");
    expect(split.isAdjusted).toBe(false);
    expect(split.confidenceLevel).toBe("low");
  });
});
