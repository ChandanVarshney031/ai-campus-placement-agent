/**
 * Shared staged analysis progress controller & screen-reader announcer (#2944).
 * Works cleanly with ordered stages:
 *   1. Reading file (reading_file)
 *   2. Checking structure (checking_structure)
 *   3. Analysing with AI (analysing_ai)
 *   4. Building report (building_report)
 */
(function (root) {
  "use strict";

  const STAGE_ORDER = [
    "reading_file",
    "checking_structure",
    "analysing_ai",
    "building_report",
  ];

  const STAGE_LABELS = {
    reading_file: "Reading file",
    checking_structure: "Checking structure",
    analysing_ai: "Analysing with AI",
    building_report: "Building report",
  };

  function resolveStageKey(step, status, explicitStageKey) {
    if (explicitStageKey && STAGE_ORDER.includes(explicitStageKey)) {
      return explicitStageKey;
    }
    if (status === "completed" || step === "completed") {
      return "building_report";
    }
    if (step === "step1" || step === "queued") {
      return "reading_file";
    }
    if (step === "step2") {
      return "checking_structure";
    }
    if (step === "step5" || step === "step6") {
      return "building_report";
    }
    if (step === "step3" || step === "step4" || step === "section_stream") {
      return "analysing_ai";
    }
    return "analysing_ai";
  }

  function resolveStageFromLabel(labelOrKey) {
    const clean = String(labelOrKey || "").trim().toLowerCase();
    if (!clean) return "";
    if (STAGE_ORDER.includes(clean)) return clean;
    if (clean.includes("reading")) return "reading_file";
    if (clean.includes("checking") || clean.includes("format") || clean.includes("structure")) {
      return "checking_structure";
    }
    if (clean.includes("building") || clean.includes("roadmap") || clean.includes("interview") || clean.includes("report")) {
      return "building_report";
    }
    if (clean.includes("analys") || clean.includes("match") || clean.includes("skill")) {
      return "analysing_ai";
    }
    return "";
  }

  function updateStageBar(container, stageKey, state) {
    if (!container) return;
    const normalizedState = String(state || "in_progress").toLowerCase();
    const activeIdx = STAGE_ORDER.indexOf(stageKey);

    STAGE_ORDER.forEach((key, idx) => {
      const pill = container.querySelector(`[data-ordered-stage="${key}"]`);
      if (!pill) return;

      if (normalizedState === "completed") {
        pill.className = "badge rounded-pill bg-success text-white px-3 py-1 staged-pill";
        pill.setAttribute("data-stage-state", "completed");
        pill.removeAttribute("aria-current");
        return;
      }

      if (normalizedState === "error" || normalizedState === "failed") {
        if (idx < activeIdx) {
          pill.className = "badge rounded-pill bg-success text-white px-3 py-1 staged-pill";
          pill.setAttribute("data-stage-state", "completed");
          pill.removeAttribute("aria-current");
        } else if (idx === activeIdx) {
          pill.className = "badge rounded-pill bg-danger text-white px-3 py-1 staged-pill";
          pill.setAttribute("data-stage-state", "failed");
          pill.setAttribute("aria-current", "step");
        } else {
          pill.className = "badge rounded-pill bg-light text-secondary border px-3 py-1 staged-pill";
          pill.setAttribute("data-stage-state", "pending");
          pill.removeAttribute("aria-current");
        }
        return;
      }

      if (activeIdx > -1 && idx < activeIdx) {
        pill.className = "badge rounded-pill bg-success text-white px-3 py-1 staged-pill";
        pill.setAttribute("data-stage-state", "completed");
        pill.removeAttribute("aria-current");
      } else if (idx === activeIdx) {
        pill.className = "badge rounded-pill bg-primary text-white px-3 py-1 staged-pill";
        pill.setAttribute("data-stage-state", "active");
        pill.setAttribute("aria-current", "step");
      } else {
        pill.className = "badge rounded-pill bg-light text-secondary border px-3 py-1 staged-pill";
        pill.setAttribute("data-stage-state", "pending");
        pill.removeAttribute("aria-current");
      }
    });
  }

  function formatFailureMessage(stageLabel, stepLabel, errMsg) {
    const cleanStage = String(stageLabel || "").trim() || "Analysis";
    const cleanStep = String(stepLabel || "").trim();
    const cleanErr = String(errMsg || "").trim();
    const stageMentioned = cleanErr.toLowerCase().includes(cleanStage.toLowerCase());

    if (cleanErr && stageMentioned) {
      return cleanErr;
    }
    const where =
      cleanStep && cleanStep.toLowerCase() !== cleanStage.toLowerCase()
        ? `${cleanStage} (${cleanStep})`
        : cleanStage;
    return cleanErr ? `Failed during stage "${where}": ${cleanErr}` : `Failed during stage "${where}".`;
  }

  function announceStatus(announcerEl, options) {
    if (!announcerEl || !options) return "";
    const status = String(options.status || "").toLowerCase();
    const prevKey = options.lastAnnouncementKey || "";

    if (status === "error" || status === "failed") {
      const failedStage = options.failedStageLabel || STAGE_LABELS[options.stageKey] || "Analysis";
      const msg = formatFailureMessage(failedStage, options.stepName, options.message);
      const nextKey = `error:${failedStage}:${msg}`;
      if (nextKey !== prevKey) {
        announcerEl.setAttribute("aria-live", "assertive");
        announcerEl.setAttribute("role", "alert");
        announcerEl.textContent = msg;
      }
      return nextKey;
    }

    if (status === "completed") {
      const nextKey = "completed";
      if (nextKey !== prevKey) {
        announcerEl.setAttribute("aria-live", "polite");
        announcerEl.setAttribute("role", "status");
        announcerEl.textContent = "Building report complete. Placement analysis ready; redirecting to your dashboard.";
      }
      return nextKey;
    }

    if (status === "cancelled") {
      const nextKey = "cancelled";
      if (nextKey !== prevKey) {
        announcerEl.setAttribute("aria-live", "polite");
        announcerEl.setAttribute("role", "status");
        announcerEl.textContent = options.message || "Analysis cancelled.";
      }
      return nextKey;
    }

    const stageKey = options.stageKey || "reading_file";
    const stageIdx = STAGE_ORDER.indexOf(stageKey);
    const stageLabel = STAGE_LABELS[stageKey] || stageKey;
    const nextKey = `stage:${stageKey}:${options.stepName || ""}`;
    if (nextKey !== prevKey) {
      announcerEl.setAttribute("aria-live", "polite");
      announcerEl.setAttribute("role", "status");
      const stagePrefix =
        stageIdx > -1 ? `Stage ${stageIdx + 1} of ${STAGE_ORDER.length}: ${stageLabel}` : stageLabel;
      const stepDetail = options.stepName && options.stepName.toLowerCase() !== stageLabel.toLowerCase()
        ? ` — ${options.stepName}`
        : "";
      announcerEl.textContent = `${stagePrefix}${stepDetail}.`;
    }
    return nextKey;
  }

  root.StagedProgress = {
    STAGE_ORDER,
    STAGE_LABELS,
    resolveStageKey,
    resolveStageFromLabel,
    updateStageBar,
    formatFailureMessage,
    announceStatus,
  };
})(typeof window !== "undefined" ? window : globalThis);
