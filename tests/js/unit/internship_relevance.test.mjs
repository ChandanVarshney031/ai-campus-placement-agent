import { describe, it, expect, beforeEach, vi, afterEach } from "vitest";
import {
  initInternshipMatchDashboard,
  initSaveRoadmapButton,
} from "../../../static/js/modules/internship_relevance.js";

function flushPromises() {
  return new Promise((resolve) => setTimeout(resolve, 0));
}

describe("internship_relevance frontend module", () => {
  beforeEach(() => {
    document.body.innerHTML = "";
    const meta = document.createElement("meta");
    meta.name = "csrf-token";
    meta.content = "csrf-xyz";
    document.head.innerHTML = "";
    document.head.appendChild(meta);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders listings with relevance scores, keeps low-score Apply enabled, escapes text, and compares", async () => {
    document.body.innerHTML = `
      <select id="irAnalysisSelect"><option value="an_1">v1</option></select>
      <input id="irRoleInput" value="Backend Developer" />
      <input id="irSkillsInput" value="Python, Flask" />
      <select id="irLocationFilter"><option value="all">All</option></select>
      <select id="irRoleFilter"><option value="all">All</option></select>
      <select id="irSortSelect"><option value="relevance">Relevance</option></select>
      <button id="irApplyProfileBtn" type="button">Update</button>
      <button id="irCompareBtn" type="button" disabled>Compare Selected (0)</button>
      <section id="irComparePanel" class="d-none"><div id="irCompareTableWrap"></div></section>
      <span id="irTotalCount"></span>
      <div id="irListingsGrid"></div>
    `;

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          ok: true,
          internships: [
            {
              id: "i1",
              title: "Python Intern",
              company: "<img src=x>Acme",
              location: "Bengaluru",
              relevance_score: 82,
              required_skills: ["Python", "Flask"],
              matched_count: 2,
              missing_required_count: 0,
              missing_preferred_count: 1,
              eligibility_warnings: [],
              apply_url: "https://example.com/1",
            },
            {
              id: "i2",
              title: "React Intern",
              company: "Beta",
              location: "Remote",
              relevance_score: 25,
              required_skills: ["React", "TypeScript"],
              matched_count: 0,
              missing_required_count: 2,
              missing_preferred_count: 0,
              eligibility_warnings: ["2 mandatory required skill(s) missing."],
              apply_url: "https://example.com/2",
            },
          ],
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          ok: true,
          comparisons: [
            {
              internship: { title: "Python Intern", company: "Acme", deadline: "Open" },
              relevance_score: 82,
              matched_skills: [{ skill: "Python" }],
              missing_required_skills: [],
              missing_preferred_skills: [{ skill: "Docker" }],
              important_requirements: { warnings: [] },
            },
            {
              internship: { title: "React Intern", company: "Beta", deadline: "Open" },
              relevance_score: 25,
              matched_skills: [],
              missing_required_skills: [{ skill: "React" }],
              missing_preferred_skills: [],
              important_requirements: { warnings: ["Missing React"] },
            },
          ],
        }),
      });
    vi.stubGlobal("fetch", fetchMock);

    initInternshipMatchDashboard();
    await flushPromises();
    await flushPromises();

    const grid = document.getElementById("irListingsGrid");
    expect(grid.querySelector("img")).toBeNull();
    expect(grid.textContent).toContain("<img src=x>Acme");
    expect(grid.textContent).toContain("Relevance: 82/100");
    expect(grid.textContent).toContain("Relevance: 25/100");

    // Low-score internship still has an active Apply Now link
    const applyLinks = Array.from(grid.querySelectorAll("a")).filter((a) => a.textContent === "Apply Now");
    expect(applyLinks.length).toBe(2);

    // Select both for comparison
    const cbs = grid.querySelectorAll('input[type="checkbox"]');
    cbs[0].checked = true;
    cbs[0].dispatchEvent(new Event("change"));
    cbs[1].checked = true;
    cbs[1].dispatchEvent(new Event("change"));

    const cmpBtn = document.getElementById("irCompareBtn");
    expect(cmpBtn.disabled).toBe(false);
    cmpBtn.click();
    await flushPromises();
    await flushPromises();

    expect(document.getElementById("irComparePanel").classList.contains("d-none")).toBe(false);
    expect(document.getElementById("irCompareTableWrap").textContent).toContain("82/100");
    expect(document.getElementById("irCompareTableWrap").textContent).toContain("25/100");
  });

  it("saves improvement tasks to roadmap when analysis_id is provided", async () => {
    document.body.innerHTML = `
      <button type="button" id="irSaveRoadmapBtn"
        data-internship-id="i1"
        data-analysis-id="an_1"
        data-tasks='["Week 1: Learn Docker"]'>Save</button>
      <p id="irSaveRoadmapStatus"></p>
    `;
    const fetchMock = vi.fn().mockResolvedValueOnce({
      ok: true,
      json: async () => ({ ok: true, saved_count: 1 }),
    });
    vi.stubGlobal("fetch", fetchMock);

    initSaveRoadmapButton();
    document.getElementById("irSaveRoadmapBtn").click();
    await flushPromises();
    await flushPromises();

    expect(document.getElementById("irSaveRoadmapStatus").textContent).toContain("Saved 1 task(s)");
  });
});
