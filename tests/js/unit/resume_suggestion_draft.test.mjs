// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";

import {
  applyAcceptedSuggestions,
  initResumeSuggestionDraft,
  renderHighlightedDraftHtml,
} from "../../../static/js/modules/resume_suggestion_draft.js";

const SAMPLE_RESUME = [
  "EXPERIENCE",
  "- Worked on backend APIs",
  "- Responsible for testing pipeline",
].join("\n");

const SAMPLE_SUGGESTIONS = [
  {
    id: "sug-0",
    original_bullet: "Worked on backend APIs",
    suggested_rewrite: "Engineered scalable REST APIs in Python",
  },
  {
    id: "sug-1",
    original_bullet: "Responsible for testing pipeline",
    suggested_rewrite: "Automated CI test suite cutting failures by [X%]",
  },
];

describe("resume_suggestion_draft (#2720)", () => {
  it("applies only accepted suggestions and renders <mark> highlights", () => {
    const res = applyAcceptedSuggestions(SAMPLE_RESUME, SAMPLE_SUGGESTIONS, {
      "sug-0": "accepted",
      "sug-1": "rejected",
    });

    expect(res.originalText).toBe(SAMPLE_RESUME);
    expect(res.appliedCount).toBe(1);
    expect(res.rejectedCount).toBe(1);
    expect(res.revisedText).toContain("- Engineered scalable REST APIs in Python");
    expect(res.revisedText).toContain("- Responsible for testing pipeline");

    const html = renderHighlightedDraftHtml(res.segments);
    expect(html).toContain('<mark class="revised-draft-highlight" data-change-id="sug-0">');
    expect(html).not.toContain('data-change-id="sug-1"');
  });

  it("updates draft immediately when accepting, rejecting, and reverting in DOM", () => {
    document.body.innerHTML = `
      <div class="bullet-rewrite-card-wrapper" data-suggestion-id="sug-0">
        <span class="suggestion-decision-badge">Pending Review</span>
        <button type="button" class="btn-accept-rewrite" data-suggestion-id="sug-0">Accept</button>
        <button type="button" class="btn-reject-rewrite" data-suggestion-id="sug-0">Reject</button>
        <button type="button" class="btn-revert-rewrite d-none" data-suggestion-id="sug-0">Revert</button>
      </div>
      <div class="bullet-rewrite-card-wrapper" data-suggestion-id="sug-1">
        <span class="suggestion-decision-badge">Pending Review</span>
        <button type="button" class="btn-accept-rewrite" data-suggestion-id="sug-1">Accept</button>
        <button type="button" class="btn-reject-rewrite" data-suggestion-id="sug-1">Reject</button>
        <button type="button" class="btn-revert-rewrite d-none" data-suggestion-id="sug-1">Revert</button>
      </div>
      <span id="revisedDraftAppliedBadge">0 of 2 Suggestions Applied</span>
      <button type="button" id="btnAcceptAllRewrites">Accept All</button>
      <button type="button" id="btnRevertAllRewrites">Revert All</button>
      <button type="button" id="btnDownloadRevisedDraftTxt">Download</button>
      <div id="revisedResumeDraftPreview"></div>
      <script id="originalResumeDraftSource" type="application/json">${JSON.stringify({
        analysis_id: "an-1",
        original_text: SAMPLE_RESUME,
        suggestions: SAMPLE_SUGGESTIONS,
      })}</script>
    `;

    initResumeSuggestionDraft();

    const preview = document.getElementById("revisedResumeDraftPreview");
    const badge = document.getElementById("revisedDraftAppliedBadge");
    expect(preview.querySelectorAll("mark.revised-draft-highlight")).toHaveLength(0);

    // Accept sug-0 -> highlight appears immediately
    document.querySelector('.btn-accept-rewrite[data-suggestion-id="sug-0"]').click();
    expect(badge.textContent).toBe("1 of 2 Suggestions Applied");
    expect(preview.querySelectorAll("mark.revised-draft-highlight")).toHaveLength(1);
    expect(preview.textContent).toContain("Engineered scalable REST APIs in Python");

    // Revert sug-0 -> restored immediately
    const revertBtn = document.querySelector('.btn-revert-rewrite[data-suggestion-id="sug-0"]');
    expect(revertBtn.classList.contains("d-none")).toBe(false);
    revertBtn.click();
    expect(badge.textContent).toBe("0 of 2 Suggestions Applied");
    expect(preview.querySelectorAll("mark.revised-draft-highlight")).toHaveLength(0);
    expect(preview.textContent).toContain("Worked on backend APIs");

    // Plain-text download works cleanly
    URL.createObjectURL = vi.fn(() => "blob:draft");
    URL.revokeObjectURL = vi.fn();
    document.getElementById("btnDownloadRevisedDraftTxt").click();
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
  });
});
