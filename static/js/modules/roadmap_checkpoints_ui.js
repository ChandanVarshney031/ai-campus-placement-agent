import {
  normalizeMissedResources,
  summarizeCheckpointResult,
  validateCheckpointAnswers,
} from "./roadmap_checkpoints.js";

function readCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") || "" : "";
}

function createTextEl(tag, className, text) {
  const el = document.createElement(tag);
  if (className) {
    el.className = className;
  }
  el.textContent = text;
  return el;
}

function renderCheckpointResult(panel, result) {
  const badgeEl = panel.querySelector(".checkpoint-status-badge");
  const resultBox = panel.querySelector(".checkpoint-result-box");
  const toggleBtn = panel.querySelector(".btn-toggle-week-checkpoint");

  const summary = summarizeCheckpointResult(result.score, result.total_questions);

  if (badgeEl) {
    badgeEl.className = `badge checkpoint-status-badge ${
      summary.passed ? "bg-success" : "bg-warning text-dark"
    }`;
    badgeEl.textContent = summary.badgeLabel;
  }

  if (toggleBtn) {
    toggleBtn.textContent = "Retake Checkpoint";
  }

  if (!resultBox) {
    return;
  }

  resultBox.innerHTML = "";
  resultBox.classList.remove("d-none");

  const recAlert = createTextEl(
    "div",
    `alert py-2 px-3 small mb-2 ${summary.passed ? "alert-success" : "alert-warning"}`,
    result.recommendation_message || ""
  );
  resultBox.appendChild(recAlert);

  const missed = Array.isArray(result.missed_questions) ? result.missed_questions : [];
  if (missed.length > 0) {
    const heading = createTextEl(
      "div",
      "small fw-semibold text-dark mb-2",
      `Review Missed Questions & Linked Resources (${missed.length}):`
    );
    resultBox.appendChild(heading);

    const listWrap = createTextEl("div", "vstack gap-2", "");
    missed.forEach((m) => {
      const card = createTextEl("div", "border rounded p-2 bg-light small", "");
      card.appendChild(createTextEl("div", "fw-semibold text-dark mb-1", m.question || ""));
      if (m.correct_answer) {
        card.appendChild(
          createTextEl("div", "text-success mb-1", `Correct answer: ${m.correct_answer}`)
        );
      }
      if (m.explanation) {
        card.appendChild(createTextEl("div", "text-muted mb-1", m.explanation));
      }

      const links = normalizeMissedResources(m.resources);
      if (links.length > 0) {
        const resRow = createTextEl("div", "d-flex flex-wrap align-items-center gap-2 mt-1", "");
        resRow.appendChild(createTextEl("span", "fw-semibold text-secondary", "Resources:"));
        links.forEach((res) => {
          const a = document.createElement("a");
          a.href = res.url;
          a.className = "badge bg-primary-subtle text-primary border text-decoration-none";
          if (/^https?:\/\//i.test(res.url)) {
            a.target = "_blank";
            a.rel = "noopener noreferrer";
          }
          a.textContent = res.title;
          resRow.appendChild(a);
        });
        card.appendChild(resRow);
      }
      listWrap.appendChild(card);
    });
    resultBox.appendChild(listWrap);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const panels = document.querySelectorAll(".roadmap-checkpoint-panel");
  if (!panels || panels.length === 0) {
    return;
  }

  panels.forEach((panel) => {
    const toggleBtn = panel.querySelector(".btn-toggle-week-checkpoint");
    const quizForm = panel.querySelector(".checkpoint-quiz-form");
    const feedbackEl = panel.querySelector(".checkpoint-form-alert");

    if (toggleBtn && quizForm) {
      toggleBtn.addEventListener("click", () => {
        const willShow = quizForm.classList.contains("d-none");
        quizForm.classList.toggle("d-none", !willShow);
        toggleBtn.setAttribute("aria-expanded", String(willShow));
      });
    }

    if (quizForm) {
      quizForm.addEventListener("submit", async (evt) => {
        evt.preventDefault();
        if (feedbackEl) {
          feedbackEl.className = "alert d-none checkpoint-form-alert";
          feedbackEl.textContent = "";
        }

        let questionIds = [];
        let skills = [];
        try {
          questionIds = JSON.parse(panel.getAttribute("data-question-ids") || "[]");
        } catch {
          questionIds = [];
        }
        try {
          skills = JSON.parse(panel.getAttribute("data-skills") || "[]");
        } catch {
          skills = [];
        }

        const answersMap = {};
        questionIds.forEach((qid) => {
          const checked = quizForm.querySelector(
            `input[data-question-id="${CSS.escape(String(qid))}"]:checked`
          );
          answersMap[qid] = checked ? checked.value : null;
        });

        const validation = validateCheckpointAnswers(questionIds, answersMap);
        if (!validation.complete) {
          if (feedbackEl) {
            feedbackEl.className = "alert alert-warning py-2 small checkpoint-form-alert";
            feedbackEl.textContent = "Please answer all 5 checkpoint questions before submitting.";
          }
          return;
        }

        const submitBtn = quizForm.querySelector(".btn-submit-week-checkpoint");
        if (submitBtn) {
          submitBtn.disabled = true;
        }

        try {
          const resp = await fetch("/api/roadmap/checkpoints/submit", {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              ...(readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {}),
            },
            body: JSON.stringify({
              analysis_id: panel.getAttribute("data-analysis-id") || "default",
              week_id: panel.getAttribute("data-week-id") || "",
              week_label: panel.getAttribute("data-week-label") || "",
              skills,
              question_ids: questionIds,
              answers: validation.normalized,
            }),
          });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok || !data.success) {
            if (feedbackEl) {
              feedbackEl.className = "alert alert-danger py-2 small checkpoint-form-alert";
              feedbackEl.textContent = data.message || "Unable to score checkpoint right now.";
            }
            return;
          }
          renderCheckpointResult(panel, data.result);
          quizForm.classList.add("d-none");
        } catch {
          if (feedbackEl) {
            feedbackEl.className = "alert alert-danger py-2 small checkpoint-form-alert";
            feedbackEl.textContent = "Network error while saving checkpoint result.";
          }
        } finally {
          if (submitBtn) {
            submitBtn.disabled = false;
          }
        }
      });
    }
  });
});
