import { describe, it, expect, beforeEach, vi, afterEach } from "vitest";
import {
  initFeedbackWidget,
  initRecommendationReporting,
} from "../../../static/js/modules/student_value_feedback.js";
import { initMyFeedback } from "../../../static/js/modules/my_feedback.js";

function flushPromises() {
  return new Promise((resolve) => setTimeout(resolve, 0));
}

describe("student_value_feedback widget & reporting", () => {
  beforeEach(() => {
    document.body.innerHTML = "";
    sessionStorage.clear();
    const meta = document.createElement("meta");
    meta.name = "csrf-token";
    meta.content = "csrf-123";
    document.head.innerHTML = "";
    document.head.appendChild(meta);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("supports thumbs-up/down selection, optional follow-up, submit without comment, and dismiss/reopen", async () => {
    document.body.innerHTML = `
      <aside id="w" data-svf-widget="true" data-activity-type="resume_analysis" data-activity-id="an_1">
        <div data-svf-body>
          <p data-svf-title></p>
          <button type="button" class="svf-rating-btn" data-rating="up" aria-pressed="false">Yes</button>
          <button type="button" class="svf-rating-btn" data-rating="down" aria-pressed="false">No</button>
          <button type="button" data-svf-dismiss>X</button>
          <div class="d-none" data-svf-followup>
            <p data-svf-followup-prompt></p>
            <div data-svf-options></div>
            <textarea data-svf-comment></textarea>
            <button type="button" data-svf-submit>Submit Feedback</button>
            <button type="button" data-svf-skip>Skip</button>
          </div>
          <p data-svf-status></p>
        </div>
        <button type="button" class="d-none" data-svf-reopen>Give feedback</button>
      </aside>
    `;

    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ ok: true, feedback: { id: "svf_1", rating: "down" } }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const widget = document.getElementById("w");
    initFeedbackWidget(widget);

    widget.querySelector('[data-rating="up"]').click();
    expect(widget.querySelector('[data-svf-followup-prompt]').textContent).toContain("What helped you the most");

    widget.querySelector('[data-rating="down"]').click();
    expect(widget.querySelector('[data-svf-followup-prompt]').textContent).toContain("What could we improve");

    // Submit without comment succeeds
    widget.querySelector("[data-svf-submit]").click();
    await flushPromises();
    await flushPromises();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body.rating).toBe("down");
    expect(body.follow_up_text).toBe("");
    expect(widget.querySelector("[data-svf-status]").textContent).toContain("Thank you");

    // Dismiss & reopen
    widget.querySelector("[data-svf-dismiss]").click();
    expect(widget.querySelector("[data-svf-body]").classList.contains("d-none")).toBe(true);
    widget.querySelector("[data-svf-reopen]").click();
    expect(widget.querySelector("[data-svf-body]").classList.contains("d-none")).toBe(false);
  });

  it("handles report submission and API error cleanly", async () => {
    document.body.innerHTML = `
      <button type="button" data-svf-report-btn="true"
        data-activity-type="job_recommendation"
        data-activity-id="an_1"
        data-recommendation-ref="job_card_2">Report</button>
      <div id="svfReportModal">
        <form id="svfReportForm">
          <input id="svfReportActivityType" />
          <input id="svfReportActivityId" />
          <input id="svfReportRef" />
          <select id="svfReportCategory"><option value="confusing">Confusing</option></select>
          <textarea id="svfReportExplanation"></textarea>
          <div id="svfReportStatus" class="d-none"></div>
          <button type="submit" id="svfReportSubmitBtn">Submit</button>
        </form>
      </div>
    `;

    const fetchMock = vi.fn().mockResolvedValueOnce({
      ok: false,
      status: 500,
      json: async () => ({ ok: false, error: { message: "Server unavailable" } }),
    });
    vi.stubGlobal("fetch", fetchMock);

    initRecommendationReporting();
    document.querySelector("[data-svf-report-btn]").click();
    expect(document.getElementById("svfReportRef").value).toBe("job_card_2");

    document.getElementById("svfReportForm").dispatchEvent(new Event("submit", { cancelable: true }));
    await flushPromises();
    await flushPromises();

    expect(document.getElementById("svfReportStatus").textContent).toContain("Server unavailable");
    expect(document.getElementById("svfReportStatus").getAttribute("role")).toBe("alert");
  });

  it("renders empty states and deletes owned feedback safely on /my-feedback", async () => {
    document.body.innerHTML = `
      <span id="svfMyFeedbackCount">0</span>
      <div id="svfMyFeedbackAlert" class="d-none"></div>
      <div id="svfMyFeedbackList"></div>
      <span id="svfMyReportsCount">0</span>
      <div id="svfMyReportsAlert" class="d-none"></div>
      <div id="svfMyReportsList"></div>
    `;

    vi.stubGlobal("confirm", vi.fn(() => true));
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          ok: true,
          items: [
            {
              id: "svf_9",
              activity_type: "resume_analysis",
              activity_label: "Resume Analysis",
              rating: "up",
              follow_up_text: "<script>alert(1)</script>Helpful",
              created_at: "2026-12-28T10:00:00Z",
              updated_at: "2026-12-28T10:00:00Z",
            },
          ],
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ ok: true, items: [] }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ ok: true, deleted: true }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ ok: true, items: [] }),
      });
    vi.stubGlobal("fetch", fetchMock);

    initMyFeedback();
    await flushPromises();
    await flushPromises();

    const list = document.getElementById("svfMyFeedbackList");
    expect(list.querySelector("script")).toBeNull();
    expect(list.textContent).toContain("<script>alert(1)</script>Helpful");
    expect(document.getElementById("svfMyReportsList").querySelector("[data-svf-empty]")).not.toBeNull();

    // Delete feedback
    Array.from(list.querySelectorAll("button"))
      .find((b) => b.textContent === "Delete")
      .click();
    await flushPromises();
    await flushPromises();

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/feedback/svf_9",
      expect.objectContaining({ method: "DELETE" })
    );
  });
});
