(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.MockAssessmentEngine = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  function formatMMSS(totalSeconds) {
    var s = Math.max(0, Math.floor(Number(totalSeconds) || 0));
    var mins = Math.floor(s / 60);
    var secs = s % 60;
    return (mins < 10 ? "0" : "") + mins + ":" + (secs < 10 ? "0" : "") + secs;
  }

  function createSessionState(assessment) {
    var sections = (assessment.sections || []).map(function (sec, idx) {
      var duration = Math.max(10, Number(sec.duration_seconds) || 60);
      return {
        section_index: typeof sec.section_index === "number" ? sec.section_index : idx,
        section_id: sec.section_id,
        title: sec.title,
        duration_seconds: duration,
        remaining_seconds: duration,
        time_used_seconds: 0,
        closed: false,
        closed_reason: null,
        answers: {},
        questions: Array.isArray(sec.questions) ? sec.questions : []
      };
    });

    return {
      assessment_id: assessment.assessment_id,
      pattern_id: assessment.pattern_id,
      company_name: assessment.company_name,
      title: assessment.title || assessment.company_name,
      allow_pause: Boolean(assessment.allow_pause),
      allow_back_navigation: Boolean(assessment.allow_back_navigation),
      currentSectionIndex: 0,
      currentQuestionIndex: 0,
      paused: false,
      submitted: false,
      sections: sections
    };
  }

  function togglePause(state) {
    if (!state || state.submitted) {
      return { ok: false, reason: "already_submitted" };
    }
    if (!state.allow_pause) {
      return { ok: false, reason: "pause_not_allowed", paused: false };
    }
    state.paused = !state.paused;
    return { ok: true, paused: state.paused };
  }

  function setAnswer(state, questionId, optionIndex) {
    if (!state || state.submitted || state.paused) {
      return { ok: false, reason: "inactive" };
    }
    var sec = state.sections[state.currentSectionIndex];
    if (!sec || sec.closed) {
      return { ok: false, reason: "section_closed" };
    }
    sec.answers[String(questionId)] = Number(optionIndex);
    return { ok: true, section_id: sec.section_id, question_id: String(questionId), option_index: Number(optionIndex) };
  }

  function canNavigateToSection(state, targetIndex) {
    if (!state || !Array.isArray(state.sections)) {
      return { allowed: false, reason: "invalid_state" };
    }
    if (typeof targetIndex !== "number" || targetIndex < 0 || targetIndex >= state.sections.length) {
      return { allowed: false, reason: "out_of_bounds" };
    }
    var target = state.sections[targetIndex];
    if (target.closed && !state.allow_back_navigation) {
      return { allowed: false, reason: "closed_section_locked" };
    }
    if (state.paused) {
      return { allowed: false, reason: "paused" };
    }
    return { allowed: true };
  }

  function _findNextOpenSection(state, fromIndex) {
    var i;
    for (i = fromIndex + 1; i < state.sections.length; i += 1) {
      if (!state.sections[i].closed) {
        return i;
      }
    }
    for (i = 0; i < fromIndex; i += 1) {
      if (!state.sections[i].closed) {
        return i;
      }
    }
    return -1;
  }

  function navigateToSection(state, targetIndex) {
    var check = canNavigateToSection(state, targetIndex);
    if (!check.allowed) {
      return { ok: false, reason: check.reason };
    }
    var current = state.sections[state.currentSectionIndex];
    if (current && targetIndex !== state.currentSectionIndex && !state.allow_back_navigation) {
      current.closed = true;
      if (!current.closed_reason) {
        current.closed_reason = "left_section";
      }
    }
    state.currentSectionIndex = targetIndex;
    state.currentQuestionIndex = 0;
    return { ok: true, currentSectionIndex: targetIndex };
  }

  function closeCurrentSection(state, reason) {
    if (!state || state.submitted) {
      return { ok: false, allClosed: true };
    }
    var sec = state.sections[state.currentSectionIndex];
    if (sec && !sec.closed) {
      sec.closed = true;
      sec.closed_reason = reason || "manual_close";
    }
    var nextIdx = _findNextOpenSection(state, state.currentSectionIndex);
    if (nextIdx === -1) {
      return { ok: true, allClosed: true, currentSectionIndex: state.currentSectionIndex };
    }
    state.currentSectionIndex = nextIdx;
    state.currentQuestionIndex = 0;
    return { ok: true, allClosed: false, currentSectionIndex: nextIdx };
  }

  function tickTimer(state) {
    if (!state || state.paused || state.submitted) {
      return { event: "noop" };
    }
    var sec = state.sections[state.currentSectionIndex];
    if (!sec || sec.closed) {
      return { event: "noop" };
    }
    if (sec.remaining_seconds > 0) {
      sec.remaining_seconds -= 1;
      sec.time_used_seconds = Math.min(sec.duration_seconds, sec.time_used_seconds + 1);
    }
    if (sec.remaining_seconds <= 0) {
      var timedOutId = sec.section_id;
      var closedRes = closeCurrentSection(state, "timeout");
      if (closedRes.allClosed) {
        return { event: "auto_submit", timed_out_section: timedOutId };
      }
      return {
        event: "section_timeout_advance",
        timed_out_section: timedOutId,
        next_section_index: closedRes.currentSectionIndex
      };
    }
    return { event: "tick", remaining_seconds: sec.remaining_seconds, section_id: sec.section_id };
  }

  function buildSubmissionPayload(state) {
    var submissions = {};
    (state.sections || []).forEach(function (sec) {
      submissions[sec.section_id] = {
        answers: sec.answers || {},
        time_used_seconds: Number(sec.time_used_seconds || 0),
        closed_reason: sec.closed_reason || "submitted"
      };
    });
    return {
      assessment_id: state.assessment_id,
      section_submissions: submissions
    };
  }

  function initDomController() {
    if (typeof document === "undefined") {
      return;
    }
    var root = document.getElementById("mockAssessmentApp");
    if (!root) {
      return;
    }

    var patternsEl = document.getElementById("mockPatternsJson");
    var patterns = [];
    try {
      patterns = JSON.parse((patternsEl && patternsEl.textContent) || "[]");
    } catch (_err) {
      patterns = [];
    }

    var patternSelect = document.getElementById("patternSelect");
    var patternPreview = document.getElementById("patternPreviewBox");
    var startBtn = document.getElementById("startMockAssessmentBtn");
    var setupCard = document.getElementById("mockSetupCard");
    var examWorkspace = document.getElementById("mockExamWorkspace");
    var resultsCard = document.getElementById("mockExamResults");
    var pauseBtn = document.getElementById("pauseExamBtn");
    var pausedBanner = document.getElementById("pausedOverlayBanner");
    var sectionTimerBadge = document.getElementById("sectionTimerBadge");
    var totalTimerBadge = document.getElementById("totalTimerBadge");
    var sectionNavList = document.getElementById("sectionNavList");
    var activeSectionTitle = document.getElementById("activeSectionTitle");
    var activeRuleSummary = document.getElementById("activeRuleSummary");
    var questionCounter = document.getElementById("questionCounterBadge");
    var questionCard = document.getElementById("questionRenderArea");
    var prevQBtn = document.getElementById("prevQuestionBtn");
    var nextQBtn = document.getElementById("nextQuestionBtn");
    var closeSectionBtn = document.getElementById("closeSectionBtn");
    var submitExamBtn = document.getElementById("submitExamBtn");
    var alertBox = document.getElementById("mockAssessmentAlert");

    var activeState = null;
    var timerHandle = null;

    function showAlert(msg, level) {
      if (!alertBox) return;
      alertBox.className = "alert alert-" + (level || "info") + " mt-3";
      alertBox.textContent = msg;
      alertBox.classList.remove("d-none");
    }

    function clearAlert() {
      if (alertBox) {
        alertBox.classList.add("d-none");
        alertBox.textContent = "";
      }
    }

    function persistDraftToBrowser(state) {
      if (!state || !state.assessment_id || typeof sessionStorage === "undefined") return;
      try {
        sessionStorage.setItem("moa_draft_" + state.assessment_id, JSON.stringify(state));
      } catch (_e) {}
    }

    function clearDraftFromBrowser(assessmentId) {
      if (!assessmentId || typeof sessionStorage === "undefined") return;
      try {
        sessionStorage.removeItem("moa_draft_" + assessmentId);
      } catch (_e) {}
    }

    function findSelectedPattern() {
      var pid = patternSelect ? patternSelect.value : "generic_oa";
      return (
        patterns.find(function (p) {
          return p.pattern_id === pid;
        }) || patterns[0]
      );
    }

    function renderPatternPreview() {
      if (!patternPreview) return;
      var pat = findSelectedPattern();
      if (!pat) return;
      var pauseBadge = pat.allow_pause
        ? '<span class="badge bg-success-subtle text-success border border-success-subtle me-2">Pause Allowed</span>'
        : '<span class="badge bg-danger-subtle text-danger border border-danger-subtle me-2">No Pause</span>';
      var navBadge = pat.allow_back_navigation
        ? '<span class="badge bg-success-subtle text-success border border-success-subtle">Section Re-entry Allowed</span>'
        : '<span class="badge bg-warning-subtle text-dark border border-warning-subtle">Closed Sections Locked</span>';

      var rows = (pat.sections || [])
        .map(function (s, idx) {
          return (
            '<div class="d-flex justify-content-between align-items-center py-2 border-bottom small">' +
            '<span><strong>' + (idx + 1) + ". " + escapeHtml(s.title) + "</strong> (" + s.question_count + " Qs)</span>" +
            '<span class="text-muted font-monospace">' + formatMMSS(s.duration_seconds) + "</span>" +
            "</div>"
          );
        })
        .join("");

      patternPreview.innerHTML =
        '<div class="mb-2">' + pauseBadge + navBadge + "</div>" +
        '<p class="small text-muted mb-3">' + escapeHtml(pat.description || "") + "</p>" +
        '<div class="bg-light rounded p-3">' + rows +
        '<div class="d-flex justify-content-between pt-2 fw-bold small">' +
        "<span>Total: " + pat.total_questions + " Questions</span>" +
        '<span class="font-monospace">Total Time: ' + formatMMSS(pat.total_duration_seconds) + "</span>" +
        "</div></div>";
    }

    function escapeHtml(str) {
      return String(str || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function computeTotalRemaining(state) {
      return state.sections.reduce(function (acc, s) {
        return acc + (s.closed ? 0 : s.remaining_seconds);
      }, 0);
    }

    function renderWorkspace() {
      if (!activeState) return;
      var sec = activeState.sections[activeState.currentSectionIndex];
      if (!sec) return;

      if (activeSectionTitle) {
        activeSectionTitle.textContent = sec.title + " (" + activeState.company_name + ")";
      }
      if (activeRuleSummary) {
        activeRuleSummary.textContent =
          (activeState.allow_pause ? "Pause allowed" : "Strict: Pause disabled") +
          " | " +
          (activeState.allow_back_navigation ? "Free section switching" : "Strict: No returning to closed sections");
      }

      if (pauseBtn) {
        if (activeState.allow_pause) {
          pauseBtn.classList.remove("d-none");
          pauseBtn.disabled = false;
          pauseBtn.innerHTML = activeState.paused
            ? '<i class="fa-solid fa-play me-1"></i> Resume'
            : '<i class="fa-solid fa-pause me-1"></i> Pause';
        } else {
          pauseBtn.classList.add("d-none");
          pauseBtn.disabled = true;
        }
      }
      if (pausedBanner) {
        pausedBanner.classList.toggle("d-none", !activeState.paused);
      }

      if (sectionTimerBadge) {
        sectionTimerBadge.textContent = "Section: " + formatMMSS(sec.remaining_seconds);
        sectionTimerBadge.className =
          sec.remaining_seconds <= 30
            ? "badge bg-danger fs-6 font-monospace px-3 py-2"
            : "badge bg-primary fs-6 font-monospace px-3 py-2";
      }
      if (totalTimerBadge) {
        totalTimerBadge.textContent = "Remaining: " + formatMMSS(computeTotalRemaining(activeState));
      }

      if (sectionNavList) {
        sectionNavList.innerHTML = activeState.sections
          .map(function (s, idx) {
            var check = canNavigateToSection(activeState, idx);
            var answeredCount = Object.keys(s.answers || {}).length;
            var isActive = idx === activeState.currentSectionIndex;
            var cls = isActive
              ? "btn btn-primary btn-sm text-start w-100 mb-2"
              : s.closed && !activeState.allow_back_navigation
              ? "btn btn-outline-secondary btn-sm text-start w-100 mb-2 disabled opacity-50"
              : "btn btn-outline-primary btn-sm text-start w-100 mb-2";
            var lockTag = s.closed
              ? !activeState.allow_back_navigation
                ? " [Locked]"
                : " [Done]"
              : "";
            return (
              '<button type="button" class="' + cls + '" data-sec-idx="' + idx + '" ' +
              (!check.allowed && !isActive ? "disabled" : "") + ">" +
              '<div class="d-flex justify-content-between align-items-center">' +
              "<span>" + (idx + 1) + ". " + escapeHtml(s.title) + escapeHtml(lockTag) + "</span>" +
              '<span class="badge bg-light text-dark">' + answeredCount + "/" + s.questions.length + "</span>" +
              "</div></button>"
            );
          })
          .join("");

        Array.prototype.forEach.call(sectionNavList.querySelectorAll("button[data-sec-idx]"), function (btn) {
          btn.addEventListener("click", function () {
            var targetIdx = Number(btn.getAttribute("data-sec-idx"));
            var res = navigateToSection(activeState, targetIdx);
            if (!res.ok) {
              showAlert("Navigation blocked by assessment rules (" + res.reason + ").", "warning");
              return;
            }
            clearAlert();
            persistDraftToBrowser(activeState);
            renderWorkspace();
          });
        });
      }

      var q = sec.questions[activeState.currentQuestionIndex];
      if (questionCounter) {
        questionCounter.textContent =
          "Question " + (activeState.currentQuestionIndex + 1) + " of " + sec.questions.length;
      }

      if (questionCard && q) {
        if (activeState.paused) {
          questionCard.innerHTML = '<div class="text-center text-muted py-5">Assessment paused. Click Resume to continue.</div>';
        } else {
          var selected = sec.answers[String(q.id)];
          var optsHtml = (q.options || [])
            .map(function (optText, optIdx) {
              var checkedAttr = selected === optIdx ? "checked" : "";
              return (
                '<label class="list-group-item list-group-item-action d-flex align-items-center gap-2 py-3">' +
                '<input class="form-check-input me-2" type="radio" name="moa_q_' + escapeHtml(q.id) +
                '" value="' + optIdx + '" ' + checkedAttr + ">" +
                "<span>" + escapeHtml(optText) + "</span>" +
                "</label>"
              );
            })
            .join("");

          questionCard.innerHTML =
            '<div class="mb-2"><span class="badge bg-light text-dark border">' + escapeHtml(q.topic || sec.title) + "</span></div>" +
            '<h5 class="fw-semibold mb-3">' + escapeHtml(q.prompt) + "</h5>" +
            '<div class="list-group">' + optsHtml + "</div>";

          Array.prototype.forEach.call(questionCard.querySelectorAll('input[type="radio"]'), function (inp) {
            inp.addEventListener("change", function () {
              setAnswer(activeState, q.id, Number(inp.value));
              persistDraftToBrowser(activeState);
              renderWorkspace();
            });
          });
        }
      }

      if (prevQBtn) {
        prevQBtn.disabled = activeState.paused || activeState.currentQuestionIndex <= 0;
      }
      if (nextQBtn) {
        nextQBtn.disabled = activeState.paused || activeState.currentQuestionIndex >= sec.questions.length - 1;
      }
    }

    function stopTimer() {
      if (timerHandle) {
        clearInterval(timerHandle);
        timerHandle = null;
      }
    }

    function renderResults(result) {
      stopTimer();
      if (examWorkspace) examWorkspace.classList.add("d-none");
      if (resultsCard) {
        resultsCard.classList.remove("d-none");
        var secRows = (result.sections || result.section_summary || [])
          .map(function (sec) {
            return (
              "<tr>" +
              "<td><strong>" + escapeHtml(sec.title) + "</strong></td>" +
              "<td>" + sec.correct + " / " + sec.total + "</td>" +
              "<td>" + sec.accuracy_pct + "%</td>" +
              '<td class="font-monospace">' + formatMMSS(sec.time_used_seconds) + "</td>" +
              '<td><span class="badge bg-secondary-subtle text-dark">' + escapeHtml(sec.closed_reason) + "</span></td>" +
              "</tr>"
            );
          })
          .join("");

        resultsCard.innerHTML =
          '<div class="card border-0 shadow-sm p-4">' +
          '<div class="d-flex flex-wrap justify-content-between align-items-center mb-3 pb-3 border-bottom">' +
          '<div><h4 class="fw-bold text-success mb-1">Assessment Completed: ' + escapeHtml(result.company_name) + "</h4>" +
          '<p class="text-muted small mb-0">Overall Score: <strong>' + result.overall_score_pct + '%</strong> (' +
          result.total_correct + "/" + result.total_questions + " correct) &middot; Total Time Used: " +
          '<span class="font-monospace">' + formatMMSS(result.total_time_used_seconds) + "</span></p></div>" +
          '<button type="button" id="retakeAnotherBtn" class="btn btn-outline-primary btn-sm">Take Another Assessment</button>' +
          "</div>" +
          '<div class="table-responsive"><table class="table table-hover align-middle">' +
          '<thead class="table-light"><tr><th>Section</th><th>Score</th><th>Accuracy</th><th>Time Used</th><th>Close Mode</th></tr></thead>' +
          "<tbody>" + secRows + "</tbody></table></div></div>";

        var retakeBtn = document.getElementById("retakeAnotherBtn");
        if (retakeBtn) {
          retakeBtn.addEventListener("click", function () {
            resultsCard.classList.add("d-none");
            if (setupCard) setupCard.classList.remove("d-none");
          });
        }
      }
      refreshHistory();
    }

    function submitActiveAssessment(reason) {
      if (!activeState || activeState.submitted) return;
      activeState.submitted = true;
      stopTimer();
      var payload = buildSubmissionPayload(activeState);

      fetch("/api/mock-assessment/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      })
        .then(function (resp) {
          return resp.json().then(function (data) {
            return { ok: resp.ok, data: data };
          });
        })
        .then(function (res) {
          if (!res.ok) {
            activeState.submitted = false;
            showAlert(res.data.message || "Submission failed.", "danger");
            return;
          }
          clearDraftFromBrowser(activeState.assessment_id);
          if (reason === "timeout") {
            showAlert("Final section timer ended — assessment was auto-submitted.", "info");
          } else {
            clearAlert();
          }
          renderResults(res.data.result);
        })
        .catch(function () {
          activeState.submitted = false;
          showAlert("Network error while submitting assessment.", "danger");
        });
    }

    var historyRequestGuard =
      window.SkeletonLoader && typeof window.SkeletonLoader.createRequestGuard === "function"
        ? window.SkeletonLoader.createRequestGuard()
        : null;

    function refreshHistory() {
      var tbody = document.getElementById("mockHistoryTableBody");
      if (!tbody) return;
      var req = historyRequestGuard ? historyRequestGuard.next() : null;
      if (window.SkeletonLoader) {
        window.SkeletonLoader.show(tbody, "table", {
          rows: 3,
          cols: 4,
          tableBodyMode: true,
          label: "Loading mock assessment history...",
        });
      }
      fetch("/api/mock-assessment/history", {
        signal: req ? req.signal : undefined,
      })
        .then(function (r) {
          if (!r.ok) {
            throw new Error("HTTP " + r.status);
          }
          return r.json();
        })
        .then(function (data) {
          if (req && !req.isCurrent()) return;
          if (window.SkeletonLoader) {
            window.SkeletonLoader.hide(tbody);
          }
          if (!data || !Array.isArray(data.attempts)) {
            throw new Error("Invalid response");
          }
          if (data.attempts.length === 0) {
            if (window.SkeletonLoader) {
              window.SkeletonLoader.showEmpty(
                tbody,
                "No submitted mock assessments yet.",
                { cols: 4, tableBodyMode: true }
              );
            } else {
              tbody.innerHTML = '<tr><td colspan="4" class="text-muted text-center py-3">No submitted mock assessments yet.</td></tr>';
            }
            return;
          }
          tbody.innerHTML = data.attempts
            .map(function (a) {
              return (
                "<tr>" +
                "<td><strong>" + escapeHtml(a.company_name) + "</strong></td>" +
                "<td>" + a.total_correct + "/" + a.total_questions + " (" + a.overall_score_pct + "%)</td>" +
                '<td class="font-monospace">' + formatMMSS(a.total_time_used_seconds) + "</td>" +
                '<td class="small text-muted">' + escapeHtml((a.submitted_at || "").slice(0, 16).replace("T", " ")) + "</td>" +
                "</tr>"
              );
            })
            .join("");
        })
        .catch(function (err) {
          if ((req && !req.isCurrent()) || (err && err.name === "AbortError")) return;
          if (window.SkeletonLoader) {
            window.SkeletonLoader.showError(
              tbody,
              "Unable to load mock assessment history. Please try again.",
              refreshHistory,
              { cols: 4, tableBodyMode: true }
            );
          }
        });
    }

    if (patternSelect) {
      patternSelect.addEventListener("change", renderPatternPreview);
      renderPatternPreview();
    }

    if (startBtn) {
      startBtn.addEventListener("click", function () {
        clearAlert();
        var pid = patternSelect ? patternSelect.value : "generic_oa";
        fetch("/api/mock-assessment/start", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pattern_id: pid })
        })
          .then(function (resp) {
            return resp.json().then(function (data) {
              return { ok: resp.ok, status: resp.status, data: data };
            });
          })
          .then(function (res) {
            if (!res.ok) {
              if (res.status === 401) {
                showAlert("Please sign in to start and save a private mock assessment.", "warning");
              } else {
                showAlert(res.data.message || "Could not start mock assessment.", "danger");
              }
              return;
            }
            activeState = createSessionState(res.data.assessment);
            persistDraftToBrowser(activeState);
            if (setupCard) setupCard.classList.add("d-none");
            if (resultsCard) resultsCard.classList.add("d-none");
            if (examWorkspace) examWorkspace.classList.remove("d-none");
            renderWorkspace();

            stopTimer();
            timerHandle = setInterval(function () {
              var ev = tickTimer(activeState);
              if (ev.event === "auto_submit") {
                submitActiveAssessment("timeout");
                return;
              }
              if (ev.event === "section_timeout_advance") {
                showAlert("Section timer ended; moved to the next section.", "warning");
              }
              persistDraftToBrowser(activeState);
              renderWorkspace();
            }, 1000);
          })
          .catch(function () {
            showAlert("Network error starting assessment.", "danger");
          });
      });
    }

    if (pauseBtn) {
      pauseBtn.addEventListener("click", function () {
        if (!activeState) return;
        var res = togglePause(activeState);
        if (!res.ok) {
          showAlert("Pausing is disabled for this company assessment pattern.", "warning");
          return;
        }
        renderWorkspace();
      });
    }

    if (prevQBtn) {
      prevQBtn.addEventListener("click", function () {
        if (!activeState || activeState.currentQuestionIndex <= 0) return;
        activeState.currentQuestionIndex -= 1;
        renderWorkspace();
      });
    }

    if (nextQBtn) {
      nextQBtn.addEventListener("click", function () {
        if (!activeState) return;
        var sec = activeState.sections[activeState.currentSectionIndex];
        if (sec && activeState.currentQuestionIndex < sec.questions.length - 1) {
          activeState.currentQuestionIndex += 1;
          renderWorkspace();
        }
      });
    }

    if (closeSectionBtn) {
      closeSectionBtn.addEventListener("click", function () {
        if (!activeState) return;
        var res = closeCurrentSection(activeState, "manual_close");
        if (res.allClosed) {
          submitActiveAssessment("manual");
          return;
        }
        persistDraftToBrowser(activeState);
        renderWorkspace();
      });
    }

    if (submitExamBtn) {
      submitExamBtn.addEventListener("click", function () {
        submitActiveAssessment("manual");
      });
    }
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", initDomController);
    } else {
      initDomController();
    }
  }

  return {
    formatMMSS: formatMMSS,
    createSessionState: createSessionState,
    togglePause: togglePause,
    setAnswer: setAnswer,
    canNavigateToSection: canNavigateToSection,
    navigateToSection: navigateToSection,
    closeCurrentSection: closeCurrentSection,
    tickTimer: tickTimer,
    buildSubmissionPayload: buildSubmissionPayload
  };
});
