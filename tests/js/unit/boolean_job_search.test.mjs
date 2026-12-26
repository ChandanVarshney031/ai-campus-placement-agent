import { describe, expect, it } from "vitest";

import {
  buildBooleanJobSearches,
  parseTermList,
  validateCleanPhrase,
} from "../../../static/js/modules/boolean_job_search.js";

describe("boolean_job_search pure helpers", () => {
  it("builds board-compliant queries for LinkedIn, Indeed, and Google Jobs", () => {
    const res = buildBooleanJobSearches({
      target_role: "Software Engineer",
      skills: "Python, FastAPI, SQL",
      location: "Bengaluru",
      exclusions: "Senior, Staff Engineer",
      skills_mode: "any",
    });

    expect(res.ok).toBe(true);
    expect(res.linkedin.query).toBe(
      '"Software Engineer" AND ("Python" OR "FastAPI" OR "SQL") AND "Bengaluru" NOT ("Senior" OR "Staff Engineer")'
    );
    expect(res.indeed.query).toBe(
      'title:"Software Engineer" ("Python" OR "FastAPI" OR "SQL") "Bengaluru" -Senior -"Staff Engineer"'
    );
    expect(res.google_jobs.query).toBe(
      'intitle:"Software Engineer" ("Python" OR "FastAPI" OR "SQL") "Bengaluru" -Senior -"Staff Engineer"'
    );
    expect(res.indeed.launch_url).toContain("&l=Bengaluru");
    expect(res.google_jobs.launch_url).toContain("ibp=htl;jobs");
  });

  it("rejects empty, punctuation-only, quote-containing, or conflicting inputs", () => {
    expect(buildBooleanJobSearches({ target_role: "" }).ok).toBe(false);
    expect(validateCleanPhrase("???", "Target role").ok).toBe(false);
    expect(validateCleanPhrase('Full "Stack', "Target role").ok).toBe(false);
    expect(parseTermList("Python, python, SQL", "Skills").items).toEqual(["Python", "SQL"]);

    const conflict = buildBooleanJobSearches({
      target_role: "Backend Engineer",
      skills: "Python, Docker",
      exclusions: "docker",
    });
    expect(conflict.ok).toBe(false);
    expect(conflict.error).toContain("conflicts");
  });
});
