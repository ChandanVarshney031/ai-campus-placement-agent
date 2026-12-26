/**
 * Client-Side Web Speech Transcript Delivery Analyzer (#758, #1807, #2717)
 * =========================================================================
 * Analyzes Web Speech API transcripts purely in the browser with zero
 * audio uploads to the server. Supports student-defined custom filler
 * words/phrases, configurable target WPM pace range, local per-student
 * preference persistence & reset, and multi-session pace progress tracking.
 */

export const COMMON_FILLER_WORDS = [
  "um",
  "uh",
  "er",
  "ah",
  "like",
  "you know",
  "basically",
  "actually",
  "literally",
  "sort of",
  "kind of",
  "i mean",
  "right",
];

export const DEFAULT_PACE_MIN_WPM = 110;
export const DEFAULT_PACE_MAX_WPM = 165;

const PREFS_STORAGE_PREFIX = "voice_feedback_prefs_v1:";
const PROGRESS_STORAGE_PREFIX = "voice_pace_progress_v1:";

function escapeRegExp(text) {
  return String(text).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function resolveStorage(explicitStorage) {
  if (explicitStorage) return explicitStorage;
  try {
    if (typeof window !== "undefined" && window.localStorage) {
      return window.localStorage;
    }
    if (typeof localStorage !== "undefined") {
      return localStorage;
    }
  } catch {
    return null;
  }
  return null;
}

/**
 * Normalizes custom filler words or multi-word phrases into deduplicated lowercase strings.
 * @param {string | string[] | null | undefined} input
 * @returns {string[]}
 */
export function normalizeCustomFillers(input) {
  let rawItems = [];
  if (Array.isArray(input)) {
    rawItems = input;
  } else if (typeof input === "string") {
    rawItems = input.split(/[,\n]+/);
  }
  const seen = new Set();
  const out = [];
  for (const item of rawItems) {
    const clean = String(item || "")
      .trim()
      .toLowerCase()
      .replace(/\s+/g, " ");
    if (!clean || seen.has(clean)) continue;
    seen.add(clean);
    out.push(clean);
  }
  return out;
}

/**
 * Normalizes a target WPM pace range within safe bounds [60, 240].
 * @param {number | string | null | undefined} minWpm
 * @param {number | string | null | undefined} maxWpm
 * @returns {{ minWpm: number, maxWpm: number, label: string }}
 */
export function normalizePaceTargetRange(minWpm, maxWpm) {
  let minVal = Number(minWpm);
  let maxVal = Number(maxWpm);
  if (!Number.isFinite(minVal) || minVal <= 0) minVal = DEFAULT_PACE_MIN_WPM;
  if (!Number.isFinite(maxVal) || maxVal <= 0) maxVal = DEFAULT_PACE_MAX_WPM;
  minVal = Math.max(60, Math.min(230, Math.round(minVal)));
  maxVal = Math.max(70, Math.min(240, Math.round(maxVal)));
  if (minVal > maxVal) {
    const swapped = minVal;
    minVal = maxVal;
    maxVal = swapped;
  }
  return {
    minWpm: minVal,
    maxWpm: maxVal,
    label: `${minVal}-${maxVal} WPM`,
  };
}

/**
 * Loads per-student voice feedback preferences locally in the browser.
 * @param {string} [studentKey='default']
 * @param {Storage | null} [storage]
 */
export function getVoiceFeedbackPreferences(studentKey = "default", storage = null) {
  const store = resolveStorage(storage);
  const key = `${PREFS_STORAGE_PREFIX}${String(studentKey || "default").trim() || "default"}`;
  const defaults = {
    customFillers: [],
    paceMinWpm: DEFAULT_PACE_MIN_WPM,
    paceMaxWpm: DEFAULT_PACE_MAX_WPM,
  };
  if (!store) return defaults;
  try {
    const raw = store.getItem(key);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw);
    const target = normalizePaceTargetRange(parsed.paceMinWpm, parsed.paceMaxWpm);
    return {
      customFillers: normalizeCustomFillers(parsed.customFillers),
      paceMinWpm: target.minWpm,
      paceMaxWpm: target.maxWpm,
    };
  } catch {
    return defaults;
  }
}

/**
 * Saves per-student custom fillers and pace target locally in the browser.
 * @param {{ customFillers?: string | string[], paceMinWpm?: number, paceMaxWpm?: number }} prefs
 * @param {string} [studentKey='default']
 * @param {Storage | null} [storage]
 */
export function saveVoiceFeedbackPreferences(prefs, studentKey = "default", storage = null) {
  const store = resolveStorage(storage);
  const key = `${PREFS_STORAGE_PREFIX}${String(studentKey || "default").trim() || "default"}`;
  const target = normalizePaceTargetRange(prefs?.paceMinWpm, prefs?.paceMaxWpm);
  const normalized = {
    customFillers: normalizeCustomFillers(prefs?.customFillers),
    paceMinWpm: target.minWpm,
    paceMaxWpm: target.maxWpm,
  };
  if (store) {
    try {
      store.setItem(key, JSON.stringify(normalized));
    } catch {
      // Ignore quota failures
    }
  }
  return normalized;
}

/**
 * Resets per-student voice feedback preferences back to defaults.
 * @param {string} [studentKey='default']
 * @param {Storage | null} [storage]
 */
export function resetVoiceFeedbackPreferences(studentKey = "default", storage = null) {
  const store = resolveStorage(storage);
  const key = `${PREFS_STORAGE_PREFIX}${String(studentKey || "default").trim() || "default"}`;
  if (store) {
    try {
      store.removeItem(key);
    } catch {
      // Ignore storage errors
    }
  }
  return {
    customFillers: [],
    paceMinWpm: DEFAULT_PACE_MIN_WPM,
    paceMaxWpm: DEFAULT_PACE_MAX_WPM,
  };
}

/**
 * Records aggregate numeric session pace/filler progress locally (zero transcripts/audio).
 * @param {{ sessionId?: string, wpm: number, fillerCount: number, paceTargetMin?: number, paceTargetMax?: number }} entry
 * @param {string} [studentKey='default']
 * @param {Storage | null} [storage]
 */
export function recordLocalSessionSpeechProgress(entry, studentKey = "default", storage = null) {
  const store = resolveStorage(storage);
  const key = `${PROGRESS_STORAGE_PREFIX}${String(studentKey || "default").trim() || "default"}`;
  const target = normalizePaceTargetRange(entry?.paceTargetMin, entry?.paceTargetMax);
  const wpm = Math.max(0, Math.round(Number(entry?.wpm) || 0));
  const fillerCount = Math.max(0, Math.round(Number(entry?.fillerCount) || 0));
  const withinTarget = wpm > 0 && wpm >= target.minWpm && wpm <= target.maxWpm;

  const existing = getLocalSessionSpeechProgress(studentKey, store).entries;
  const item = {
    sessionId: String(entry?.sessionId || `sess-${existing.length + 1}`),
    recordedAt: String(entry?.recordedAt || new Date().toISOString()),
    wpm,
    fillerCount,
    paceTargetMin: target.minWpm,
    paceTargetMax: target.maxWpm,
    paceTargetLabel: target.label,
    withinTarget,
  };
  const updated = existing
    .filter((x) => x.sessionId !== item.sessionId)
    .concat(item)
    .slice(-20);

  if (store) {
    try {
      store.setItem(key, JSON.stringify(updated));
    } catch {
      // Ignore storage errors
    }
  }
  return getLocalSessionSpeechProgress(studentKey, store);
}

/**
 * Reads local multi-session pace target progress for a student.
 * @param {string} [studentKey='default']
 * @param {Storage | null} [storage]
 */
export function getLocalSessionSpeechProgress(studentKey = "default", storage = null) {
  const store = resolveStorage(storage);
  const key = `${PROGRESS_STORAGE_PREFIX}${String(studentKey || "default").trim() || "default"}`;
  let entries = [];
  if (store) {
    try {
      const raw = store.getItem(key);
      const parsed = raw ? JSON.parse(raw) : [];
      if (Array.isArray(parsed)) entries = parsed;
    } catch {
      entries = [];
    }
  }
  const totalSessions = entries.length;
  const inTargetCount = entries.filter((e) => Boolean(e.withinTarget)).length;
  const hitRatePct = totalSessions > 0 ? Math.round((inTargetCount / totalSessions) * 100) : 0;
  return {
    entries,
    totalSessions,
    inTargetCount,
    hitRatePct,
  };
}

/**
 * Formats non-zero filler word counts into a concise label such as
 * "um (2), you know (1)".
 * @param {Record<string, number>} fillerBreakdown
 * @returns {string}
 */
export function formatFillerBreakdown(fillerBreakdown) {
  if (!fillerBreakdown || typeof fillerBreakdown !== "object") {
    return "Clean speech";
  }
  const entries = Object.entries(fillerBreakdown)
    .filter(([, count]) => count > 0)
    .sort((a, b) => b[1] - a[1]);
  if (entries.length === 0) {
    return "Clean speech";
  }
  return entries.map(([word, count]) => `${word} (${count})`).join(", ");
}

/**
 * Analyzes a browser-captured speech transcript purely locally for filler words
 * (built-in + custom student list) and speaking pace relative to target WPM range.
 * @param {string} transcript
 * @param {number} [durationSeconds=0]
 * @param {number} [extraLongPauses=0]
 * @param {{ customFillers?: string | string[], paceTarget?: { minWpm?: number, maxWpm?: number } }} [options]
 */
export function analyzeTranscriptDelivery(
  transcript,
  durationSeconds = 0,
  extraLongPauses = 0,
  options = {}
) {
  const cleanText = typeof transcript === "string" ? transcript.trim() : "";
  const words = cleanText ? cleanText.split(/\s+/).filter(Boolean) : [];
  const wordCount = words.length;

  let wpm = 0;
  if (durationSeconds > 0 && wordCount > 0) {
    wpm = Math.round(wordCount / (durationSeconds / 60.0));
  }

  const customList = normalizeCustomFillers(options?.customFillers);
  const customSet = new Set(customList);
  const combinedFillers = [...COMMON_FILLER_WORDS];
  for (const cf of customList) {
    if (!combinedFillers.includes(cf)) {
      combinedFillers.push(cf);
    }
  }

  const lower = ` ${cleanText.toLowerCase()} `;
  const fillerBreakdown = {};
  const customFillerBreakdown = {};
  let fillerCount = 0;
  let customFillerCount = 0;

  for (const filler of combinedFillers) {
    const pattern = new RegExp(`(?<![a-z0-9])${escapeRegExp(filler)}(?![a-z0-9])`, "g");
    const matches = lower.match(pattern);
    if (matches && matches.length > 0) {
      fillerBreakdown[filler] = matches.length;
      fillerCount += matches.length;
      if (customSet.has(filler)) {
        customFillerBreakdown[filler] = matches.length;
        customFillerCount += matches.length;
      }
    }
  }

  const textPauseMatches =
    cleanText.match(/(\.{3,}|\[pause\]|\(pause\)|\(silence\)|\s-\s|--)/gi) || [];
  const longPauseCount = Math.max(0, Number(extraLongPauses) || 0) + textPauseMatches.length;

  const paceTarget = normalizePaceTargetRange(
    options?.paceTarget?.minWpm,
    options?.paceTarget?.maxWpm
  );

  let paceLabel = "Natural Pacing";
  let paceStatus = "No Speech";
  let withinPaceTarget = false;
  if (wpm > 0) {
    if (wpm > paceTarget.maxWpm) {
      paceLabel = "Slightly Fast";
      paceStatus = "Above Target";
    } else if (wpm < paceTarget.minWpm && durationSeconds >= 4) {
      paceLabel = "Measured / Slow";
      paceStatus = "Below Target";
    } else {
      paceLabel = "Natural Pacing";
      paceStatus = "On Target";
      withinPaceTarget = true;
    }
  }

  const tips = [];
  if (wordCount < 4) {
    tips.push(
      `Speak naturally to see your speaking pace against your ${paceTarget.label} goal, filler words, and delivery tips.`
    );
  } else {
    if (wpm > paceTarget.maxWpm) {
      tips.push(
        `Speaking briskly (${wpm} WPM, target ${paceTarget.label}) — try taking a calm breath between key points so ideas land clearly.`
      );
    } else if (wpm > 0 && wpm < paceTarget.minWpm && durationSeconds >= 4) {
      tips.push(
        `Speaking gently at ${wpm} WPM (target ${paceTarget.label}) — picking up the tempo slightly can boost vocal energy.`
      );
    } else if (wpm >= paceTarget.minWpm && wpm <= paceTarget.maxWpm) {
      tips.push(
        `Nice steady speaking pace (${wpm} WPM — on target for ${paceTarget.label}).`
      );
    }

    const fillerSummary = formatFillerBreakdown(fillerBreakdown);
    if (fillerCount >= 3) {
      tips.push(
        `Noticed ${fillerCount} filler words (${fillerSummary}) — pausing silently for a beat works well instead.`
      );
    } else if (fillerCount > 0) {
      tips.push(
        `Just ${fillerCount} filler word${fillerCount === 1 ? "" : "s"} (${fillerSummary}) — nice overall clarity.`
      );
    } else {
      tips.push("Clear articulation with no filler words spotted so far.");
    }

    if (longPauseCount >= 2) {
      tips.push(
        `Noticed ${longPauseCount} longer pauses — a brief phrase like "Let me walk through how..." keeps flow smooth.`
      );
    }
  }

  return {
    wordCount,
    wpm,
    fillerCount,
    fillerBreakdown,
    fillerSummary: formatFillerBreakdown(fillerBreakdown),
    customFillerCount,
    customFillerBreakdown,
    longPauseCount,
    paceLabel,
    paceStatus,
    withinPaceTarget,
    paceTarget,
    paceTargetLabel: paceTarget.label,
    gentleSuggestion: tips[0] || "",
    tips,
    processedLocally: true,
  };
}
