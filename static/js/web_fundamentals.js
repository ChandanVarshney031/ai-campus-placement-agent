(function () {
  "use strict";

  function escapeTextHtml(text) {
    return String(text || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function filterQuestions(questions, topic, difficulty) {
    const cleanTopic = String(topic || "all").trim().toLowerCase();
    const cleanDiff = String(difficulty || "all").trim().toLowerCase();
    return (questions || []).filter((q) => {
      const qTopic = String(q.topic || "").toLowerCase();
      const qDiff = String(q.difficulty || "").toLowerCase();
      if (cleanTopic !== "all" && qTopic !== cleanTopic) {
        return false;
      }
      if (cleanDiff !== "all" && qDiff !== cleanDiff) {
        return false;
      }
      return true;
    });
  }

  function scoreQuizAnswers(questions, selectedMap) {
    const list = questions || [];
    const answers = selectedMap || {};
    let correctCount = 0;
    const details = list.map((q) => {
      const picked = answers[q.id];
      const selectedIndex = typeof picked === "number" ? picked : -1;
      const expectedIndex = Number(q.correct_index);
      const isCorrect = selectedIndex === expectedIndex;
      if (isCorrect) {
        correctCount += 1;
      }
      return {
        questionId: q.id,
        selectedIndex: selectedIndex,
        correctIndex: expectedIndex,
        isCorrect: isCorrect,
        modelAnswer: q.model_answer || "",
      };
    });
    const total = list.length;
    const percentage = total > 0 ? Math.round((correctCount / total) * 100) : 0;
    return {
      scoredWithoutAi: true,
      correctCount: correctCount,
      total: total,
      percentage: percentage,
      details: details,
    };
  }

  function tokenizeWords(text) {
    const matches = String(text || "")
      .toLowerCase()
      .match(/[a-z0-9_+#.-]+/g);
    return new Set(matches || []);
  }

  function evaluateExplainAloudNotes(question, explanationText) {
    const concepts = (question && question.key_concepts) || [];
    const lowerText = String(explanationText || "").toLowerCase();
    const words = tokenizeWords(lowerText);
    const matched = [];
    const missed = [];

    concepts.forEach((concept) => {
      const cLower = String(concept || "").toLowerCase();
      const tokens = Array.from(tokenizeWords(cLower)).filter((t) => t.length > 2);
      const hits = tokens.filter((tok) => words.has(tok)).length;
      const threshold = Math.max(1, Math.ceil(tokens.length / 2));
      if (cLower && (lowerText.includes(cLower) || (tokens.length > 0 && hits >= threshold))) {
        matched.push(concept);
      } else {
        missed.push(concept);
      }
    });

    const coveragePct =
      concepts.length > 0 ? Math.round((matched.length / concepts.length) * 100) : 0;
    return {
      scoredWithoutAi: true,
      matchedConcepts: matched,
      missedConcepts: missed,
      coveragePct: coveragePct,
      modelAnswer: (question && question.model_answer) || "",
    };
  }

  function initWebFundamentalsPage() {
    if (typeof document === "undefined") {
      return;
    }

    const bankEl = document.getElementById("wfQuestionBankJson");
    const topicsEl = document.getElementById("wfTopicsJson");
    const quizListEl = document.getElementById("wfQuizQuestionsList");
    if (!bankEl || !quizListEl) {
      return;
    }

    let allQuestions = [];
    let allTopics = [];
    try {
      allQuestions = JSON.parse(bankEl.textContent || "[]");
      allTopics = JSON.parse((topicsEl && topicsEl.textContent) || "[]");
    } catch (e) {
      allQuestions = [];
      allTopics = [];
    }

    const topicTitleMap = new Map();
    allTopics.forEach((t) => {
      if (t && t.key) {
        topicTitleMap.set(t.key, t.title || t.key);
      }
    });

    const topicButtons = Array.from(document.querySelectorAll(".wf-topic-btn"));
    const difficultySelect = document.getElementById("wfDifficultySelect");
    const visibleCountEl = document.getElementById("wfVisibleCount");
    const btnModeQuiz = document.getElementById("btnModeQuiz");
    const btnModeExplain = document.getElementById("btnModeExplain");
    const quizSection = document.getElementById("wfQuizSection");
    const explainSection = document.getElementById("wfExplainSection");
    const btnScoreQuiz = document.getElementById("btnScoreQuiz");
    const btnResetQuiz = document.getElementById("btnResetQuiz");
    const quizScoreBanner = document.getElementById("wfQuizScoreBanner");
    const liveRegion = document.getElementById("wfLiveAnnouncement");

    const explainTopicBadge = document.getElementById("wfExplainTopicBadge");
    const explainDiffBadge = document.getElementById("wfExplainDiffBadge");
    const explainCounter = document.getElementById("wfExplainCounter");
    const explainPrompt = document.getElementById("wfExplainPrompt");
    const explainInput = document.getElementById("wfExplainInput");
    const btnExplainVoice = document.getElementById("btnExplainVoiceInput");
    const btnCheckExplain = document.getElementById("btnCheckExplainAloud");
    const btnExplainPrev = document.getElementById("btnExplainPrev");
    const btnExplainNext = document.getElementById("btnExplainNext");
    const explainFeedbackBox = document.getElementById("wfExplainFeedbackBox");
    const explainCoverageBadge = document.getElementById("wfExplainCoverageBadge");
    const explainModelAnswer = document.getElementById("wfExplainModelAnswer");
    const explainConceptsRow = document.getElementById("wfExplainConceptsRow");

    let activeTopic = "all";
    const activeBtn = topicButtons.find((b) => b.classList.contains("active"));
    if (activeBtn && activeBtn.dataset.topic) {
      activeTopic = activeBtn.dataset.topic;
    }
    let activeDifficulty = difficultySelect ? difficultySelect.value : "all";
    let filteredQuestions = filterQuestions(allQuestions, activeTopic, activeDifficulty);
    let selectedAnswers = {};
    let explainIdx = 0;

    function announce(msg) {
      if (liveRegion) {
        liveRegion.textContent = msg;
      }
    }

    function difficultyBadgeClass(diff) {
      if (diff === "easy") {
        return "bg-success-subtle text-success border-success-subtle";
      }
      if (diff === "hard") {
        return "bg-danger-subtle text-danger border-danger-subtle";
      }
      return "bg-warning-subtle text-warning-emphasis border-warning-subtle";
    }

    function renderQuizList() {
      if (quizScoreBanner) {
        quizScoreBanner.classList.add("d-none");
        quizScoreBanner.innerHTML = "";
      }

      if (filteredQuestions.length === 0) {
        quizListEl.innerHTML =
          "<div class=\"alert alert-secondary rounded-4\">" +
          "No questions match this topic and difficulty filter.</div>";
        return;
      }

      const cardsHtml = filteredQuestions
        .map((q, idx) => {
          const tLabel = escapeTextHtml(topicTitleMap.get(q.topic) || q.topic);
          const diffLabel = escapeTextHtml(q.difficulty);
          const badgeCls = difficultyBadgeClass(q.difficulty);
          const chosen = selectedAnswers[q.id];
          const choicesHtml = (q.choices || [])
            .map((choiceText, cIdx) => {
              const inputId = `wf_q_${q.id}_opt_${cIdx}`;
              const checkedAttr = chosen === cIdx ? "checked" : "";
              return (
                "<div class=\"form-check mb-2\">" +
                `<input class="form-check-input wf-choice-radio" type="radio" ` +
                `name="wf_q_${escapeTextHtml(q.id)}" id="${escapeTextHtml(inputId)}" ` +
                `data-qid="${escapeTextHtml(q.id)}" value="${cIdx}" ${checkedAttr}>` +
                `<label class="form-check-label small" for="${escapeTextHtml(inputId)}">` +
                `${escapeTextHtml(choiceText)}</label>` +
                "</div>"
              );
            })
            .join("");

          const safeId = escapeTextHtml(q.id);
          return (
            `<article class="card border-0 shadow-sm rounded-4 p-3 p-md-4" id="wfCard_${safeId}">` +
            "<div class=\"d-flex flex-wrap justify-content-between align-items-center " +
            "gap-2 mb-2\">" +
            `<span class="small fw-semibold text-primary">${idx + 1}. ${tLabel}</span>` +
            `<span class="badge border rounded-pill ${badgeCls} text-capitalize">` +
            `${diffLabel}</span>` +
            "</div>" +
            `<h3 class="h6 fw-bold mb-3">${escapeTextHtml(q.question)}</h3>` +
            `<div class="mb-2">${choicesHtml}</div>` +
            `<div id="wfFeedback_${safeId}" class="d-none mt-2 p-3 rounded-3 border small"></div>` +
            "</article>"
          );
        })
        .join("");

      quizListEl.innerHTML = cardsHtml;
      Array.from(quizListEl.querySelectorAll(".wf-choice-radio")).forEach((radio) => {
        radio.addEventListener("change", function () {
          const qid = this.dataset.qid;
          if (qid) {
            selectedAnswers[qid] = Number(this.value);
          }
        });
      });
    }

    function renderExplainCard() {
      if (explainFeedbackBox) {
        explainFeedbackBox.classList.add("d-none");
      }
      if (explainInput) {
        explainInput.value = "";
      }

      if (filteredQuestions.length === 0) {
        if (explainPrompt) {
          explainPrompt.textContent = "No questions match the current filter.";
        }
        if (explainCounter) {
          explainCounter.textContent = "0 of 0";
        }
        return;
      }

      if (explainIdx >= filteredQuestions.length) {
        explainIdx = 0;
      }
      if (explainIdx < 0) {
        explainIdx = filteredQuestions.length - 1;
      }

      const q = filteredQuestions[explainIdx];
      if (explainTopicBadge) {
        explainTopicBadge.textContent = topicTitleMap.get(q.topic) || q.topic;
      }
      if (explainDiffBadge) {
        explainDiffBadge.textContent = String(q.difficulty || "").toUpperCase();
      }
      if (explainCounter) {
        explainCounter.textContent = `Question ${explainIdx + 1} of ${filteredQuestions.length}`;
      }
      if (explainPrompt) {
        explainPrompt.textContent = q.question;
      }
      if (btnExplainPrev) {
        btnExplainPrev.disabled = filteredQuestions.length <= 1;
      }
      if (btnExplainNext) {
        btnExplainNext.disabled = filteredQuestions.length <= 1;
      }
    }

    function applyFilters() {
      filteredQuestions = filterQuestions(allQuestions, activeTopic, activeDifficulty);
      if (visibleCountEl) {
        visibleCountEl.textContent = String(filteredQuestions.length);
      }
      explainIdx = 0;
      renderQuizList();
      renderExplainCard();
      announce(`Showing ${filteredQuestions.length} web fundamentals questions.`);
    }

    topicButtons.forEach((btn) => {
      btn.addEventListener("click", function () {
        topicButtons.forEach((b) => {
          b.classList.remove("btn-primary", "active");
          b.classList.add("btn-outline-primary");
        });
        this.classList.remove("btn-outline-primary");
        this.classList.add("btn-primary", "active");
        activeTopic = this.dataset.topic || "all";
        applyFilters();
      });
    });

    if (difficultySelect) {
      difficultySelect.addEventListener("change", function () {
        activeDifficulty = this.value || "all";
        applyFilters();
      });
    }

    if (btnModeQuiz && btnModeExplain && quizSection && explainSection) {
      btnModeQuiz.addEventListener("click", () => {
        btnModeQuiz.classList.replace("btn-outline-primary", "btn-primary");
        btnModeQuiz.classList.add("active");
        btnModeExplain.classList.replace("btn-primary", "btn-outline-primary");
        btnModeExplain.classList.remove("active");
        quizSection.classList.remove("d-none");
        explainSection.classList.add("d-none");
      });

      btnModeExplain.addEventListener("click", () => {
        btnModeExplain.classList.replace("btn-outline-primary", "btn-primary");
        btnModeExplain.classList.add("active");
        btnModeQuiz.classList.replace("btn-primary", "btn-outline-primary");
        btnModeQuiz.classList.remove("active");
        explainSection.classList.remove("d-none");
        quizSection.classList.add("d-none");
        renderExplainCard();
      });
    }

    if (btnScoreQuiz) {
      btnScoreQuiz.addEventListener("click", () => {
        const result = scoreQuizAnswers(filteredQuestions, selectedAnswers);
        if (quizScoreBanner) {
          quizScoreBanner.classList.remove("d-none");
          quizScoreBanner.innerHTML =
            `<strong>Offline Quiz Score: ${result.correctCount} / ${result.total} ` +
            `(${result.percentage}%)</strong> &mdash; Scored locally without an AI call. ` +
            "Model answers are shown below for every question.";
        }

        result.details.forEach((detail) => {
          const box = document.getElementById(`wfFeedback_${detail.questionId}`);
          if (!box) {
            return;
          }
          box.classList.remove("d-none", "bg-success-subtle", "bg-danger-subtle");
          box.classList.add(detail.isCorrect ? "bg-success-subtle" : "bg-danger-subtle");
          const statusLabel = detail.isCorrect ? "Correct" : "Needs Review";
          const qObj = filteredQuestions.find((item) => item.id === detail.questionId);
          box.innerHTML =
            `<div class="fw-bold mb-1">${statusLabel} &bull; Model Answer:</div>` +
            `<div>${escapeTextHtml(detail.modelAnswer)}</div>`;
          if (
            qObj &&
            typeof window !== "undefined" &&
            window.QuestionDifficultyWidget &&
            typeof window.QuestionDifficultyWidget.mount === "function"
          ) {
            window.QuestionDifficultyWidget.mount(box, qObj);
          }
        });
        announce(`Quiz scored: ${result.correctCount} out of ${result.total}.`);
      });
    }

    if (btnResetQuiz) {
      btnResetQuiz.addEventListener("click", () => {
        selectedAnswers = {};
        renderQuizList();
        announce("Quiz selections cleared.");
      });
    }

    if (btnCheckExplain) {
      btnCheckExplain.addEventListener("click", () => {
        if (filteredQuestions.length === 0) {
          return;
        }
        const q = filteredQuestions[explainIdx];
        const evaluation = evaluateExplainAloudNotes(q, explainInput ? explainInput.value : "");
        if (explainModelAnswer) {
          explainModelAnswer.textContent = evaluation.modelAnswer;
        }
        if (explainCoverageBadge) {
          explainCoverageBadge.textContent =
            `Concept Coverage: ${evaluation.matchedConcepts.length} / ` +
            `${(q.key_concepts || []).length} (${evaluation.coveragePct}%)`;
        }
        if (explainConceptsRow) {
          const matchedSet = new Set(evaluation.matchedConcepts);
          explainConceptsRow.innerHTML = (q.key_concepts || [])
            .map((concept) => {
              const cls = matchedSet.has(concept)
                ? "bg-success-subtle text-success border-success-subtle"
                : "bg-secondary-subtle text-dark border-secondary-subtle";
              const safeConcept = escapeTextHtml(concept);
              return `<span class="badge border rounded-pill ${cls}">${safeConcept}</span>`;
            })
            .join("");
        }
        if (explainFeedbackBox) {
          explainFeedbackBox.classList.remove("d-none");
          if (
            typeof window !== "undefined" &&
            window.QuestionDifficultyWidget &&
            typeof window.QuestionDifficultyWidget.mount === "function"
          ) {
            window.QuestionDifficultyWidget.mount(explainFeedbackBox, q);
          }
        }
        announce(`Model answer revealed. Covered ${evaluation.coveragePct}% of key concepts.`);
      });
    }

    if (btnExplainPrev) {
      btnExplainPrev.addEventListener("click", () => {
        explainIdx -= 1;
        renderExplainCard();
      });
    }
    if (btnExplainNext) {
      btnExplainNext.addEventListener("click", () => {
        explainIdx += 1;
        renderExplainCard();
      });
    }

    if (btnExplainVoice) {
      const RecognitionCtor =
        (typeof SpeechRecognition !== "undefined" && SpeechRecognition) ||
        (typeof webkitSpeechRecognition !== "undefined" && webkitSpeechRecognition);
      if (!RecognitionCtor) {
        btnExplainVoice.disabled = true;
        btnExplainVoice.title =
          "Speech recognition unavailable in this browser; type notes instead.";
      } else {
        btnExplainVoice.addEventListener("click", () => {
          const recognition = new RecognitionCtor();
          recognition.lang = "en-US";
          recognition.interimResults = false;
          recognition.maxAlternatives = 1;
          btnExplainVoice.disabled = true;
          recognition.onresult = (event) => {
            const transcript = event.results[0] && event.results[0][0].transcript;
            if (transcript && explainInput) {
              explainInput.value = (explainInput.value + " " + transcript).trim();
            }
          };
          recognition.onend = () => {
            btnExplainVoice.disabled = false;
          };
          recognition.onerror = () => {
            btnExplainVoice.disabled = false;
          };
          recognition.start();
        });
      }
    }

    applyFilters();
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", initWebFundamentalsPage);
    } else {
      initWebFundamentalsPage();
    }
  }

  const exported = {
    filterQuestions: filterQuestions,
    scoreQuizAnswers: scoreQuizAnswers,
    evaluateExplainAloudNotes: evaluateExplainAloudNotes,
  };

  if (typeof window !== "undefined") {
    window.WebFundamentalsPractice = exported;
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = exported;
  }
})();
