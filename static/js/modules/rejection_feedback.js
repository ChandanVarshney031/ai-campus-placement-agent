/**
 * Pure Post-Rejection Feedback Request Helpers (#2711)
 * Zero DOM dependencies — shared by `rejection_feedback_ui.js` and Vitest tests.
 */

export const ROUND_OPTIONS = {
  screening: "Recruiter / Resume Screening",
  online_assessment: "Online Assessment / Coding Test",
  technical_round_1: "Technical Interview (Round 1)",
  technical_round_2: "Technical / System Design Interview (Round 2+)",
  final_loop: "Final / Hiring Manager Interview Loop",
  hr_round: "HR / Culture Fit Discussion",
};

const ARGUMENTATIVE_PATTERNS = [
  /\b(?:unfair|biased|rigged|discriminat\w*|incompetent|clueless|unqualified)\b/i,
  /\b(?:wrong\s+decision|made\s+a\s+mistake|bad\s+decision|reconsider\s+(?:the\s+|my\s+)?rejection|appeal\s+this)\b/i,
  /\b(?:you\s+missed|you\s+ignored|you\s+didn'?t\s+(?:even\s+)?(?:read|look|listen|understand)|why\s+did\s+you\s+reject)\b/i,
  /\b(?:i\s+deserve|should\s+have\s+passed|clearly\s+better\s+than)\b/i,
];

/**
 * Returns true if text accuses, blames, or argues with the interview decision.
 * @param {string} text
 * @returns {boolean}
 */
export function containsArgumentativeOrAccusingLanguage(text) {
  if (!text || typeof text !== "string") {
    return false;
  }
  return ARGUMENTATIVE_PATTERNS.some((pattern) => pattern.test(text));
}

/**
 * Resolves either a preset round key or a custom round label.
 * @param {string} roundKeyOrText
 * @param {string} [customRound]
 * @returns {string}
 */
export function resolveRoundLabel(roundKeyOrText, customRound = "") {
  const custom = String(customRound || "").trim();
  const key = String(roundKeyOrText || "").trim();
  if (key === "custom") {
    return custom;
  }
  const lower = key.toLowerCase();
  if (Object.prototype.hasOwnProperty.call(ROUND_OPTIONS, lower)) {
    return ROUND_OPTIONS[lower];
  }
  return key || custom;
}

/**
 * Builds both the Recruiter version and Interviewer version from entered fields.
 * @param {Record<string, unknown>} input
 * @returns {{ ok: boolean, error?: string, recruiter?: object, interviewer?: object }}
 */
export function buildRejectionFeedbackDrafts(input) {
  const data = input && typeof input === "object" ? input : {};
  const company = String(data.company || "").trim();
  const role = String(data.role || "").trim();
  const roundLabel = resolveRoundLabel(
    data.round !== undefined ? String(data.round) : String(data.round_key || ""),
    String(data.custom_round || "")
  );
  const discussionTopic = String(data.discussion_topic || "").trim();
  const studentName = String(data.student_name || "").trim() || "[Your Name]";
  const recruiterName = String(data.recruiter_name || "").trim() || "Hiring Team";
  const interviewerName = String(data.interviewer_name || "").trim() || "Interviewer";
  const tone = String(data.tone || "gracious_humble").trim().toLowerCase();

  if (!company || !role || !roundLabel) {
    return {
      ok: false,
      error: "Company, role, and interview round are required.",
    };
  }

  if (
    containsArgumentativeOrAccusingLanguage(roundLabel) ||
    containsArgumentativeOrAccusingLanguage(discussionTopic)
  ) {
    return {
      ok: false,
      error:
        "Keep phrasing gracious and focused on learning; avoid arguing with or accusing the hiring team.",
    };
  }

  const isConcise = tone === "concise_direct" || tone === "concise_neutral";
  const salutationRecruiter = isConcise ? `Hi ${recruiterName},` : `Dear ${recruiterName},`;
  const salutationInterviewer = isConcise ? `Hi ${interviewerName},` : `Dear ${interviewerName},`;
  const signoff = isConcise ? "Best regards," : "Warm regards,";
  const topicClause = discussionTopic ? ` (especially around ${discussionTopic})` : "";

  const recruiterSubject = `Thank you & quick feedback request – ${role} (${company})`;
  const recruiterBody = [
    salutationRecruiter,
    `Thank you for updating me regarding the ${role} role at ${company} and for coordinating the ${roundLabel}. While I am sorry not to be moving forward this time, I sincerely appreciate the time you and the team invested.`,
    `As I continue preparing for upcoming roles, I would be grateful for any brief, high-level feedback you are able to share from my ${roundLabel}${topicClause}—even one skill or interview area to focus on would be genuinely helpful. I completely understand if company policy or your schedule prevents sharing individual notes.`,
    "Thank you again for your time, and I wish you and the team all the best.",
    `${signoff}\n${studentName}`,
  ].join("\n\n");

  const interviewerSubject = `Thank you for speaking with me – ${role} at ${company}`;
  const interviewerBody = [
    salutationInterviewer,
    `Thank you very much for taking the time to speak with me during the ${roundLabel} for the ${role} position at ${company}. I genuinely enjoyed learning about your team's work${topicClause}.`,
    "I understand the team decided to move forward with other candidates, and I respect that decision. If you happen to have a spare moment, I would deeply value one or two short pointers on where I can strengthen my technical depth or communication for future interviews. Please feel no pressure to reply if your policy or workload does not allow it.",
    "Thank you again for the conversation and your guidance.",
    `${signoff}\n${studentName}`,
  ].join("\n\n");

  return {
    ok: true,
    recruiter: {
      subject: recruiterSubject,
      body: recruiterBody,
    },
    interviewer: {
      subject: interviewerSubject,
      body: interviewerBody,
    },
  };
}
