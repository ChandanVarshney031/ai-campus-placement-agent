import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  buildDimensionChartData,
  buildLineChartSeries,
  destroyAllCharts,
  formatDelta,
  formatScore,
  initPlacementProgress,
  readLocalRoadmapTasks,
  renderDashboard,
} from "../../../static/js/modules/placement-progress.js";

function buildDomSkeleton() {
  document.body.innerHTML = `
    <div id="placementProgressApp" data-api-overview="/api/v1/placement-progress/overview" data-api-roadmap-sync="/api/v1/placement-progress/roadmap/sync" data-initial-range="all" data-initial-week="last_7_days" data-initial-category="all">
      <select id="ppDateRangeSelect"><option value="all">All</option><option value="7d">7d</option></select>
      <button id="ppRefreshBtn" type="button"></button>
      <button id="ppRetryBtn" type="button"></button>
      <div id="ppDemoBanner" class="d-none"><span id="ppDemoBannerText"></span></div>
      <div id="ppErrorBanner" class="d-none"><span id="ppErrorMessage"></span></div>
      <div id="ppLoadingState"></div>
      <div id="ppContent" class="d-none">
        <span id="ppStatusLabel"></span>
        <span id="ppStatReadiness"></span><span id="ppStatReadinessSub"></span>
        <span id="ppStatActivities"></span><span id="ppStatLastActive"></span>
        <span id="ppStatResumes"></span><span id="ppStatLatestAts"></span>
        <span id="ppStatInterviews"></span>
        <span id="ppStatCodingSolved"></span><span id="ppStatCodingSub"></span>
        <span id="ppStatStreak"></span><span id="ppStatActiveDays"></span>
        <p id="ppDisclaimerText"></p>
        <div id="ppDimensionList"></div>
        <div id="ppOverviewChartWrap"><canvas id="ppOverviewChart"></canvas></div>
        <div id="ppOverviewEmpty" class="d-none"></div>

        <span id="ppWeeklyWindowLabel"></span>
        <button class="pp-week-btn" data-week="last_7_days"></button>
        <button class="pp-week-btn" data-week="current_week"></button>
        <span id="ppWeeklyTotal"></span><span id="ppWeeklyDelta"></span>
        <span id="ppWeeklyConsistency"></span><span id="ppWeeklyActiveDays"></span>
        <span id="ppWeeklyTopDay"></span><span id="ppWeeklyTopDaySub"></span>
        <span id="ppWeeklyMix"></span>
        <div id="ppWeeklyChartWrap"><canvas id="ppWeeklyChart"></canvas></div>
        <div id="ppWeeklyEmpty" class="d-none"></div>

        <span id="ppResumeTotal"></span><span id="ppResumeLatest"></span><span id="ppResumeDelta"></span>
        <div id="ppResumeChartWrap"><canvas id="ppResumeChart"></canvas></div>
        <div id="ppResumeEmpty" class="d-none"></div>
        <table><tbody id="ppResumeTableBody"></tbody></table>

        <span id="ppIntCompleted"></span><span id="ppIntAverage"></span><span id="ppIntLatest"></span><span id="ppIntHighest"></span>
        <div id="ppInterviewChartWrap"><canvas id="ppInterviewChart"></canvas></div>
        <div id="ppInterviewEmpty" class="d-none"></div>
        <table><tbody id="ppInterviewTableBody"></tbody></table>

        <span id="ppCodeAttempts"></span><span id="ppCodeSolved"></span><span id="ppCodeRate"></span>
        <p id="ppCodeStatusNote" class="d-none"></p>
        <p id="ppCodeDiffNote"></p>
        <div id="ppCodingChartWrap"><canvas id="ppCodingChart"></canvas></div>
        <div id="ppCodingEmpty" class="d-none"></div>
        <table><tbody id="ppCodingTableBody"></tbody></table>

        <span id="ppAptAttempts"></span><span id="ppAptAverage"></span><span id="ppAptLatest"></span><span id="ppAptHighest"></span>
        <div id="ppAptWeakTopics"></div>
        <div id="ppAptEmpty" class="d-none"></div>
        <table><tbody id="ppAptTableBody"></tbody></table>

        <span id="ppRoadmapSubtitle"></span>
        <button id="ppSyncRoadmapBtn" class="d-none"></button>
        <a id="ppOpenRoadmapLink"></a>
        <div id="ppRoadmapSyncMsg" class="d-none"></div>
        <span id="ppRmTotal"></span><span id="ppRmDone"></span><span id="ppRmPending"></span><span id="ppRmPct"></span>
        <div id="ppRmProgressBar"></div>
        <p id="ppRoadmapNote"></p>
        <div id="ppRmWeekList"></div>
        <div id="ppRmOutstanding"></div>

        <div id="ppInsightsList"></div>
        <div id="ppTimelineFilters"></div>
        <div id="ppTimelineList"></div>
        <div id="ppTimelineEmpty" class="d-none"></div>
      </div>
    </div>
  `;
}

function makeSamplePayload(overrides = {}) {
  return {
    success: true,
    is_demo: false,
    date_range: "all",
    week_period: "last_7_days",
    timezone: "UTC",
    overall: {
      readiness_score: 78.5,
      has_sufficient_data: true,
      dimensions_available: 3,
      total_dimensions: 4,
      status_label: "Partial (3 of 4 dimensions)",
      total_activities: 9,
      completed_mock_interviews: 2,
      resume_analyses_completed: 2,
      coding_problems_solved: 2,
      disclaimer: "Indicative weighted summary only.",
      dimensions: [
        { key: "resume", label: "Resume Readiness", base_weight: 0.25, normalized_weight: 0.31, score: 82, available: true },
        { key: "interviews", label: "Interview Readiness", base_weight: 0.25, normalized_weight: 0.31, score: 75, available: true },
        { key: "aptitude", label: "Aptitude Readiness", base_weight: 0.2, normalized_weight: 0.0, score: null, available: false },
      ],
    },
    resume: {
      total_analyses: 2,
      latest_ats_score: 82,
      ats_score_delta: 12,
      history: [
        { date: "2026-12-20", company_name: "Acme", target_role: "SDE", ats_score: 70, delta_from_previous: null },
        { date: "2026-12-28", company_name: "<script>alert(1)</script>", target_role: "SDE", ats_score: 82, delta_from_previous: 12 },
      ],
    },
    interviews: {
      completed_sessions: 2,
      average_score: 75,
      latest_score: 80,
      highest_score: 80,
      history: [
        { date: "2026-12-25", company_name: "Acme", completed: true, score: 70 },
        { date: "2026-12-29", company_name: "Beta", completed: true, score: 80 },
      ],
    },
    coding: {
      total_attempts: 3,
      solved_count: 2,
      success_rate: 66.7,
      has_reliable_solved_status: true,
      difficulty_breakdown: {
        Easy: { attempted: 1, solved: 1 },
        Medium: { attempted: 1, solved: 1 },
        Hard: { attempted: 0, solved: 0 },
        Unspecified: { attempted: 0, solved: 0 },
      },
      difficulty_note: "Matched from catalog.",
      history: [{ question_title: "Two Sum", difficulty: "Easy", language: "python", passed: true }],
    },
    aptitude: {
      total_attempts: 0,
      average_score: null,
      latest_score: null,
      highest_score: null,
      weak_topics: [],
      history: [],
    },
    roadmap: {
      analysis_id: "rm-1",
      company_name: "Acme",
      target_role: "SDE",
      total_tasks: 4,
      completed_tasks: 1,
      pending_tasks: 3,
      completion_percentage: 25,
      sync_note: "Synced across devices.",
      week_breakdown: [{ week: "Week 1", completed_tasks: 1, total_tasks: 4, completion_percentage: 25 }],
      outstanding_tasks: [{ week: "Week 1", title: "Review hash maps" }],
    },
    weekly: {
      period: "last_7_days",
      timezone: "UTC",
      start_date: "2026-12-24",
      end_date: "2026-12-30",
      total_activities: 4,
      previous_week_total: 2,
      change_percentage: 100,
      consistency_percentage: 42.9,
      active_days_count: 3,
      most_active_day: { date: "2026-12-29", label: "Tue 29 Dec", count: 2 },
      breakdown: { resume_analyses: 1, completed_interviews: 1, coding_submissions: 2, aptitude_attempts: 0 },
      daily_breakdown: [
        { date: "2026-12-29", label: "Tue 29 Dec", resume_analyses: 1, completed_interviews: 0, coding_submissions: 1, aptitude_attempts: 0 },
      ],
    },
    streak: { current_streak: 2, longest_streak: 4, total_active_days: 5, last_activity_date: "2026-12-29" },
    insights: [{ id: "ri", severity: "positive", title: "ATS up +12", message: "Improved since last run.", source: "analyses" }],
    recent_activities: [
      { category: "resume_revisions", category_label: "Resume", title: "<b>Unsafe</b>", description: "Done", display_date: "2026-12-28" },
    ],
    timeline_categories: [{ key: "all", label: "All" }, { key: "resume_revisions", label: "Resume" }],
    ...overrides,
  };
}

describe("placement-progress pure helpers", () => {
  it("never coerces null/missing scores into 0", () => {
    expect(formatScore(null, "%")).toBe("—");
    expect(formatScore(undefined, "/100")).toBe("—");
    expect(formatScore(NaN, "%")).toBe("—");
    expect(formatScore(0, "%")).toBe("0%");
    expect(formatScore(82.45, "%")).toBe("82.5%");
    expect(formatDelta(5)).toBe("+5");
    expect(formatDelta(-3.5, "%")).toBe("-3.5%");
    expect(formatDelta(null)).toBeNull();
  });

  it("builds chart series preserving null gaps and excluding unavailable dimensions", () => {
    const line = buildLineChartSeries([
      { date: "d1", ats_score: 70 },
      { date: "d2", ats_score: null },
      { date: "d3", ats_score: 85 },
    ], "ats_score");
    expect(line.labels).toEqual(["d1", "d2", "d3"]);
    expect(line.values).toEqual([70, null, 85]);

    const dims = buildDimensionChartData([
      { key: "resume", label: "Resume (ATS)", available: true, score: 80 },
      { key: "aptitude", label: "Aptitude (Avg)", available: false, score: null },
    ]);
    expect(dims.labels).toEqual(["Resume"]);
    expect(dims.values).toEqual([80]);
  });

  it("reads localStorage roadmap tasks safely", () => {
    localStorage.setItem("roadmap_tasks_a1", JSON.stringify(["Week_1_top_1"]));
    expect(readLocalRoadmapTasks("a1")).toEqual(["Week_1_top_1"]);
    localStorage.setItem("roadmap_tasks_bad", "{not-json");
    expect(readLocalRoadmapTasks("bad")).toEqual([]);
  });
});

describe("placement-progress dashboard rendering", () => {
  let destroyed;

  beforeEach(() => {
    destroyed = 0;
    buildDomSkeleton();
    localStorage.clear();
    HTMLCanvasElement.prototype.getContext = vi.fn(() => ({}));
    window.Chart = vi.fn(function MockChart() {
      this.destroy = () => {
        destroyed += 1;
      };
    });
  });

  it("renders API metrics, escapes untrusted HTML, keeps null aptitude as dash, and destroys old charts", () => {
    renderDashboard(makeSamplePayload());

    expect(document.getElementById("ppStatReadiness").textContent).toBe("78.5%");
    expect(document.getElementById("ppAptAverage").textContent).toBe("—");
    expect(document.getElementById("ppAptEmpty").classList.contains("d-none")).toBe(false);
    expect(document.getElementById("ppResumeTableBody").innerHTML).not.toContain("<script>");
    expect(document.getElementById("ppTimelineList").innerHTML).not.toContain("<b>Unsafe</b>");
    expect(window.Chart).toHaveBeenCalledTimes(5);

    // Re-render safely destroys previous chart instances
    renderDashboard(makeSamplePayload());
    expect(destroyed).toBe(5);
    destroyAllCharts();
    expect(destroyed).toBe(10);
  });

  it("renders empty state correctly without fake scores", () => {
    const empty = makeSamplePayload({
      overall: {
        readiness_score: null,
        has_sufficient_data: false,
        dimensions_available: 0,
        total_dimensions: 4,
        status_label: "No assessment data yet",
        total_activities: 0,
        completed_mock_interviews: 0,
        resume_analyses_completed: 0,
        coding_problems_solved: 0,
        dimensions: [],
      },
      resume: { total_analyses: 0, latest_ats_score: null, ats_score_delta: null, history: [] },
      interviews: { completed_sessions: 0, average_score: null, latest_score: null, highest_score: null, history: [] },
      coding: { total_attempts: 0, solved_count: 0, success_rate: null, has_reliable_solved_status: true, difficulty_breakdown: {}, history: [] },
      weekly: { period: "last_7_days", total_activities: 0, previous_week_total: 0, consistency_percentage: 0, active_days_count: 0, daily_breakdown: [] },
      recent_activities: [],
      insights: [],
    });

    renderDashboard(empty);
    expect(document.getElementById("ppStatReadiness").textContent).toBe("—");
    expect(document.getElementById("ppOverviewEmpty").classList.contains("d-none")).toBe(false);
    expect(document.getElementById("ppWeeklyEmpty").classList.contains("d-none")).toBe(false);
    expect(document.getElementById("ppTimelineEmpty").classList.contains("d-none")).toBe(false);
  });

  it("shows error banner when overview fetch fails and updates theme without error", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      json: async () => ({ ok: false, error: { message: "Database unavailable" } }),
    });

    initPlacementProgress();
    await vi.waitFor(() => {
      expect(document.getElementById("ppErrorBanner").classList.contains("d-none")).toBe(false);
    });
    expect(document.getElementById("ppErrorMessage").textContent).toBe("Database unavailable");
    expect(document.getElementById("ppLoadingState").classList.contains("d-none")).toBe(true);

    document.documentElement.setAttribute("data-bs-theme", "dark");
    window.dispatchEvent(new CustomEvent("themechange", { detail: { theme: "dark" } }));
    expect(document.documentElement.getAttribute("data-bs-theme")).toBe("dark");
  });
});
