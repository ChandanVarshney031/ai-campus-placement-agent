/**
 * Pure Boolean Job Search Generator & Input Validation Helpers (#2705)
 * Zero DOM dependencies — shared by `boolean_job_search_ui.js` and Vitest tests.
 */

/**
 * Validates and normalizes a single search field value.
 * @param {unknown} raw
 * @param {string} fieldName
 * @param {number} [maxLen=120]
 * @returns {{ ok: boolean, value: string, error?: string }}
 */
export function validateCleanPhrase(raw, fieldName, maxLen = 120) {
  const text = String(raw ?? "")
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .join(" ");
  if (!text) {
    return { ok: true, value: "" };
  }
  if (text.length > maxLen) {
    return {
      ok: false,
      value: "",
      error: `${fieldName} must be ${maxLen} characters or fewer.`,
    };
  }
  if (text.includes('"')) {
    return {
      ok: false,
      value: "",
      error: `${fieldName} should not contain quotation marks; quotes are added automatically.`,
    };
  }
  if (!/[A-Za-z0-9]/.test(text)) {
    return {
      ok: false,
      value: "",
      error: `${fieldName} must include letters or numbers.`,
    };
  }
  return { ok: true, value: text };
}

/**
 * Parses comma/newline/semicolon-separated terms cleanly with deduplication.
 * @param {unknown} raw
 * @param {string} fieldName
 * @param {number} [maxItems=15]
 * @param {number} [maxItemLen=60]
 * @returns {{ ok: boolean, items: string[], error?: string }}
 */
export function parseTermList(raw, fieldName, maxItems = 15, maxItemLen = 60) {
  if (raw === null || raw === undefined || raw === "") {
    return { ok: true, items: [] };
  }
  let candidates = [];
  if (Array.isArray(raw)) {
    candidates = raw.map((x) => String(x ?? ""));
  } else if (typeof raw === "string") {
    candidates = raw.split(/[,\n;]+/);
  } else {
    return { ok: false, items: [], error: `${fieldName} must be text or a list of terms.` };
  }

  const cleaned = [];
  const seen = new Set();
  for (const part of candidates) {
    const trimmed = part.trim();
    if (!trimmed) {
      continue;
    }
    const check = validateCleanPhrase(trimmed, fieldName, maxItemLen);
    if (!check.ok) {
      return { ok: false, items: [], error: check.error };
    }
    const low = check.value.toLowerCase();
    if (!seen.has(low)) {
      seen.add(low);
      cleaned.push(check.value);
    }
  }

  if (cleaned.length > maxItems) {
    return {
      ok: false,
      items: [],
      error: `${fieldName} supports at most ${maxItems} terms at once.`,
    };
  }
  return { ok: true, items: cleaned };
}

function quoteTerm(term) {
  return `"${term}"`;
}

function formatMinusExclusions(exclusions) {
  return exclusions.map((t) => (t.includes(" ") ? `-"${t}"` : `-${t}`)).join(" ");
}

/**
 * Builds documented Boolean job search queries for LinkedIn, Indeed, and Google Jobs.
 * @param {Record<string, unknown>} input
 * @returns {{ ok: boolean, error?: string, linkedin?: object, indeed?: object, google_jobs?: object }}
 */
export function buildBooleanJobSearches(input) {
  const data = input && typeof input === "object" ? input : {};
  const roleRes = validateCleanPhrase(data.target_role, "Target role", 100);
  if (!roleRes.ok) {
    return { ok: false, error: roleRes.error };
  }
  if (!roleRes.value) {
    return {
      ok: false,
      error: "Target role is required (for example, 'Software Engineer').",
    };
  }

  const skillsRes = parseTermList(data.skills, "Skills", 15, 60);
  if (!skillsRes.ok) {
    return { ok: false, error: skillsRes.error };
  }

  const locRes = validateCleanPhrase(data.location, "Location", 80);
  if (!locRes.ok) {
    return { ok: false, error: locRes.error };
  }

  const exclRes = parseTermList(data.exclusions, "Excluded terms", 15, 60);
  if (!exclRes.ok) {
    return { ok: false, error: exclRes.error };
  }

  const skillsMode = String(data.skills_mode || "any")
    .trim()
    .toLowerCase();
  if (skillsMode !== "any" && skillsMode !== "all") {
    return { ok: false, error: "Skills matching mode must be 'any' or 'all'." };
  }

  const includedLower = new Set([
    roleRes.value.toLowerCase(),
    ...skillsRes.items.map((s) => s.toLowerCase()),
  ]);
  for (const ex of exclRes.items) {
    if (includedLower.has(ex.toLowerCase())) {
      return {
        ok: false,
        error: `Excluded term '${ex}' conflicts with your target role or included skills.`,
      };
    }
  }

  const targetRole = roleRes.value;
  const skills = skillsRes.items;
  const location = locRes.value;
  const exclusions = exclRes.items;
  const skillJoiner = skillsMode === "any" ? " OR " : " AND ";

  const skillGroup =
    skills.length === 1
      ? quoteTerm(skills[0])
      : skills.length > 1
        ? `(${skills.map(quoteTerm).join(skillJoiner)})`
        : "";

  // 1. LinkedIn (uppercase AND / OR / NOT)
  const liParts = [quoteTerm(targetRole)];
  if (skillGroup) liParts.push(skillGroup);
  if (location) liParts.push(quoteTerm(location));
  let linkedinQuery = liParts.join(" AND ");
  if (exclusions.length === 1) {
    linkedinQuery += ` NOT ${quoteTerm(exclusions[0])}`;
  } else if (exclusions.length > 1) {
    linkedinQuery += ` NOT (${exclusions.map(quoteTerm).join(" OR ")})`;
  }
  const liUrl =
    `https://www.linkedin.com/jobs/search/?keywords=${encodeURIComponent(linkedinQuery)}` +
    (location ? `&location=${encodeURIComponent(location)}` : "");

  // 2. Indeed (title:"...", uppercase OR, -term, &l=location)
  const minusPart = formatMinusExclusions(exclusions);
  const indParts = [`title:${quoteTerm(targetRole)}`];
  if (skillGroup) indParts.push(skillGroup);
  if (location) indParts.push(quoteTerm(location));
  if (minusPart) indParts.push(minusPart);
  const indeedQuery = indParts.join(" ");
  const indeedUrl =
    `https://www.indeed.com/jobs?q=${encodeURIComponent(indeedQuery)}` +
    (location ? `&l=${encodeURIComponent(location)}` : "");

  // 3. Google Jobs (intitle:"...", uppercase OR, -term, ibp=htl;jobs)
  const gParts = [`intitle:${quoteTerm(targetRole)}`];
  if (skillGroup) gParts.push(skillGroup);
  if (location) gParts.push(quoteTerm(location));
  if (minusPart) gParts.push(minusPart);
  const googleJobsQuery = gParts.join(" ");
  const gSearchText = `${googleJobsQuery} jobs${location ? ` in ${location}` : ""}`;
  const googleUrl = `https://www.google.com/search?q=${encodeURIComponent(gSearchText)}&ibp=htl;jobs`;

  return {
    ok: true,
    linkedin: { query: linkedinQuery, launch_url: liUrl },
    indeed: { query: indeedQuery, location_filter: location, launch_url: indeedUrl },
    google_jobs: { query: googleJobsQuery, launch_url: googleUrl },
  };
}
