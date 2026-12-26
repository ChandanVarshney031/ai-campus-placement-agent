/**
 * Pure Roadmap Week Checkpoint Helpers (#2707)
 * Zero DOM dependencies — shared by `roadmap_checkpoints_ui.js` and Vitest tests.
 */

/**
 * Computes pass/fail recommendation metadata from raw score and total.
 * @param {number} score
 * @param {number} total
 * @returns {{ score: number, total: number, percentage: number, passed: boolean, recommendation: string, badgeLabel: string }}
 */
export function summarizeCheckpointResult(score, total) {
  const safeTotal = Math.max(1, Math.floor(Number(total) || 5));
  const safeScore = Math.max(0, Math.min(safeTotal, Math.floor(Number(score) || 0)));
  const percentage = Math.round((safeScore / safeTotal) * 1000) / 10;
  const passMark = Math.min(4, safeTotal);
  const passed = safeScore >= passMark;
  return {
    score: safeScore,
    total: safeTotal,
    percentage,
    passed,
    recommendation: passed ? "move_on" : "repeat_week",
    badgeLabel: passed
      ? `Passed ${safeScore}/${safeTotal} — Ready to move on`
      : `Scored ${safeScore}/${safeTotal} — Repeat week recommended`,
  };
}

/**
 * Validates that every expected question ID has a selected numeric option index.
 * @param {string[]} questionIds
 * @param {Record<string, number|string|null|undefined>} answersMap
 * @returns {{ complete: boolean, missingIds: string[], normalized: Record<string, number> }}
 */
export function validateCheckpointAnswers(questionIds, answersMap) {
  const ids = Array.isArray(questionIds) ? questionIds.map(String) : [];
  const answers = answersMap && typeof answersMap === "object" ? answersMap : {};
  const missingIds = [];
  const normalized = {};

  ids.forEach((qid) => {
    const raw = answers[qid];
    const parsed = raw !== undefined && raw !== null && raw !== "" ? Number(raw) : NaN;
    if (!Number.isInteger(parsed) || parsed < 0) {
      missingIds.push(qid);
    } else {
      normalized[qid] = parsed;
    }
  });

  return {
    complete: ids.length > 0 && missingIds.length === 0,
    missingIds,
    normalized,
  };
}

/**
 * Normalizes a missed question's resource link list with a safe fallback URL.
 * @param {Array<{ title?: string, url?: string, type?: string }>} resources
 * @returns {Array<{ title: string, url: string, type: string }>}
 */
export function normalizeMissedResources(resources) {
  if (!Array.isArray(resources)) {
    return [];
  }
  return resources
    .filter((item) => item && typeof item.title === "string" && typeof item.url === "string")
    .map((item) => ({
      title: item.title.trim(),
      url: item.url.trim(),
      type: String(item.type || "resource").trim(),
    }))
    .filter((item) => item.title && item.url);
}
