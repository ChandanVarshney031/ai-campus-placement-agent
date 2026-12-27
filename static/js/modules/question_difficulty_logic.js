/**
 * Pure Question Difficulty Feedback & Calibration Helpers (#2956)
 * Zero DOM dependencies — shared by `question_difficulty_widget.js` and Vitest tests.
 */

export const MIN_RATINGS_FOR_ADJUSTMENT = 5;
export const DISAGREEMENT_ALERT_THRESHOLD = 0.45;
export const DISAGREEMENT_BLOCK_THRESHOLD = 0.6;
export const MEAN_SHIFT_THRESHOLD = 0.35;

export const DIFFICULTY_TIERS = ["Easy", "Medium", "Hard"];

/**
 * Normalizes a nominal difficulty label onto Easy / Medium / Hard.
 * @param {string} raw
 * @returns {"Easy"|"Medium"|"Hard"}
 */
export function normalizeNominalDifficulty(raw) {
  const clean = String(raw || "Medium")
    .trim()
    .toLowerCase();
  if (clean === "easy" || clean === "beginner" || clean === "1") {
    return "Easy";
  }
  if (clean === "hard" || clean === "advanced" || clean === "expert" || clean === "3") {
    return "Hard";
  }
  return "Medium";
}

/**
 * Client mirror of the documented calibration algorithm (#2956).
 * Adjusts displayed difficulty only when `totalVotes >= minRatings` and disagreement is not extreme.
 * @param {{ nominalDifficulty?: string, tooEasy?: number, aboutRight?: number, tooHard?: number, minRatings?: number }} input
 * @returns {{ nominalDifficulty: string, displayedDifficulty: string, isAdjusted: boolean, totalVotes: number, disagreementIndex: number, largeDisagreement: boolean, confidenceScore: number, confidencePct: number, confidenceLevel: string }}
 */
export function computeClientCalibration(input) {
  const cfg = input && typeof input === "object" ? input : {};
  const nominal = normalizeNominalDifficulty(cfg.nominalDifficulty);
  const minRatings = Math.max(1, Number(cfg.minRatings) || MIN_RATINGS_FOR_ADJUSTMENT);
  const cEasy = Math.max(0, Math.floor(Number(cfg.tooEasy) || 0));
  const cRight = Math.max(0, Math.floor(Number(cfg.aboutRight) || 0));
  const cHard = Math.max(0, Math.floor(Number(cfg.tooHard) || 0));
  const totalVotes = cEasy + cRight + cHard;

  if (totalVotes === 0) {
    return {
      nominalDifficulty: nominal,
      displayedDifficulty: nominal,
      isAdjusted: false,
      totalVotes: 0,
      disagreementIndex: 0,
      largeDisagreement: false,
      confidenceScore: 0,
      confidencePct: 0,
      confidenceLevel: "low",
    };
  }

  const easyShare = cEasy / totalVotes;
  const hardShare = cHard / totalVotes;
  const disagreementIndex = Math.round(2 * Math.min(easyShare, hardShare) * 1000) / 1000;

  if (totalVotes < minRatings) {
    const conf = Math.round(Math.min(0.39, (totalVotes / minRatings) * 0.39) * 100) / 100;
    return {
      nominalDifficulty: nominal,
      displayedDifficulty: nominal,
      isAdjusted: false,
      totalVotes,
      disagreementIndex,
      largeDisagreement: totalVotes >= 4 && disagreementIndex >= DISAGREEMENT_ALERT_THRESHOLD,
      confidenceScore: conf,
      confidencePct: Math.round(conf * 100),
      confidenceLevel: "low",
    };
  }

  const topShare = Math.max(cEasy, cRight, cHard) / totalVotes;
  const sampleFactor = Math.min(1, totalVotes / 15);
  const rawConf = 0.55 * topShare + 0.45 * sampleFactor - 0.35 * disagreementIndex;
  const confidenceScore = Math.round(Math.max(0.05, Math.min(0.99, rawConf)) * 100) / 100;
  const confidencePct = Math.round(confidenceScore * 100);
  const meanShift = (cHard - cEasy) / totalVotes;

  let displayedDifficulty = nominal;
  if (disagreementIndex < DISAGREEMENT_BLOCK_THRESHOLD) {
    const tierIdx = DIFFICULTY_TIERS.indexOf(nominal);
    if (meanShift >= MEAN_SHIFT_THRESHOLD && tierIdx < DIFFICULTY_TIERS.length - 1) {
      displayedDifficulty = DIFFICULTY_TIERS[tierIdx + 1];
    } else if (meanShift <= -MEAN_SHIFT_THRESHOLD && tierIdx > 0) {
      displayedDifficulty = DIFFICULTY_TIERS[tierIdx - 1];
    }
  }

  let confidenceLevel = "medium";
  if (disagreementIndex >= 0.5 || confidenceScore < 0.45) {
    confidenceLevel = "low";
  } else if (totalVotes >= 10 && confidenceScore >= 0.7 && disagreementIndex < 0.35) {
    confidenceLevel = "high";
  }

  return {
    nominalDifficulty: nominal,
    displayedDifficulty,
    isAdjusted: displayedDifficulty !== nominal,
    totalVotes,
    disagreementIndex,
    largeDisagreement: disagreementIndex >= DISAGREEMENT_ALERT_THRESHOLD,
    confidenceScore,
    confidencePct,
    confidenceLevel,
  };
}
