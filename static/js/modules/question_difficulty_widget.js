function readCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") || "" : "";
}

function createEl(tag, className, text) {
  const el = document.createElement(tag);
  if (className) {
    el.className = className;
  }
  if (text !== undefined) {
    el.textContent = text;
  }
  return el;
}

const RATING_CHOICES = [
  { key: "too_easy", label: "Too Easy" },
  { key: "about_right", label: "About Right" },
  { key: "too_hard", label: "Too Hard" },
];

/**
 * Mounts post-answer difficulty rating controls inside `containerEl`.
 * Displays current calibrated difficulty and confidence, and posts to `/api/question-difficulty/rate`.
 */
export function mountDifficultyFeedbackWidget(containerEl, question) {
  if (!containerEl || !question || !question.id) {
    return;
  }
  const existing = containerEl.querySelector(".question-difficulty-feedback-widget");
  if (existing) {
    existing.remove();
  }

  const cal = question.calibration || {};
  const displayed = cal.displayed_difficulty || question.displayed_difficulty || question.difficulty || "Medium";
  const confLabel = cal.confidence_label || question.difficulty_confidence_label || "Low confidence (0% · 0 ratings)";

  const wrap = createEl(
    "div",
    "question-difficulty-feedback-widget mt-3 pt-2 border-top d-flex flex-wrap justify-content-between align-items-center gap-2"
  );
  wrap.dataset.questionId = String(question.id);

  const left = createEl("div", "small text-muted d-flex flex-wrap align-items-center gap-2");
  left.appendChild(createEl("span", "fw-semibold text-dark", "How did this difficulty feel?"));
  const badge = createEl(
    "span",
    "badge bg-light text-secondary border qdf-confidence-badge",
    `Level: ${displayed} · ${confLabel}`
  );
  left.appendChild(badge);
  wrap.appendChild(left);

  const btnGroup = createEl("div", "btn-group btn-group-sm");
  btnGroup.setAttribute("role", "group");
  btnGroup.setAttribute("aria-label", "Rate question difficulty after answering");

  const statusText = createEl("span", "small text-muted ms-2 qdf-status-msg", "");

  RATING_CHOICES.forEach(({ key, label }) => {
    const btn = createEl("button", "btn btn-outline-secondary qdf-rate-btn", label);
    btn.type = "button";
    btn.dataset.rating = key;
    btn.addEventListener("click", async () => {
      const buttons = btnGroup.querySelectorAll(".qdf-rate-btn");
      buttons.forEach((b) => {
        b.disabled = true;
      });
      statusText.textContent = "Saving...";

      try {
        const resp = await fetch("/api/question-difficulty/rate", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(readCsrfToken() ? { "X-CSRFToken": readCsrfToken() } : {}),
          },
          body: JSON.stringify({
            question_id: question.id,
            rating: key,
            nominal_difficulty: question.nominal_difficulty || question.difficulty || "Medium",
            answered: true,
          }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || !data.success) {
          statusText.textContent = data.message || "Could not save rating.";
          return;
        }

        buttons.forEach((b) => {
          b.classList.toggle("active", b.dataset.rating === key);
          b.classList.toggle("btn-primary", b.dataset.rating === key);
          b.classList.toggle("btn-outline-secondary", b.dataset.rating !== key);
        });

        const updatedCal = data.calibration;
        if (updatedCal) {
          question.calibration = updatedCal;
          badge.textContent = `Level: ${updatedCal.displayed_difficulty} · ${updatedCal.confidence_label}`;
          statusText.textContent = "Thanks — difficulty feedback recorded.";
        }
      } catch {
        statusText.textContent = "Network error saving rating.";
      } finally {
        buttons.forEach((b) => {
          b.disabled = false;
        });
      }
    });
    btnGroup.appendChild(btn);
  });

  const right = createEl("div", "d-flex flex-wrap align-items-center gap-1");
  right.appendChild(btnGroup);
  right.appendChild(statusText);
  wrap.appendChild(right);

  containerEl.appendChild(wrap);
}

if (typeof window !== "undefined") {
  window.QuestionDifficultyWidget = { mount: mountDifficultyFeedbackWidget };
}
