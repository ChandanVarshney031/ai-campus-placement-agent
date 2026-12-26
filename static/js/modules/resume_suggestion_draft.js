/**
 * Interactive Resume Suggestion Draft Applier & Highlighter (#2720)
 * =================================================================
 * Pure client-side helpers plus DOM wiring on `/dashboard/<analysis_id>`:
 * - Accept, reject, or revert each rewrite suggestion without modifying the original resume.
 * - Immediately regenerate the revised plain-text draft with accepted changes highlighted.
 * - Download the revised draft as a `.txt` file.
 */

import { escapeHtml } from "./utils.js";

function normalizeWs(text) {
  return String(text || "").trim().replace(/\s+/g, " ");
}

function replaceBulletOnCopy(draftText, originalBullet, suggestedRewrite) {
  const orig = String(originalBullet || "").trim();
  const repl = String(suggestedRewrite || "").trim();
  if (!orig || !repl) {
    return { text: draftText, lineNumber: -1, applied: false };
  }

  const lines = String(draftText || "").split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.includes(orig)) {
      lines[i] = line.replace(orig, repl);
      return { text: lines.join("\n"), lineNumber: i + 1, applied: true };
    }
    const leadingLen = line.length - line.trimStart().length;
    const indent = line.slice(0, leadingLen);
    const trimmed = line.slice(leadingLen);
    const prefixMatch = trimmed.match(/^([\-*•–▪◦+]+\s+|\d+[.)]\s+)(.*)$/);
    const prefix = prefixMatch ? prefixMatch[1] : "";
    const body = prefixMatch ? prefixMatch[2] : trimmed;
    if (normalizeWs(body).toLowerCase() === normalizeWs(orig).toLowerCase()) {
      lines[i] = `${indent}${prefix}${repl}`;
      return { text: lines.join("\n"), lineNumber: i + 1, applied: true };
    }
  }

  const base = String(draftText || "").trimEnd();
  const joined = base ? `${base}\n- ${repl}` : `- ${repl}`;
  return {
    text: joined,
    lineNumber: joined.split("\n").length,
    applied: true,
  };
}

/**
 * Applies ONLY accepted rewrite suggestions onto a fresh copy of `originalText`.
 * Never mutates `originalText` or `suggestions`.
 * @param {string} originalText
 * @param {Array<{id?: string, original_bullet?: string, suggested_rewrite?: string}>} suggestions
 * @param {Record<string, string>} decisions
 */
export function applyAcceptedSuggestions(originalText, suggestions, decisions = {}) {
  const immutableOriginal = String(originalText || "");
  const list = Array.isArray(suggestions) ? suggestions : [];
  const decisionMap = decisions && typeof decisions === "object" ? decisions : {};

  let workingDraft = immutableOriginal;
  let appliedCount = 0;
  let rejectedCount = 0;
  let pendingCount = 0;
  const changesByLine = new Map();
  const changes = [];

  list.forEach((item, idx) => {
    if (!item || typeof item !== "object") return;
    const sugId = String(item.id || `sug-${idx}`);
    const origBullet = String(item.original_bullet || item.original || "").trim();
    const suggested = String(item.suggested_rewrite || item.suggested || "").trim();
    const rawDecision = String(decisionMap[sugId] || "pending").toLowerCase();
    const decision =
      rawDecision === "accepted" || rawDecision === "rejected" ? rawDecision : "pending";

    if (decision === "accepted") {
      const res = replaceBulletOnCopy(workingDraft, origBullet, suggested);
      workingDraft = res.text;
      appliedCount += 1;
      const changeEntry = {
        id: sugId,
        decision: "accepted",
        original: origBullet,
        replacement: suggested,
        lineNumber: res.lineNumber,
        applied: res.applied,
      };
      changes.push(changeEntry);
      if (res.lineNumber > 0) {
        changesByLine.set(res.lineNumber, changeEntry);
      }
    } else if (decision === "rejected") {
      rejectedCount += 1;
      changes.push({
        id: sugId,
        decision: "rejected",
        original: origBullet,
        replacement: suggested,
        lineNumber: -1,
        applied: false,
      });
    } else {
      pendingCount += 1;
      changes.push({
        id: sugId,
        decision: "pending",
        original: origBullet,
        replacement: suggested,
        lineNumber: -1,
        applied: false,
      });
    }
  });

  const segments = workingDraft.split(/\r?\n/).map((lineText, idx) => {
    const change = changesByLine.get(idx + 1);
    return change
      ? {
          text: lineText,
          changed: true,
          changeId: change.id,
          originalText: change.original,
          replacementText: change.replacement,
        }
      : {
          text: lineText,
          changed: false,
          changeId: null,
          originalText: null,
          replacementText: null,
        };
  });

  return {
    originalText: immutableOriginal,
    revisedText: workingDraft,
    appliedCount,
    rejectedCount,
    pendingCount,
    totalSuggestions: list.length,
    changes,
    segments,
  };
}

/**
 * Renders HTML preview with `<mark>` highlights on every changed line.
 * @param {Array<{text: string, changed: boolean, changeId: string | null, originalText: string | null, replacementText: string | null}>} segments
 * @returns {string}
 */
export function renderHighlightedDraftHtml(segments) {
  const rows = Array.isArray(segments) ? segments : [];
  return rows
    .map((seg) => {
      if (!seg.changed) {
        return `<div class="revised-draft-line">${escapeHtml(seg.text) || "&nbsp;"}</div>`;
      }
      const origHint = seg.originalText
        ? `<del class="revised-draft-removed small me-2">${escapeHtml(seg.originalText)}</del>`
        : "";
      return `<div class="revised-draft-line revised-draft-line-changed">${origHint}<mark class="revised-draft-highlight" data-change-id="${escapeHtml(seg.changeId || "")}">${escapeHtml(seg.text)}</mark></div>`;
    })
    .join("");
}

/**
 * Wires interactive Accept / Reject / Revert controls and Plain-Text Draft preview
 * on the dashboard analysis page (#2720).
 */
export function initResumeSuggestionDraft() {
  if (typeof document === "undefined") return;
  const sourceScript = document.getElementById("originalResumeDraftSource");
  const previewEl = document.getElementById("revisedResumeDraftPreview");
  const countBadge = document.getElementById("revisedDraftAppliedBadge");
  if (!sourceScript || !previewEl) return;

  let payload = { analysis_id: "", original_text: "", suggestions: [] };
  try {
    payload = JSON.parse(sourceScript.textContent || "{}");
  } catch {
    return;
  }

  const originalText = String(payload.original_text || "");
  const suggestions = Array.isArray(payload.suggestions) ? payload.suggestions : [];
  const decisions = {};
  suggestions.forEach((s) => {
    if (s && s.id) decisions[s.id] = "pending";
  });

  function syncCardStates() {
    document.querySelectorAll(".bullet-rewrite-card-wrapper[data-suggestion-id]").forEach((card) => {
      const sid = card.getAttribute("data-suggestion-id");
      const status = decisions[sid] || "pending";
      const badgeEl = card.querySelector(".suggestion-decision-badge");
      const acceptBtn = card.querySelector(".btn-accept-rewrite");
      const rejectBtn = card.querySelector(".btn-reject-rewrite");
      const revertBtn = card.querySelector(".btn-revert-rewrite");

      if (badgeEl) {
        badgeEl.className = "badge rounded-pill px-2 py-1 small suggestion-decision-badge ";
        if (status === "accepted") {
          badgeEl.className += "bg-success text-white";
          badgeEl.textContent = "Accepted in Draft";
        } else if (status === "rejected") {
          badgeEl.className += "bg-danger-subtle text-danger border border-danger-subtle";
          badgeEl.textContent = "Rejected";
        } else {
          badgeEl.className += "bg-secondary-subtle text-dark border";
          badgeEl.textContent = "Pending Review";
        }
      }
      if (acceptBtn) acceptBtn.disabled = status === "accepted";
      if (rejectBtn) rejectBtn.disabled = status === "rejected";
      if (revertBtn) revertBtn.classList.toggle("d-none", status === "pending");
    });
  }

  function updateDraftView() {
    const result = applyAcceptedSuggestions(originalText, suggestions, decisions);
    previewEl.innerHTML = renderHighlightedDraftHtml(result.segments);
    if (countBadge) {
      countBadge.textContent = `${result.appliedCount} of ${result.totalSuggestions} Suggestions Applied`;
    }
    syncCardStates();
    return result;
  }

  document.addEventListener("click", (evt) => {
    const acceptBtn = evt.target.closest(".btn-accept-rewrite");
    if (acceptBtn) {
      const sid = acceptBtn.getAttribute("data-suggestion-id");
      if (sid) {
        decisions[sid] = "accepted";
        updateDraftView();
      }
      return;
    }

    const rejectBtn = evt.target.closest(".btn-reject-rewrite");
    if (rejectBtn) {
      const sid = rejectBtn.getAttribute("data-suggestion-id");
      if (sid) {
        decisions[sid] = "rejected";
        updateDraftView();
      }
      return;
    }

    const revertBtn = evt.target.closest(".btn-revert-rewrite");
    if (revertBtn) {
      const sid = revertBtn.getAttribute("data-suggestion-id");
      if (sid) {
        decisions[sid] = "pending";
        updateDraftView();
      }
    }
  });

  document.getElementById("btnAcceptAllRewrites")?.addEventListener("click", () => {
    suggestions.forEach((s) => {
      if (s && s.id) decisions[s.id] = "accepted";
    });
    updateDraftView();
  });

  document.getElementById("btnRevertAllRewrites")?.addEventListener("click", () => {
    suggestions.forEach((s) => {
      if (s && s.id) decisions[s.id] = "pending";
    });
    updateDraftView();
  });

  document.getElementById("btnCopyRevisedDraft")?.addEventListener("click", async () => {
    const result = updateDraftView();
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(result.revisedText);
    }
  });

  document.getElementById("btnDownloadRevisedDraftTxt")?.addEventListener("click", () => {
    const result = updateDraftView();
    const blob = new Blob([result.revisedText], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    const aid = payload.analysis_id || "draft";
    link.download = `revised_resume_draft_${aid}.txt`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  });

  updateDraftView();
}
