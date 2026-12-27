/**
 * Accessible Timed Typing Test Engine (#2715)
 * ============================================
 * Pure scoring/editing helpers plus keyboard-first DOM orchestration:
 * - Supports timed countdown across short/medium/long passages.
 * - Computes live and final WPM, accuracy percentage, and top character mistakes.
 * - Consistent Backspace handling (deletes within the typed text only, tracks
 *   corrections accurately, never corrupts target indices).
 * - Consistent Paste/Drop blocking (blocks paste events, Cmd/Ctrl+V, and drag-drop
 *   consistently while updating a polite screen-reader announcement).
 */

import { escapeHtml } from "./utils.js";

/**
 * Pure helper evaluating character-level typing speed, accuracy, and top mistakes.
 * @param {string} targetText
 * @param {string} typedText
 * @param {number} elapsedSeconds
 */
export function computeTypingMetrics(targetText, typedText, elapsedSeconds = 1) {
  const target = String(targetText || "");
  const typed = String(typedText || "");
  const duration = Math.max(1, Number(elapsedSeconds) || 1);
  const minutes = duration / 60.0;

  const overlap = Math.min(target.length, typed.length);
  let correctChars = 0;
  const errMap = new Map();

  for (let i = 0; i < overlap; i++) {
    const expCh = target[i];
    const actCh = typed[i];
    if (actCh === expCh) {
      correctChars += 1;
    } else {
      const key = `${expCh}\u0000${actCh}`;
      errMap.set(key, (errMap.get(key) || 0) + 1);
    }
  }

  const extraChars = Math.max(0, typed.length - target.length);
  const errorCount = Array.from(errMap.values()).reduce((a, b) => a + b, 0) + extraChars;
  const accuracy = typed.length > 0 ? Math.round((correctChars / typed.length) * 1000) / 10 : 0;
  const wpm = typed.length > 0 ? Math.round(((correctChars / 5.0) / minutes) * 10) / 10 : 0;
  const grossWpm = typed.length > 0 ? Math.round(((typed.length / 5.0) / minutes) * 10) / 10 : 0;
  const cpm = typed.length > 0 ? Math.round(typed.length / minutes) : 0;

  const fmt = (ch) => (ch === " " ? "[space]" : ch);
  const commonErrors = Array.from(errMap.entries())
    .sort((a, b) => b[1] - a[1])
    .slice(0, 5)
    .map(([key, count]) => {
      const [expCh, actCh] = key.split("\u0000");
      return {
        expected: fmt(expCh),
        typed: fmt(actCh),
        count,
        label: `Expected '${fmt(expCh)}' → typed '${fmt(actCh)}' (${count}x)`,
      };
    });

  return {
    typedChars: typed.length,
    correctChars,
    errorCount,
    accuracy,
    wpm,
    grossWpm,
    cpm,
    commonErrors,
    isCompleted: target.length > 0 && typed.length >= target.length,
  };
}

/**
 * Deterministic Backspace state helper: deletes 1 char (or Ctrl/Alt word) safely.
 * @param {string} currentText
 * @param {boolean} [deleteWord=false]
 */
export function applyConsistentBackspace(currentText, deleteWord = false) {
  const val = String(currentText || "");
  if (!val) return "";
  if (deleteWord) {
    return val.replace(/\s*\S+\s*$/, "");
  }
  return val.slice(0, -1);
}

/**
 * Determines if a keyboard shortcut or clipboard event represents a paste attempt
 * that must be blocked during a typing test.
 * @param {{ type?: string, key?: string, ctrlKey?: boolean, metaKey?: boolean, shiftKey?: boolean }} eventLike
 * @returns {boolean}
 */
export function isBlockedPasteAction(eventLike) {
  if (!eventLike || typeof eventLike !== "object") return false;
  if (eventLike.type === "paste" || eventLike.type === "drop") {
    return true;
  }
  if (eventLike.type === "beforeinput" && eventLike.inputType === "insertFromPaste") {
    return true;
  }
  const keyLower = String(eventLike.key || "").toLowerCase();
  if ((eventLike.ctrlKey || eventLike.metaKey) && keyLower === "v") {
    return true;
  }
  if (eventLike.shiftKey && keyLower === "insert") {
    return true;
  }
  return false;
}

/**
 * Renders passage character highlighting safely for visual feedback.
 */
export function renderPassageComparisonHtml(targetText, typedText) {
  const target = String(targetText || "");
  const typed = String(typedText || "");
  const chars = [];

  for (let i = 0; i < target.length; i++) {
    const ch = escapeHtml(target[i]);
    if (i < typed.length) {
      if (typed[i] === target[i]) {
        chars.push(`<span class="typing-char-correct">${ch}</span>`);
      } else {
        chars.push(`<span class="typing-char-incorrect">${ch}</span>`);
      }
    } else if (i === typed.length) {
      chars.push(`<span class="typing-char-current">${ch}</span>`);
    } else {
      chars.push(`<span class="typing-char-pending">${ch}</span>`);
    }
  }
  return chars.join("");
}

/**
 * Initializes the interactive keyboard-only & screen-reader friendly typing test.
 */
export function initTypingTest() {
  if (typeof document === "undefined") return;
  const passagesScript = document.getElementById("typingPassagesData");
  const passageSelect = document.getElementById("typingPassageSelect");
  const lengthSelect = document.getElementById("typingLengthFilter");
  const passagePreview = document.getElementById("typingPassageDisplay");
  const srInstructions = document.getElementById("typingPreStartSrText");
  const typingInput = document.getElementById("typingTestInput");
  const btnStart = document.getElementById("btnStartTypingTest");
  const btnReset = document.getElementById("btnResetTypingTest");
  const btnFinish = document.getElementById("btnFinishTypingTest");
  const timerEl = document.getElementById("typingTimerDisplay");
  const wpmEl = document.getElementById("typingLiveWpm");
  const accEl = document.getElementById("typingLiveAccuracy");
  const errsEl = document.getElementById("typingLiveErrors");
  const announcer = document.getElementById("typingLiveAnnouncer");
  const pasteNotice = document.getElementById("typingPasteBlockedNotice");
  const resultCard = document.getElementById("typingResultSummaryCard");

  if (!passagesScript || !typingInput || !passagePreview) return;

  let allPassages = [];
  try {
    allPassages = JSON.parse(passagesScript.textContent || "[]");
  } catch {
    allPassages = [];
  }
  if (!allPassages.length) return;

  let activePassage = allPassages[0];
  let testRunning = false;
  let testFinished = false;
  let remainingSeconds = activePassage.duration_seconds || 60;
  let elapsedSeconds = 0;
  let timerHandle = null;
  let backspaceCount = 0;
  let pasteAttemptsBlocked = 0;

  function announce(msg) {
    if (announcer) announcer.textContent = msg;
  }

  function formatTime(secs) {
    const m = String(Math.floor(secs / 60)).padStart(2, "0");
    const s = String(secs % 60).padStart(2, "0");
    return `${m}:${s}`;
  }

  function renderPassageState() {
    passagePreview.innerHTML = renderPassageComparisonHtml(activePassage.text, typingInput.value);
    if (srInstructions) {
      srInstructions.textContent =
        `Selected passage: ${activePassage.title} (${activePassage.length_category}, ` +
        `${activePassage.word_count} words, ${activePassage.duration_seconds} seconds). ` +
        `Press Start Test or begin typing with the Tab key to start the timer. Passage text: ${activePassage.text}`;
    }
  }

  function resetTest(focusStartButton = false) {
    if (timerHandle) {
      clearInterval(timerHandle);
      timerHandle = null;
    }
    testRunning = false;
    testFinished = false;
    remainingSeconds = activePassage.duration_seconds || 60;
    elapsedSeconds = 0;
    backspaceCount = 0;
    pasteAttemptsBlocked = 0;

    typingInput.value = "";
    typingInput.disabled = false;
    if (timerEl) timerEl.textContent = formatTime(remainingSeconds);
    if (wpmEl) wpmEl.textContent = "0.0 WPM";
    if (accEl) accEl.textContent = "100%";
    if (errsEl) errsEl.textContent = "0";
    if (pasteNotice) pasteNotice.classList.add("d-none");
    if (resultCard) resultCard.classList.add("d-none");
    if (btnFinish) btnFinish.disabled = true;

    renderPassageState();
    announce(
      `Ready: ${activePassage.title}. Timer set to ${activePassage.duration_seconds} seconds. Paste is disabled.`
    );
    if (focusStartButton && btnStart) {
      btnStart.focus();
    }
  }

  async function finishAndSave() {
    if (testFinished) return;
    testFinished = true;
    testRunning = false;
    if (timerHandle) {
      clearInterval(timerHandle);
      timerHandle = null;
    }
    typingInput.disabled = true;
    if (btnFinish) btnFinish.disabled = true;

    const finalElapsed = Math.max(1, elapsedSeconds);
    const metrics = computeTypingMetrics(activePassage.text, typingInput.value, finalElapsed);
    if (wpmEl) wpmEl.textContent = `${metrics.wpm} WPM`;
    if (accEl) accEl.textContent = `${metrics.accuracy}%`;
    if (errsEl) errsEl.textContent = String(metrics.errorCount);

    let savedRes = metrics;
    let progress = null;
    try {
      const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || "";
      const resp = await fetch("/api/typing-test/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
        body: JSON.stringify({
          passage_id: activePassage.id,
          typed_text: typingInput.value,
          elapsed_seconds: finalElapsed,
          backspace_count: backspaceCount,
          paste_attempts_blocked: pasteAttemptsBlocked,
        }),
      });
      const data = await resp.json();
      if (resp.ok && data.result) {
        savedRes = data.result;
        progress = data.progress;
      }
    } catch {
      // Still display local metrics cleanly on network hiccup
    }

    if (resultCard) {
      resultCard.classList.remove("d-none");
      const rSpeed = document.getElementById("resultSpeedWpm");
      const rAcc = document.getElementById("resultAccuracyPct");
      const rErrList = document.getElementById("resultCommonErrorsList");
      if (rSpeed) rSpeed.textContent = `${savedRes.wpm} WPM (${savedRes.cpm || metrics.cpm} CPM)`;
      if (rAcc) rAcc.textContent = `${savedRes.accuracy}%`;
      if (rErrList) {
        const errs = savedRes.common_errors || metrics.commonErrors || [];
        rErrList.innerHTML = errs.length
          ? errs.map((e) => `<li>${escapeHtml(e.label)}</li>`).join("")
          : "<li>Zero character errors — clean run!</li>";
      }
    }

    if (progress) {
      const bestEl = document.getElementById("typingBestWpm");
      const impEl = document.getElementById("typingWpmImprovement");
      const cntEl = document.getElementById("typingAttemptsCount");
      if (bestEl) bestEl.textContent = `${progress.best_wpm} WPM`;
      if (impEl) {
        const sign = progress.wpm_improvement >= 0 ? "+" : "";
        impEl.textContent = `${sign}${progress.wpm_improvement} WPM`;
      }
      if (cntEl) cntEl.textContent = String(progress.total_attempts);
    }

    announce(
      `Typing test finished. Speed ${metrics.wpm} words per minute, accuracy ${metrics.accuracy} percent, ${metrics.errorCount} errors.`
    );
  }

  function startTest() {
    if (testRunning) return;
    if (testFinished) resetTest(false);
    testRunning = true;
    if (btnFinish) btnFinish.disabled = false;
    typingInput.disabled = false;
    typingInput.focus();
    announce(`Test started. ${remainingSeconds} seconds remaining.`);

    timerHandle = setInterval(() => {
      elapsedSeconds += 1;
      remainingSeconds = Math.max(0, remainingSeconds - 1);
      if (timerEl) timerEl.textContent = formatTime(remainingSeconds);

      const live = computeTypingMetrics(activePassage.text, typingInput.value, Math.max(1, elapsedSeconds));
      if (wpmEl) wpmEl.textContent = `${live.wpm} WPM`;
      if (accEl) accEl.textContent = `${live.accuracy}%`;
      if (errsEl) errsEl.textContent = String(live.errorCount);

      if (remainingSeconds <= 0) {
        finishAndSave();
      }
    }, 1000);
  }

  function blockPaste(evt) {
    if (!isBlockedPasteAction(evt)) return false;
    if (typeof evt.preventDefault === "function") evt.preventDefault();
    pasteAttemptsBlocked += 1;
    if (pasteNotice) {
      pasteNotice.classList.remove("d-none");
      pasteNotice.textContent = `Paste is disabled during the typing test (blocked ${pasteAttemptsBlocked}x). Type characters directly.`;
    }
    announce("Paste blocked. Please type the passage directly.");
    return true;
  }

  typingInput.addEventListener("paste", blockPaste);
  typingInput.addEventListener("drop", blockPaste);
  typingInput.addEventListener("beforeinput", (evt) => {
    if (evt.inputType === "insertFromPaste" || evt.inputType === "insertFromDrop") {
      blockPaste(evt);
    }
  });
  typingInput.addEventListener("keydown", (evt) => {
    if (blockPaste(evt)) return;
    if (evt.key === "Backspace") {
      backspaceCount += 1;
    }
    if (evt.key === "Escape") {
      evt.preventDefault();
      resetTest(true);
    }
  });
  typingInput.addEventListener("input", () => {
    if (!testRunning && !testFinished && typingInput.value.length > 0) {
      startTest();
    }
    renderPassageState();
    const metrics = computeTypingMetrics(
      activePassage.text,
      typingInput.value,
      Math.max(1, elapsedSeconds)
    );
    if (wpmEl) wpmEl.textContent = `${metrics.wpm} WPM`;
    if (accEl) accEl.textContent = `${metrics.accuracy}%`;
    if (errsEl) errsEl.textContent = String(metrics.errorCount);
    if (metrics.isCompleted && testRunning) {
      finishAndSave();
    }
  });

  if (btnStart) btnStart.addEventListener("click", startTest);
  if (btnReset) btnReset.addEventListener("click", () => resetTest(true));
  if (btnFinish) btnFinish.addEventListener("click", finishAndSave);

  if (lengthSelect) {
    lengthSelect.addEventListener("change", () => {
      const cat = lengthSelect.value;
      const filtered =
        cat === "all"
          ? allPassages
          : allPassages.filter((p) => p.length_category === cat);
      if (passageSelect) {
        passageSelect.innerHTML = filtered
          .map(
            (p) =>
              `<option value="${escapeHtml(p.id)}">${escapeHtml(p.title)} (${escapeHtml(p.length_category)} • ${p.word_count}w)</option>`
          )
          .join("");
      }
      if (filtered.length > 0) {
        activePassage = filtered[0];
        resetTest(false);
      }
    });
  }

  if (passageSelect) {
    passageSelect.addEventListener("change", () => {
      const found = allPassages.find((p) => p.id === passageSelect.value);
      if (found) {
        activePassage = found;
        resetTest(false);
      }
    });
  }

  resetTest(false);
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initTypingTest);
  } else {
    initTypingTest();
  }
}
