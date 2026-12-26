/**
 * Pure Reference Check Briefing & Checklist Helpers (#2709)
 * Zero DOM dependencies — shared by `reference_check_ui.js` and Vitest tests.
 */

/**
 * Formats an ISO YYYY-MM-DD deadline or returns trimmed freeform text.
 * @param {string} raw
 * @returns {string}
 */
export function formatDeadlineText(raw) {
  const cleaned = typeof raw === "string" ? raw.trim() : "";
  if (!cleaned) {
    return "";
  }
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(cleaned);
  if (!match) {
    return cleaned;
  }
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const dt = new Date(Date.UTC(year, month - 1, day));
  if (
    dt.getUTCFullYear() !== year ||
    dt.getUTCMonth() !== month - 1 ||
    dt.getUTCDate() !== day
  ) {
    return cleaned;
  }
  return dt.toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
}

/**
 * Normalizes newline/semicolon-separated or array key points into concise bullets.
 * @param {string|string[]} rawPoints
 * @param {string} targetRole
 * @returns {string[]}
 */
export function parseKeyPoints(rawPoints, targetRole) {
  const roleLabel = String(targetRole || "the target role").trim() || "the target role";
  let items = [];
  if (Array.isArray(rawPoints)) {
    items = rawPoints.map((x) => String(x || "").replace(/^[-*\s]+|\s+$/g, "")).filter(Boolean);
  } else if (typeof rawPoints === "string") {
    items = rawPoints
      .split(/[\n;]+/)
      .map((x) => x.replace(/^[-*\s]+|\s+$/g, ""))
      .filter(Boolean);
  }
  if (items.length === 0) {
    return [
      `Hands-on technical and analytical problem-solving relevant to ${roleLabel}`,
      "Ownership, reliability, and clear communication when working toward deadlines",
    ];
  }
  return items.slice(0, 6);
}

/**
 * Computes checklist completion counts and percentage.
 * @param {number} totalCount
 * @param {string[]} checkedIds
 * @returns {{ checkedCount: number, totalCount: number, completionPct: number }}
 */
export function computeChecklistStats(totalCount, checkedIds) {
  const safeTotal = Math.max(0, Math.floor(Number(totalCount) || 0));
  const uniqueChecked = Array.isArray(checkedIds) ? new Set(checkedIds).size : 0;
  const boundedChecked = Math.min(safeTotal, Math.max(0, uniqueChecked));
  const completionPct =
    safeTotal > 0 ? Math.round((boundedChecked / safeTotal) * 1000) / 10 : 0;
  return {
    checkedCount: boundedChecked,
    totalCount: safeTotal,
    completionPct,
  };
}

/**
 * Builds a concise referee briefing note locally from role and referee inputs.
 * @param {Record<string, unknown>} input
 * @returns {{ ok: boolean, error?: string, subject?: string, note?: string, keyPoints?: string[] }}
 */
export function buildRefereeBriefingNote(input) {
  const data = input && typeof input === "object" ? input : {};
  const refereeName = String(data.referee_name || "").trim();
  const targetRole = String(data.target_role || data.role || "").trim();
  const rawDeadline = String(data.deadline || "").trim();
  const targetCompany = String(data.target_company || data.company || "").trim();
  const refereeTitle = String(data.referee_title || "").trim();
  const relationship =
    String(data.relationship || "project / work collaboration").trim() ||
    "project / work collaboration";
  const studentName = String(data.student_name || "").trim() || "[Your Name]";

  if (!refereeName || !targetRole || !rawDeadline) {
    return {
      ok: false,
      error: "Referee name, target role, and reference deadline are required.",
    };
  }

  const keyPoints = parseKeyPoints(data.key_points, targetRole);
  const deadlineDisplay = formatDeadlineText(rawDeadline);
  const rolePhrase = targetCompany ? `${targetRole} at ${targetCompany}` : targetRole;
  const titleSuffix = refereeTitle ? ` (${refereeTitle})` : "";
  const bulletsBlock = keyPoints.map((pt) => `- ${pt}`).join("\n");

  const subject = `Quick briefing for ${rolePhrase} reference check (by ${deadlineDisplay})`;
  const note = [
    `Hi ${refereeName}${titleSuffix},`,
    `Thank you again for agreeing to serve as a reference for my application for the ${rolePhrase} role. To make it easy when their team reaches out, here is a quick summary before the ${deadlineDisplay} deadline.`,
    `Context: You know my work from our ${relationship}.\nKey points that align well with ${targetRole}:\n${bulletsBlock}`,
    "What they may ask: Usually employers verify how we worked together, top strengths, reliability/teamwork, and areas of growth (exact steps vary by company).",
    `Please let me know if you need my updated resume or any project links ahead of ${deadlineDisplay}. Thank you so much for your support!\n\nBest regards,\n${studentName}`,
  ].join("\n\n");

  return {
    ok: true,
    subject,
    note,
    keyPoints,
  };
}
