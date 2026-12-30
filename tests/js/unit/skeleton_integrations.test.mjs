import { describe, it, expect, beforeEach, vi, afterEach } from "vitest";
import {
  initRoleSkillGapSelector,
  initRoleBasedPrep,
  initJobRecommendations,
} from "../../../static/js/modules/dashboard.js";
import { initCompanyExplorer } from "../../../static/js/modules/tracker.js";

function createDeferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function flushPromises() {
  return new Promise((resolve) => setTimeout(resolve, 0));
}

describe("SkeletonLoader module integrations", () => {
  beforeEach(() => {
    document.body.innerHTML = "";
    window.history.replaceState({}, "", "/dashboard/test-analysis-1");
    window.bootstrap = {
      Modal: class {
        show() {}
      },
    };
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows job-listing skeleton, distinguishes empty vs error, and retries", async () => {
    document.body.innerHTML = `
      <div id="jobRecommendationsCard" data-analysis-id="a1"></div>
      <select id="jobLocationFilter"><option value="all">All</option></select>
      <select id="jobRoleTypeFilter"><option value="all">All</option></select>
      <select id="jobExperienceFilter"><option value="all">All</option></select>
      <input id="jobSearchInput" value="" />
      <span id="jobMatchedCount">0</span>
      <div id="jobRecommendationsEmptyState" class="d-none"></div>
      <ul id="jobBroadenSuggestionsList"></ul>
      <div id="jobRecommendationsList"></div>
    `;

    const first = createDeferred();
    const fetchMock = vi
      .fn()
      .mockReturnValueOnce(first.promise)
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ success: true, jobs: [], suggestions_to_broaden: [] }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          success: true,
          jobs: [{ id: "j1", title: "SWE Intern", company: "Acme", match_percentage: 85 }],
        }),
      });
    vi.stubGlobal("fetch", fetchMock);

    initJobRecommendations();

    const list = document.getElementById("jobRecommendationsList");
    const emptyState = document.getElementById("jobRecommendationsEmptyState");
    expect(list.getAttribute("aria-busy")).toBeNull();

    // Trigger filter change -> async fetch displays job-listing skeleton
    document.getElementById("jobLocationFilter").dispatchEvent(new Event("change"));
    expect(list.getAttribute("aria-busy")).toBe("true");
    expect(list.getAttribute("data-skeleton-type")).toBe("job-listing");
    expect(emptyState.classList.contains("d-none")).toBe(true);

    // Reject first request -> error state with retry (NOT empty state)
    first.reject(new Error("Network down"));
    await flushPromises();
    await flushPromises();

    expect(list.getAttribute("aria-busy")).toBeNull();
    expect(emptyState.classList.contains("d-none")).toBe(true);
    const retryBtn = list.querySelector("[data-skeleton-retry]");
    expect(retryBtn).not.toBeNull();

    // Retry returns 0 jobs -> empty state shown, no error alert
    retryBtn.click();
    await flushPromises();
    await flushPromises();

    expect(list.querySelector('[role="alert"]')).toBeNull();
    expect(emptyState.classList.contains("d-none")).toBe(false);

    // Subsequent filter change returns real job card
    document.getElementById("jobLocationFilter").dispatchEvent(new Event("change"));
    await flushPromises();
    await flushPromises();

    expect(emptyState.classList.contains("d-none")).toBe(true);
    expect(list.textContent).toContain("SWE Intern");
    expect(list.getAttribute("aria-busy")).toBeNull();
  });

  it("shows skill-gap table skeleton and ignores stale role-switch responses", async () => {
    document.body.innerHTML = `
      <div id="dashboardContainer" data-analysis-id="a1"></div>
      <select id="roleGapSelector">
        <option value="swe">SWE</option>
        <option value="ml">ML</option>
      </select>
      <span id="roleMatchScore">50%</span>
      <span id="roleReadinessBadge"></span>
      <span id="roleMatchedRatio"></span>
      <span id="roleBenchmarkDesc"></span>
      <span id="roleMatchedSkillsCount"></span>
      <div id="roleMatchedSkillsList"></div>
      <span id="skillFilterCount"></span>
      <table id="skillGapTable"><tbody><tr><td>Existing</td></tr></tbody></table>
    `;

    const first = createDeferred();
    const second = createDeferred();
    const fetchMock = vi.fn().mockImplementation((url) => {
      if (url.includes("role=swe")) return first.promise;
      return second.promise;
    });
    vi.stubGlobal("fetch", fetchMock);

    initRoleSkillGapSelector();
    const select = document.getElementById("roleGapSelector");
    const tbody = document.querySelector("#skillGapTable tbody");

    select.value = "swe";
    select.dispatchEvent(new Event("change"));
    expect(tbody.getAttribute("aria-busy")).toBe("true");
    expect(tbody.querySelectorAll("tr.skeleton-table-row").length).toBe(4);

    // Rapid switch cancels first request
    select.value = "ml";
    select.dispatchEvent(new Event("change"));
    expect(fetchMock.mock.calls[0][1].signal.aborted).toBe(true);

    // Resolve second (newer) first
    second.resolve({
      ok: true,
      json: async () => ({
        success: true,
        match_percentage: 82,
        readiness_verdict: "Ready",
        matched_skills: [{ skill: "PyTorch", type: "Required" }],
        missing_skills: [],
        total_required: 1,
        total_nice_to_have: 0,
      }),
    });
    await flushPromises();
    await flushPromises();

    // Now resolve stale first response -> must NOT overwrite 82%
    first.resolve({
      ok: true,
      json: async () => ({
        success: true,
        match_percentage: 12,
        readiness_verdict: "Stale",
        matched_skills: [],
        missing_skills: [],
      }),
    });
    await flushPromises();
    await flushPromises();

    expect(document.getElementById("roleMatchScore").textContent).toBe("82%");
    expect(tbody.getAttribute("aria-busy")).toBeNull();
  });

  it("shows skill-gap skeleton for role-based prep and recovers on retry", async () => {
    document.body.innerHTML = `
      <div id="dashboardContainer" data-analysis-id="a1"></div>
      <div id="roleBasedPrepSection">
        <button type="button" class="dashboard-role-btn" data-role="Data Analyst">Data Analyst</button>
        <div id="rolePrepLoadingSpinner" class="d-none"></div>
        <div id="rolePrepMainContentArea">
          <span id="dashRoleBadge"></span>
          <span id="dashRoleTagline"></span>
          <span id="dashRoleTitleDisplay"></span>
          <span id="dashRoleGuidanceText"></span>
          <span id="dashAlignmentScoreText"></span>
          <div id="dashAlignmentProgressBar"></div>
          <div id="dashLeveragedSkillsContainer"></div>
          <div id="dashBridgedGapsContainer"></div>
        </div>
      </div>
    `;

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: false, status: 500 })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          success: true,
          role_title: "Data Analyst",
          color_class: "primary",
          icon: "fa-solid fa-chart-pie",
          tagline: "SQL and BI",
          personalized_guidance: "Focus on SQL joins.",
          alignment_score: 76,
          leveraged_skills: ["SQL"],
          bridged_skill_gaps: ["Power BI"],
        }),
      });
    vi.stubGlobal("fetch", fetchMock);

    initRoleBasedPrep();
    const btn = document.querySelector(".dashboard-role-btn");
    const spinner = document.getElementById("rolePrepLoadingSpinner");
    const main = document.getElementById("rolePrepMainContentArea");

    btn.click();
    await flushPromises();
    await flushPromises();

    expect(spinner.classList.contains("d-none")).toBe(false);
    expect(main.classList.contains("d-none")).toBe(true);
    const retryBtn = spinner.querySelector("[data-skeleton-retry]");
    expect(retryBtn).not.toBeNull();

    retryBtn.click();
    await flushPromises();
    await flushPromises();

    expect(spinner.classList.contains("d-none")).toBe(true);
    expect(main.classList.contains("d-none")).toBe(false);
    const scoreEl = document.getElementById("dashAlignmentScoreText");
    expect(scoreEl.textContent || scoreEl.innerText).toBe("76%");
  });

  it("shows profile skeleton and safe empty state in company explorer modal", async () => {
    document.body.innerHTML = `
      <select id="companySelect"><option value="<img src=x>Acme">Acme</option></select>
      <button type="button" id="btnExploreCompany">Explore</button>
      <div id="companyModal"><div id="companyModalBody"></div></div>
    `;

    const deferred = createDeferred();
    vi.stubGlobal("fetch", vi.fn().mockReturnValueOnce(deferred.promise));

    initCompanyExplorer();
    document.getElementById("btnExploreCompany").click();

    const modalBody = document.getElementById("companyModalBody");
    expect(modalBody.getAttribute("aria-busy")).toBe("true");
    expect(modalBody.getAttribute("data-skeleton-type")).toBe("profile");

    deferred.resolve({
      ok: true,
      json: async () => ({ success: false }),
    });
    await flushPromises();
    await flushPromises();

    expect(modalBody.getAttribute("aria-busy")).toBeNull();
    expect(modalBody.querySelector("img")).toBeNull();
    expect(modalBody.querySelector("[data-skeleton-empty]")).not.toBeNull();
    expect(modalBody.textContent).toContain("<img src=x>Acme");
  });
});
