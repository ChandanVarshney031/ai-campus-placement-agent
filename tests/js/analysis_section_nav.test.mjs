import assert from "node:assert/strict";
import test from "node:test";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const SectionNav = require("../../static/js/analysis_section_nav.js");

test("getScrollBehavior respects reduced motion flag", () => {
  assert.equal(SectionNav.getScrollBehavior(true), "auto");
  assert.equal(SectionNav.getScrollBehavior(false), "smooth");
});

test("computeActiveSectionId highlights section nearest threshold while scrolling", () => {
  const sections = [
    { id: "placementReadinessSummaryCard", top: 100 },
    { id: "atsScoreBreakdownSection", top: 620 },
    { id: "skillGapSection", top: 1400 },
    { id: "roadmapSection", top: 2200 },
  ];

  assert.equal(
    SectionNav.computeActiveSectionId(sections, 0, 140),
    "placementReadinessSummaryCard"
  );
  assert.equal(
    SectionNav.computeActiveSectionId(sections, 500, 140),
    "atsScoreBreakdownSection"
  );
  assert.equal(
    SectionNav.computeActiveSectionId(sections, 1300, 140),
    "skillGapSection"
  );
  assert.equal(
    SectionNav.computeActiveSectionId(sections, 2500, 140),
    "roadmapSection"
  );
});
