// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";

import {
  applyConsistentBackspace,
  computeTypingMetrics,
  initTypingTest,
  isBlockedPasteAction,
} from "../../../static/js/modules/typing_test.js";

describe("typing_test module (#2715)", () => {
  it("computes speed, accuracy, common errors, backspace, and paste blocking consistently", () => {
    const metrics = computeTypingMetrics("hello world", "hxllo world", 12);
    expect(metrics.errorCount).toBe(1);
    expect(metrics.accuracy).toBe(90.9);
    expect(metrics.wpm).toBeGreaterThan(0);
    expect(metrics.commonErrors[0].label).toContain("Expected 'e' → typed 'x'");

    expect(applyConsistentBackspace("hello")).toBe("hell");
    expect(applyConsistentBackspace("hello world", true)).toBe("hello");

    expect(isBlockedPasteAction({ type: "paste" })).toBe(true);
    expect(isBlockedPasteAction({ type: "drop" })).toBe(true);
    expect(isBlockedPasteAction({ type: "beforeinput", inputType: "insertFromPaste" })).toBe(true);
    expect(isBlockedPasteAction({ type: "keydown", ctrlKey: true, key: "v" })).toBe(true);
    expect(isBlockedPasteAction({ type: "keydown", metaKey: true, key: "V" })).toBe(true);
    expect(isBlockedPasteAction({ type: "keydown", shiftKey: true, key: "Insert" })).toBe(true);
    expect(isBlockedPasteAction({ type: "keydown", key: "a" })).toBe(false);
  });

  it("supports keyboard-only start/reset, screen-reader pre-start text, and blocks paste in DOM", () => {
    const passages = [
      {
        id: "short_01",
        title: "API Status Codes",
        length_category: "short",
        duration_seconds: 30,
        word_count: 4,
        text: "Clean REST APIs help",
      },
    ];

    document.body.innerHTML = `
      <p id="typingPreStartSrText"></p>
      <div id="typingLiveAnnouncer" role="status" aria-live="polite"></div>
      <select id="typingLengthFilter"><option value="all">All</option></select>
      <select id="typingPassageSelect"><option value="short_01">API Status Codes</option></select>
      <button type="button" id="btnStartTypingTest">Start</button>
      <button type="button" id="btnFinishTypingTest" disabled>Finish</button>
      <button type="button" id="btnResetTypingTest">Reset</button>
      <div id="typingTimerDisplay">00:30</div>
      <div id="typingLiveWpm">0.0 WPM</div>
      <div id="typingLiveAccuracy">100%</div>
      <div id="typingLiveErrors">0</div>
      <div id="typingPassageDisplay"></div>
      <div id="typingPasteBlockedNotice" class="d-none"></div>
      <textarea id="typingTestInput"></textarea>
      <div id="typingResultSummaryCard" class="d-none">
        <div id="resultSpeedWpm"></div>
        <div id="resultAccuracyPct"></div>
        <ul id="resultCommonErrorsList"></ul>
      </div>
      <script id="typingPassagesData" type="application/json">${JSON.stringify(passages)}</script>
    `;

    initTypingTest();

    expect(document.getElementById("typingPreStartSrText").textContent).toContain("API Status Codes");
    expect(document.getElementById("typingLiveAnnouncer").textContent).toContain("Paste is disabled");

    const input = document.getElementById("typingTestInput");
    const pasteEvt = new Event("paste", { cancelable: true });
    input.dispatchEvent(pasteEvt);
    expect(pasteEvt.defaultPrevented).toBe(true);
    expect(document.getElementById("typingPasteBlockedNotice").classList.contains("d-none")).toBe(false);

    // Ctrl+V keyboard shortcut blocked consistently
    const ctrlV = new KeyboardEvent("keydown", { key: "v", ctrlKey: true, cancelable: true });
    input.dispatchEvent(ctrlV);
    expect(ctrlV.defaultPrevented).toBe(true);

    // Mock fetch and finish via typing full passage
    globalThis.fetch = vi.fn(() =>
      Promise.resolve({
        ok: false,
        json: () => Promise.resolve({}),
      })
    );
    document.getElementById("btnStartTypingTest").click();
    input.value = "Clean REST APIs help";
    input.dispatchEvent(new Event("input"));
    expect(document.getElementById("typingResultSummaryCard").classList.contains("d-none")).toBe(false);
    expect(document.getElementById("resultAccuracyPct").textContent).toBe("100%");
  });
});
