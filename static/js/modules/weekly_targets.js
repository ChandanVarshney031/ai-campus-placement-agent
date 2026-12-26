/**
 * Pure Weekly Targets & Streak Helpers (#2706)
 * Zero DOM dependencies — shared by `weekly_targets_ui.js` and Vitest tests.
 */

/**
 * Calculates bounded percentage (0..100, 1 decimal place) toward a weekly target.
 * @param {number} count
 * @param {number|null|undefined} target
 * @returns {number}
 */
export function calculateTargetPct(count, target) {
  const safeTarget = Number(target);
  if (!Number.isFinite(safeTarget) || safeTarget <= 0) {
    return 0;
  }
  const safeCount = Math.max(0, Number(count) || 0);
  const raw = Math.round((safeCount / safeTarget) * 1000) / 10;
  return Math.min(100, raw);
}

/**
 * Returns true if the student is midweek (Wed..Sun, JS UTC day >= 3 or 0) and behind target.
 * Note: Date.getUTCDay(): 0=Sun, 1=Mon, 2=Tue, 3=Wed, 4=Thu, 5=Fri, 6=Sat.
 * @param {{ appsCount: number, appsTarget: number|null, netCount: number, netTarget: number|null, utcDay: number }} params
 * @returns {boolean}
 */
export function isBehindMidweek(params) {
  const p = params && typeof params === "object" ? params : {};
  const hasApp = Number(p.appsTarget) > 0;
  const hasNet = Number(p.netTarget) > 0;
  if (!hasApp && !hasNet) {
    return false;
  }
  const day = Number(p.utcDay);
  const midweekOrLater = day === 0 || day >= 3;
  if (!midweekOrLater) {
    return false;
  }
  const appMet = !hasApp || Number(p.appsCount || 0) >= Number(p.appsTarget);
  const netMet = !hasNet || Number(p.netCount || 0) >= Number(p.netTarget);
  return !(appMet && netMet);
}

/**
 * Calculates consecutive weeks meeting active targets given ordered weekly booleans
 * where index 0 is the current in-progress week and index 1..N are prior completed weeks.
 * Streak resets only after a missed completed week (unfinished week 0 does not break prior streak).
 * @param {boolean[]} weeksMetDesc
 * @param {boolean} targetsConfigured
 * @returns {number}
 */
export function calculateWeeklyStreakFromFlags(weeksMetDesc, targetsConfigured = true) {
  if (!targetsConfigured || !Array.isArray(weeksMetDesc) || weeksMetDesc.length === 0) {
    return 0;
  }
  let completedStreak = 0;
  for (let i = 1; i < weeksMetDesc.length; i += 1) {
    if (weeksMetDesc[i]) {
      completedStreak += 1;
    } else {
      break;
    }
  }
  return completedStreak + (weeksMetDesc[0] ? 1 : 0);
}
