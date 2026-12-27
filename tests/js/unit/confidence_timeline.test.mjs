// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import {
  MIN_TIMELINE_ANSWERS,
  buildTimelinePointsGeometry,
  buildTooltipLines,
  renderConfidenceTimeline,
} from "../../../static/js/modules/confidence_timeline.js";

const SAMPLE_TIMELINE = {
  has_sufficient_data: true,
  min_answers_required: MIN_TIMELINE_ANSWERS,
  total_answers: 3,
  any_ai_signals: true,
  points: [
    {
      sequence: 1,
      label: "Q1",
      question_type: "HR",
      question_preview: "Introduce yourself",
      confidence: 78,
      clarity: 74,
      energy: 76,
      tone_label: "Clear & Composed",
      ai_signals_used: true,
      signal_source_label: "Deterministic + AI-derived",
      is_strongest: false,
      is_weakest: false,
      is_energy_drop: false,
      energy_delta_from_prev: null,
    },
    {
      sequence: 2,
      label: "Q2",
      question_type: "Technical",
      question_preview: "Explain SQL indexing",
      confidence: 91,
      clarity: 88,
      energy: 86,
      tone_label: "Assertive",
      ai_signals_used: false,
      signal_source_label: "Deterministic only",
      is_strongest: true,
      is_weakest: false,
      is_energy_drop: false,
      energy_delta_from_prev: 10,
    },
    {
      sequence: 3,
      label: "Q3",
      question_type: "Behavioral",
      question_preview: "Describe a failure",
      confidence: 49,
      clarity: 54,
      energy: 52,
      tone_label: "Tentative",
      ai_signals_used: true,
      signal_source_label: "Deterministic + AI-derived",
      is_strongest: false,
      is_weakest: true,
      is_energy_drop: true,
      energy_delta_from_prev: -34,
    },
  ],
  strongest_answer: {
    label: "Q2",
    question_type: "Technical",
    confidence: 91,
    clarity: 88,
    tone_label: "Assertive",
  },
  weakest_answer: {
    label: "Q3",
    question_type: "Behavioral",
    confidence: 49,
    clarity: 54,
    tone_label: "Tentative",
  },
  primary_energy_drop: {
    label: "Q3",
    from_label: "Q2",
    drop_amount: 34,
    reason: "Energy fell by 34 points from Q2 (86% to 52%).",
  },
  text_alternative: {
    summary:
      "Across 3 answers: confidence dipped from 78% to 49%. Strongest answer: Q2. Weakest answer: Q3.",
    rows: [
      {
        label: "Q1",
        question_type: "HR",
        confidence: 78,
        clarity: 74,
        energy: 76,
        tone_label: "Clear & Composed",
        signal_source_label: "Deterministic + AI-derived",
        highlight: "Steady",
      },
      {
        label: "Q2",
        question_type: "Technical",
        confidence: 91,
        clarity: 88,
        energy: 86,
        tone_label: "Assertive",
        signal_source_label: "Deterministic only",
        highlight: "Strongest answer",
      },
      {
        label: "Q3",
        question_type: "Behavioral",
        confidence: 49,
        clarity: 54,
        energy: 52,
        tone_label: "Tentative",
        signal_source_label: "Deterministic + AI-derived",
        highlight: "Weakest answer, Energy drop (-34 pts)",
      },
    ],
  },
};

describe("confidence_timeline module (#2725)", () => {
  it("shows minimum-answers message when fewer than three answers exist", () => {
    const container = document.createElement("div");
    renderConfidenceTimeline(container, {
      has_sufficient_data: false,
      min_answers_required: 3,
      total_answers: 2,
      insufficient_data_message:
        "Answer at least 3 questions in this session to view your Confidence & Clarity Timeline (2 of 3 answered).",
      points: SAMPLE_TIMELINE.points.slice(0, 2),
    });

    expect(container.querySelector("#confidenceTimelineEmptyState")).not.toBeNull();
    expect(container.querySelector("#confidenceTimelineSvg")).toBeNull();
    expect(container.textContent).toContain("at least 3 questions");
  });

  it("plots one interactive point per answer with tooltip, highlights, AI/deterministic labels, and text alternative", () => {
    const geom = buildTimelinePointsGeometry(SAMPLE_TIMELINE.points);
    expect(geom.items).toHaveLength(3);
    expect(geom.confidencePath).toContain("M ");
    expect(geom.clarityPath).toContain(" L ");

    const tooltipLines = buildTooltipLines(SAMPLE_TIMELINE.points[2]);
    expect(tooltipLines.join(" ")).toContain("Confidence: 49%");
    expect(tooltipLines.join(" ")).toContain("Weakest Answer");
    expect(tooltipLines.join(" ")).toContain("Energy Dropped (-34 pts)");

    const container = document.createElement("div");
    renderConfidenceTimeline(container, SAMPLE_TIMELINE);

    const svg = container.querySelector("#confidenceTimelineSvg");
    expect(svg).not.toBeNull();
    expect(svg.getAttribute("role")).toBe("img");
    expect(svg.getAttribute("aria-describedby")).toBe("confidenceTimelineSummary");

    const pointEls = container.querySelectorAll(".confidence-timeline-point");
    expect(pointEls).toHaveLength(3);

    // Trigger tooltip via keyboard focus on Q3
    const tooltip = container.querySelector("#confidenceTimelineTooltip");
    expect(tooltip.classList.contains("d-none")).toBe(true);
    pointEls[2].dispatchEvent(new FocusEvent("focus"));
    expect(tooltip.classList.contains("d-none")).toBe(false);
    expect(tooltip.textContent).toContain("Q3");
    expect(tooltip.textContent).toContain("Deterministic + AI-derived");
    expect(tooltip.textContent).toContain("Energy Drop (-34)");

    // Strongest, Weakest, and Energy Drop callouts + Text Alternative + Data Table toggle
    expect(container.querySelector("#timelineHighlightStrongest").textContent).toContain("Q2");
    expect(container.querySelector("#timelineHighlightWeakest").textContent).toContain("Q3");
    expect(container.querySelector("#timelineHighlightEnergyDrop").textContent).toContain("-34 pts");
    expect(container.querySelector("#confidenceTimelineSummary").textContent).toContain("Across 3 answers");

    const tableWrap = container.querySelector("#confidenceTimelineTableWrapper");
    expect(tableWrap.classList.contains("d-none")).toBe(true);
    container.querySelector("#btnToggleTimelineTable").click();
    expect(tableWrap.classList.contains("d-none")).toBe(false);
    expect(tableWrap.querySelectorAll("tbody tr")).toHaveLength(3);
  });
});
