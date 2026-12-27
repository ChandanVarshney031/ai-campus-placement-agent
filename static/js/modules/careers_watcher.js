/**
 * Pure Careers Page Watcher Helpers (#2704)
 * Zero DOM dependencies — shared by `careers_watcher_ui.js` and Vitest tests.
 */

const STATUS_BADGE_MAP = {
  active: { label: "Active", cls: "bg-success" },
  paused: { label: "Paused", cls: "bg-secondary" },
  pending: { label: "Not checked yet", cls: "bg-light text-dark border" },
  baseline_recorded: { label: "Baseline saved", cls: "bg-info text-dark" },
  no_changes: { label: "No new titles", cls: "bg-secondary" },
  new_openings: { label: "New openings found", cls: "bg-success" },
  blocked_by_robots: { label: "Blocked by robots.txt", cls: "bg-warning text-dark" },
  bot_blocked: { label: "Bot protection blocked", cls: "bg-warning text-dark" },
  timeout: { label: "Timed out", cls: "bg-danger" },
  rate_limited: { label: "Rate limited (1/hr)", cls: "bg-info text-dark" },
  fetch_error: { label: "Check failed", cls: "bg-danger" },
};

/**
 * Validates that a user-submitted careers page URL uses public http/https.
 * @param {string} rawUrl
 * @returns {{ ok: boolean, url: string, error?: string }}
 */
export function validatePublicWatchUrl(rawUrl) {
  const cleaned = String(rawUrl || "").trim();
  if (!cleaned) {
    return { ok: false, url: "", error: "Careers page URL is required." };
  }
  try {
    const parsed = new URL(cleaned);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return { ok: false, url: "", error: "Only http:// or https:// URLs are supported." };
    }
    const host = (parsed.hostname || "").toLowerCase();
    if (!host || host === "localhost" || host.endsWith(".local")) {
      return { ok: false, url: "", error: "Enter a public company careers page URL." };
    }
    return { ok: true, url: cleaned };
  } catch {
    return { ok: false, url: "", error: "Enter a valid URL starting with https:// or http://." };
  }
}

/**
 * Normalizes plain text lines for client-side preview or testing.
 * @param {string} rawText
 * @returns {string[]}
 */
export function normalizeLinesForDiff(rawText) {
  if (!rawText || typeof rawText !== "string") {
    return [];
  }
  const seen = new Set();
  const out = [];
  rawText.split(/\r?\n/).forEach((line) => {
    const cleaned = line.trim().split(/\s+/).filter(Boolean).join(" ");
    if (cleaned.length < 4 || cleaned.length > 140) {
      return;
    }
    const low = cleaned.toLowerCase();
    if (!seen.has(low)) {
      seen.add(low);
      out.push(cleaned);
    }
  });
  return out;
}

/**
 * Computes newly added job titles between baseline lines and current lines.
 * @param {string[]|null} prevLines
 * @param {string[]} currLines
 * @param {string} [keywordsRaw=""]
 * @returns {string[]}
 */
export function diffAddedTitles(prevLines, currLines, keywordsRaw = "") {
  if (!Array.isArray(prevLines)) {
    return [];
  }
  const prevSet = new Set(prevLines.map((x) => String(x).trim().toLowerCase()));
  const added = (Array.isArray(currLines) ? currLines : []).filter(
    (line) => !prevSet.has(String(line).trim().toLowerCase())
  );
  const tokens = String(keywordsRaw || "")
    .split(/[,;\n]+/)
    .map((k) => k.trim().toLowerCase())
    .filter(Boolean);
  if (tokens.length === 0) {
    return added;
  }
  return added.filter((title) => tokens.some((tok) => String(title).toLowerCase().includes(tok)));
}

/**
 * Returns badge display label and Bootstrap class for a watch check status.
 * @param {string} status
 * @returns {{ label: string, cls: string }}
 */
export function formatWatchStatusBadge(status) {
  const key = String(status || "pending").trim().toLowerCase();
  return STATUS_BADGE_MAP[key] || { label: key, cls: "bg-secondary" };
}
