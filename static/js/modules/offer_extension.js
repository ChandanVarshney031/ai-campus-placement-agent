/**
 * Pure Offer Decision Deadline Extension Helpers (#2712)
 * Zero DOM dependencies — shared by `offer_extension_ui.js` and Vitest tests.
 */

export const REASON_SENTENCES = {
  none: "",
  ongoing_processes:
    "I am currently wrapping up a few pre-scheduled final conversations and want to review all options carefully before making a long-term commitment.",
  family_relocation:
    "I would like a little more time to carefully review the compensation and relocation details with my family before giving my final response.",
  academic_commitments:
    "With upcoming academic assessments and project deadlines this week, a brief extension would allow me to review the offer details with full focus.",
};

const PROMISE_PATTERNS = [
  /\b(?:i|we)\s+(?:will|shall|promise|guarantee|commit|pledge|assure\s+you)(?:\s+that\s+(?:i|we)(?:\s+will)?)?(?:\s+(?:definitely|certainly|surely|absolutely|100%))?(?:\s+to)?\s+(?:accept|sign|join)\b/i,
  /\b(?:promise|guarantee|commitment)\s+(?:to\s+|of\s+)?(?:accept|acceptance|sign|signing|join)\b/i,
  /\bdefinitely\s+(?:accept|sign|join)\b/i,
  /\byou\s+have\s+my\s+word\b/i,
];

/**
 * Returns true if text contains language promising or guaranteeing offer acceptance.
 * @param {string} text
 * @returns {boolean}
 */
export function containsAcceptancePromise(text) {
  if (!text || typeof text !== "string") {
    return false;
  }
  return PROMISE_PATTERNS.some((pattern) => pattern.test(text));
}

/**
 * Parse an ISO YYYY-MM-DD date string strictly in UTC.
 * @param {string} raw
 * @returns {Date|null}
 */
export function parseIsoDate(raw) {
  if (!raw || typeof raw !== "string") {
    return null;
  }
  const trimmed = raw.trim();
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(trimmed);
  if (!match) {
    return null;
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
    return null;
  }
  return dt;
}

/**
 * Format an ISO YYYY-MM-DD date as e.g. "May 22, 2026", or return trimmed text.
 * @param {string} raw
 * @returns {string}
 */
export function formatReadableDate(raw) {
  const trimmed = typeof raw === "string" ? raw.trim() : "";
  if (!trimmed) {
    return "";
  }
  const parsed = parseIsoDate(trimmed);
  if (!parsed) {
    return trimmed;
  }
  return parsed.toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
}

/**
 * Calculate day difference between current deadline and proposed new date.
 * @param {string} currentDeadlineIso
 * @param {string} proposedNewDateIso
 * @returns {number|null}
 */
export function computeExtensionDays(currentDeadlineIso, proposedNewDateIso) {
  const currentDt = parseIsoDate(currentDeadlineIso);
  const newDt = parseIsoDate(proposedNewDateIso);
  if (!currentDt || !newDt) {
    return null;
  }
  const diffMs = newDt.getTime() - currentDt.getTime();
  return Math.round(diffMs / 86400000);
}

/**
 * Return guidance badge classification for the requested extension days.
 * @param {number|null} days
 * @returns {{ days: number|null, level: string, label: string, note: string }}
 */
export function assessExtensionWindow(days) {
  if (days === null || typeof days !== "number" || !Number.isFinite(days)) {
    return {
      days: null,
      level: "info",
      label: "Specific new date included",
      note: "Most recruiters comfortably approve 3–7 business days when given a concrete date.",
    };
  }
  if (days <= 0) {
    return {
      days,
      level: "error",
      label: "Proposed date must be after current deadline",
      note: "Choose a proposed decision date after your current offer deadline.",
    };
  }
  if (days <= 7) {
    return {
      days,
      level: "ideal",
      label: `${days}-day extension (standard & reasonable)`,
      note: "Requests of up to one week are routine and widely considered reasonable.",
    };
  }
  if (days <= 14) {
    return {
      days,
      level: "moderate",
      label: `${days}-day extension (moderate — up to 2 weeks)`,
      note: "Extensions between 1 and 2 weeks are often workable when paired with a brief, factual reason.",
    };
  }
  return {
    days,
    level: "caution",
    label: `${days}-day extension (longer than typical 2-week window)`,
    note: "Extensions beyond two weeks may be harder to approve; consider requesting 5–7 business days.",
  };
}

/**
 * Build an editable, non-committal offer extension draft locally.
 * @param {Record<string, unknown>} input
 * @returns {{ ok: boolean, error?: string, subject?: string, body?: string, assessment?: object }}
 */
export function buildExtensionDraft(input) {
  const data = input && typeof input === "object" ? input : {};
  const company = String(data.company || "").trim();
  const role = String(data.role || "").trim();
  const proposedRaw = String(data.proposed_new_date || "").trim();
  const currentRaw = String(data.current_deadline || "").trim();
  const studentName = String(data.student_name || "").trim() || "[Your Name]";
  const recipient = String(data.recipient_name || "").trim() || "Hiring Team";
  const tone = String(data.tone || "warm_professional").trim().toLowerCase();
  const reasonKey = String(data.reason_key || "none").trim().toLowerCase();
  const customReason = String(data.custom_reason || "").trim();

  if (!company || !role || !proposedRaw) {
    return {
      ok: false,
      error: "Company, role, and proposed new decision date are required.",
    };
  }

  const days = computeExtensionDays(currentRaw, proposedRaw);
  if (days !== null && days <= 0) {
    return {
      ok: false,
      error: "Proposed new decision date must be after the current offer deadline.",
    };
  }

  if (containsAcceptancePromise(customReason)) {
    return {
      ok: false,
      error:
        "Avoid promising or guaranteeing acceptance in your reason; keep wording enthusiastic yet uncommitted.",
    };
  }

  let reasonSentence = "";
  if (reasonKey === "custom") {
    if (customReason) {
      reasonSentence = /[.!?]$/.test(customReason) ? customReason : `${customReason}.`;
    }
  } else if (Object.prototype.hasOwnProperty.call(REASON_SENTENCES, reasonKey)) {
    reasonSentence = REASON_SENTENCES[reasonKey];
  }

  const proposedDisplay = formatReadableDate(proposedRaw);
  const currentDisplay = currentRaw ? formatReadableDate(currentRaw) : "";
  const salutation = tone === "concise_direct" ? `Hi ${recipient},` : `Dear ${recipient},`;
  const signoff = tone === "concise_direct" ? "Best regards," : "Warm regards,";

  const askSentence = currentDisplay
    ? `My current response deadline is ${currentDisplay}, and I would like to respectfully ask if it would be possible to extend my decision deadline to ${proposedDisplay}.`
    : `I would like to respectfully ask if it would be possible to extend my offer decision deadline to ${proposedDisplay}.`;

  const middleParagraph = reasonSentence ? `${askSentence} ${reasonSentence}` : askSentence;

  const body = [
    salutation,
    `Thank you very much for extending the offer for the ${role} position at ${company}. I sincerely appreciate the time you and the team spent speaking with me, and I am genuinely enthusiastic about the role and the work your team is doing.`,
    middleParagraph,
    `I want to ensure I give this opportunity careful consideration so that I can make a thoughtful, confident decision. Please let me know if ${proposedDisplay} works for your hiring timeline. Thank you again for your time, flexibility, and consideration.`,
    `${signoff}\n${studentName}`,
  ].join("\n\n");

  const subject = `Offer Decision Deadline Extension Request – ${role} (${company})`;

  return {
    ok: true,
    subject,
    body,
    assessment: assessExtensionWindow(days),
  };
}
