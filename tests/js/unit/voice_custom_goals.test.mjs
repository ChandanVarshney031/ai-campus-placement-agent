import { describe, expect, it } from "vitest";

import {
  DEFAULT_PACE_MAX_WPM,
  DEFAULT_PACE_MIN_WPM,
  analyzeTranscriptDelivery,
  getLocalSessionSpeechProgress,
  getVoiceFeedbackPreferences,
  recordLocalSessionSpeechProgress,
  resetVoiceFeedbackPreferences,
  saveVoiceFeedbackPreferences,
} from "../../../static/js/modules/speech_metrics.js";

function makeMemoryStorage() {
  const map = new Map();
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
  };
}

describe("custom voice fillers & pace targets (#2717)", () => {
  it("counts student custom filler words and multi-word phrases locally", () => {
    const res = analyzeTranscriptDelivery(
      "So yeah I built the API and you see we scaled it, honestly so yeah it worked well",
      20,
      0,
      {
        customFillers: ["so yeah", "you see", "honestly"],
        paceTarget: { minWpm: 120, maxWpm: 150 },
      }
    );

    expect(res.processedLocally).toBe(true);
    expect(res.customFillerCount).toBe(4);
    expect(res.customFillerBreakdown["so yeah"]).toBe(2);
    expect(res.customFillerBreakdown["you see"]).toBe(1);
    expect(res.customFillerBreakdown.honestly).toBe(1);
    expect(res.fillerSummary).toContain("so yeah (2)");
    expect(res.paceTargetLabel).toBe("120-150 WPM");
  });

  it("evaluates pace against student target range and persists/resets per student", () => {
    const store = makeMemoryStorage();

    saveVoiceFeedbackPreferences(
      { customFillers: "moving forward, yeah", paceMinWpm: 125, paceMaxWpm: 145 },
      "stu_1",
      store
    );
    const loaded1 = getVoiceFeedbackPreferences("stu_1", store);
    const loaded2 = getVoiceFeedbackPreferences("stu_2", store);

    expect(loaded1.customFillers).toEqual(["moving forward", "yeah"]);
    expect(loaded1.paceMinWpm).toBe(125);
    expect(loaded2.customFillers).toEqual([]);

    const onTarget = analyzeTranscriptDelivery(
      "I designed and implemented two scalable backend services cleanly today",
      4.5,
      0,
      { paceTarget: { minWpm: 125, maxWpm: 145 } }
    );
    expect(onTarget.withinPaceTarget).toBe(true);
    expect(onTarget.paceStatus).toBe("On Target");

    const reset1 = resetVoiceFeedbackPreferences("stu_1", store);
    expect(reset1.customFillers).toEqual([]);
    expect(reset1.paceMinWpm).toBe(DEFAULT_PACE_MIN_WPM);
    expect(reset1.paceMaxWpm).toBe(DEFAULT_PACE_MAX_WPM);
  });

  it("tracks pace target hit-rate progress locally across sessions", () => {
    const store = makeMemoryStorage();
    recordLocalSessionSpeechProgress(
      { sessionId: "s1", wpm: 135, fillerCount: 1, paceTargetMin: 120, paceTargetMax: 150 },
      "stu_prog",
      store
    );
    recordLocalSessionSpeechProgress(
      { sessionId: "s2", wpm: 185, fillerCount: 4, paceTargetMin: 120, paceTargetMax: 150 },
      "stu_prog",
      store
    );
    const prog = getLocalSessionSpeechProgress("stu_prog", store);
    expect(prog.totalSessions).toBe(2);
    expect(prog.inTargetCount).toBe(1);
    expect(prog.hitRatePct).toBe(50);
  });
});
