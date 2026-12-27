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

  function safeHttpUrl(rawUrl) {
    const clean = String(rawUrl || "").trim();
    if (/^https:\/\//i.test(clean)) {
      return clean;
    }
    return "#";
  }

  function filterCloudQuestions(questions, topic, difficulty) {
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

  function scoreCloudQuizAnswers(questions, selectedMap) {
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
        explanation: q.explanation || "",
        resourceTitle: q.resource_title || "",
        resourceUrl: safeHttpUrl(q.resource_url),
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

  function evaluateSpokenCloudAnswer(question, spokenText) {
    const concepts = (question && question.key_concepts) || [];
    const lowerText = String(spokenText || "").toLowerCase();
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
      explanation: (question && question.explanation) || "",
      resourceTitle: (question && question.resource_title) || "",
      resourceUrl: safeHttpUrl(question && question.resource_url),
    };
  }

  function initCloudFundamentalsPage() {
    if (typeof document === "undefined") {
      return;
    }

    const bankEl = document.getElementById("cfQuestionBankJson");
    const topicsEl = document.getElementById("cfTopicsJson");
    const quizListEl = document.getElementById("cfQuizQuestionsList");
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

    const topicButtons = Array.from(document.querySelectorAll(".cf-topic-btn"));
    const difficultySelect = document.getElementById("cfDifficultySelect");
    const visibleCountEl = document.getElementById("cfVisibleCount");
    const btnModeQuiz = document.getElementById("btnCfModeQuiz");
    const btnModeSpoken = document.getElementById("btnCfModeSpoken");
    const quizSection = document.getElementById("cfQuizSection");
    const spokenSection = document.getElementById("cfSpokenSection");
    const btnScoreQuiz = document.getElementById("btnScoreCfQuiz");
    const btnResetQuiz = document.getElementById("btnResetCfQuiz");
    const quizScoreBanner = document.getElementById("cfQuizScoreBanner");
    const liveRegion = document.getElementById("cfLiveAnnouncement");

    const spokenTopicBadge = document.getElementById("cfSpokenTopicBadge");
    const spokenDiffBadge = document.getElementById("cfSpokenDiffBadge");
    const spokenCounter = document.getElementById("cfSpokenCounter");
    const spokenPrompt = document.getElementById("cfSpokenPrompt");
    const spokenInput = document.getElementById("cfSpokenInput");
    const btnVoiceDictate = document.getElementById("btnCfVoiceDictate");
    const btnCheckSpoken = document.getElementById("btnCheckCfSpoken");
    const btnSpokenPrev = document.getElementById("btnCfSpokenPrev");
    const btnSpokenNext = document.getElementById("btnCfSpokenNext");
    const spokenFeedbackBox = document.getElementById("cfSpokenFeedbackBox");
    const spokenCoverageBadge = document.getElementById("cfSpokenCoverageBadge");
    const spokenExplanation = document.getElementById("cfSpokenExplanation");
    const spokenResourceLink = document.getElementById("cfSpokenResourceLink");
    const spokenConceptsRow = document.getElementById("cfSpokenConceptsRow");

    let activeTopic = "all";
    const activeBtn = topicButtons.find((b) => b.classList.contains("active"));
    if (activeBtn && activeBtn.dataset.topic) {
      activeTopic = activeBtn.dataset.topic;
    }
    let activeDifficulty = difficultySelect ? difficultySelect.value : "all";
    let filteredQuestions = filterCloudQuestions(allQuestions, activeTopic, activeDifficulty);
    let selectedAnswers = {};
    let spokenIdx = 0;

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
          "No cloud questions match this topic and difficulty filter.</div>";
        return;
      }

      const cardsHtml = filteredQuestions
        .map((q, idx) => {
          const safeId = escapeTextHtml(q.id);
          const tLabel = escapeTextHtml(topicTitleMap.get(q.topic) || q.topic);
          const diffLabel = escapeTextHtml(q.difficulty);
          const badgeCls = difficultyBadgeClass(q.difficulty);
          const chosen = selectedAnswers[q.id];
          const choicesHtml = (q.choices || [])
            .map((choiceText, cIdx) => {
              const inputId = `cf_q_${safeId}_opt_${cIdx}`;
              const checkedAttr = chosen === cIdx ? "checked" : "";
              return (
                "<div class=\"form-check mb-2\">" +
                `<input class="form-check-input cf-choice-radio" type="radio" ` +
                `name="cf_q_${safeId}" id="${inputId}" ` +
                `data-qid="${safeId}" value="${cIdx}" ${checkedAttr}>` +
                `<label class="form-check-label small" for="${inputId}">` +
                `${escapeTextHtml(choiceText)}</label>` +
                "</div>"
              );
            })
            .join("");

          return (
            `<article class="card border-0 shadow-sm rounded-4 p-3 p-md-4" id="cfCard_${safeId}">` +
            "<div class=\"d-flex flex-wrap justify-content-between align-items-center " +
            "gap-2 mb-2\">" +
            `<span class="small fw-semibold text-primary">${idx + 1}. ${tLabel}</span>` +
            `<span class="badge border rounded-pill ${badgeCls} text-capitalize">` +
            `${diffLabel}</span>` +
            "</div>" +
            `<h3 class="h6 fw-bold mb-3">${escapeTextHtml(q.question)}</h3>` +
            `<div class="mb-2">${choicesHtml}</div>` +
            `<div id="cfFeedback_${safeId}" class="d-none mt-2 p-3 rounded-3 border small"></div>` +
            "</article>"
          );
        })
        .join("");

      quizListEl.innerHTML = cardsHtml;
      Array.from(quizListEl.querySelectorAll(".cf-choice-radio")).forEach((radio) => {
        radio.addEventListener("change", function () {
          const qid = this.dataset.qid;
          if (qid) {
            selectedAnswers[qid] = Number(this.value);
          }
        });
      });
    }

    function renderSpokenCard() {
      if (spokenFeedbackBox) {
        spokenFeedbackBox.classList.add("d-none");
      }
      if (spokenInput) {
        spokenInput.value = "";
      }

      if (filteredQuestions.length === 0) {
        if (spokenPrompt) {
          spokenPrompt.textContent = "No questions match the current filter.";
        }
        if (spokenCounter) {
          spokenCounter.textContent = "0 of 0";
        }
        return;
      }

      if (spokenIdx >= filteredQuestions.length) {
        spokenIdx = 0;
      }
      if (spokenIdx < 0) {
        spokenIdx = filteredQuestions.length - 1;
      }

      const q = filteredQuestions[spokenIdx];
      if (spokenTopicBadge) {
        spokenTopicBadge.textContent = topicTitleMap.get(q.topic) || q.topic;
      }
      if (spokenDiffBadge) {
        spokenDiffBadge.textContent = String(q.difficulty || "").toUpperCase();
      }
      if (spokenCounter) {
        spokenCounter.textContent = `Question ${spokenIdx + 1} of ${filteredQuestions.length}`;
      }
      if (spokenPrompt) {
        spokenPrompt.textContent = q.question;
      }
      if (btnSpokenPrev) {
        btnSpokenPrev.disabled = filteredQuestions.length <= 1;
      }
      if (btnSpokenNext) {
        btnSpokenNext.disabled = filteredQuestions.length <= 1;
      }
    }

    function applyFilters() {
      filteredQuestions = filterCloudQuestions(allQuestions, activeTopic, activeDifficulty);
      if (visibleCountEl) {
        visibleCountEl.textContent = String(filteredQuestions.length);
      }
      spokenIdx = 0;
      renderQuizList();
      renderSpokenCard();
      announce(`Showing ${filteredQuestions.length} cloud fundamentals questions.`);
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

    if (btnModeQuiz && btnModeSpoken && quizSection && spokenSection) {
      btnModeQuiz.addEventListener("click", () => {
        btnModeQuiz.classList.replace("btn-outline-primary", "btn-primary");
        btnModeQuiz.classList.add("active");
        btnModeSpoken.classList.replace("btn-primary", "btn-outline-primary");
        btnModeSpoken.classList.remove("active");
        quizSection.classList.remove("d-none");
        spokenSection.classList.add("d-none");
      });

      btnModeSpoken.addEventListener("click", () => {
        btnModeSpoken.classList.replace("btn-outline-primary", "btn-primary");
        btnModeSpoken.classList.add("active");
        btnModeQuiz.classList.replace("btn-primary", "btn-outline-primary");
        btnModeQuiz.classList.remove("active");
        spokenSection.classList.remove("d-none");
        quizSection.classList.add("d-none");
        renderSpokenCard();
      });
    }

    if (btnScoreQuiz) {
      btnScoreQuiz.addEventListener("click", () => {
        const result = scoreCloudQuizAnswers(filteredQuestions, selectedAnswers);
        if (quizScoreBanner) {
          quizScoreBanner.classList.remove("d-none");
          quizScoreBanner.innerHTML =
            `<strong>Offline Quick Quiz Score: ${result.correctCount} / ${result.total} ` +
            `(${result.percentage}%)</strong> &mdash; Scored locally without an AI call.`;
        }

        result.details.forEach((detail) => {
          const box = document.getElementById(`cfFeedback_${detail.questionId}`);
          if (!box) {
            return;
          }
          box.classList.remove("d-none", "bg-success-subtle", "bg-danger-subtle");
          box.classList.add(detail.isCorrect ? "bg-success-subtle" : "bg-danger-subtle");
          const statusLabel = detail.isCorrect ? "Correct" : "Needs Review";
          const safeUrl = escapeTextHtml(detail.resourceUrl);
          const safeTitle = escapeTextHtml(detail.resourceTitle || detail.resourceUrl);
          const qObj = filteredQuestions.find((item) => item.id === detail.questionId);
          box.innerHTML =
            `<div class="fw-bold mb-1">${statusLabel} &bull; Explanation:</div>` +
            `<div class="mb-2">${escapeTextHtml(detail.explanation)}</div>` +
            `<div><strong>Resource:</strong> ` +
            `<a href="${safeUrl}" target="_blank" rel="noopener noreferrer">${safeTitle}</a>` +
            "</div>";
          if (
            qObj &&
            typeof window !== "undefined" &&
            window.QuestionDifficultyWidget &&
            typeof window.QuestionDifficultyWidget.mount === "function"
          ) {
            window.QuestionDifficultyWidget.mount(box, qObj);
          }
        });
        announce(`Quick quiz scored: ${result.correctCount} out of ${result.total}.`);
      });
    }

    if (btnResetQuiz) {
      btnResetQuiz.addEventListener("click", () => {
        selectedAnswers = {};
        renderQuizList();
        announce("Quick quiz selections cleared.");
      });
    }

    if (btnCheckSpoken) {
      btnCheckSpoken.addEventListener("click", () => {
        if (filteredQuestions.length === 0) {
          return;
        }
        const q = filteredQuestions[spokenIdx];
        const evaluation = evaluateSpokenCloudAnswer(q, spokenInput ? spokenInput.value : "");
        if (spokenExplanation) {
          spokenExplanation.textContent = evaluation.explanation;
        }
        if (spokenResourceLink) {
          spokenResourceLink.href = evaluation.resourceUrl;
          spokenResourceLink.textContent = evaluation.resourceTitle || evaluation.resourceUrl;
        }
        if (spokenCoverageBadge) {
          spokenCoverageBadge.textContent =
            `Concept Coverage: ${evaluation.matchedConcepts.length} / ` +
            `${(q.key_concepts || []).length} (${evaluation.coveragePct}%)`;
        }
        if (spokenConceptsRow) {
          const matchedSet = new Set(evaluation.matchedConcepts);
          spokenConceptsRow.innerHTML = (q.key_concepts || [])
            .map((concept) => {
              const cls = matchedSet.has(concept)
                ? "bg-success-subtle text-success border-success-subtle"
                : "bg-secondary-subtle text-dark border-secondary-subtle";
              const safeConcept = escapeTextHtml(concept);
              return `<span class="badge border rounded-pill ${cls}">${safeConcept}</span>`;
            })
            .join("");
        }
        if (spokenFeedbackBox) {
          spokenFeedbackBox.classList.remove("d-none");
          if (
            typeof window !== "undefined" &&
            window.QuestionDifficultyWidget &&
            typeof window.QuestionDifficultyWidget.mount === "function"
          ) {
            window.QuestionDifficultyWidget.mount(spokenFeedbackBox, q);
          }
        }
        announce(`Explanation revealed. Covered ${evaluation.coveragePct}% of key concepts.`);
      });
    }

    if (btnSpokenPrev) {
      btnSpokenPrev.addEventListener("click", () => {
        spokenIdx -= 1;
        renderSpokenCard();
      });
    }
    if (btnSpokenNext) {
      btnSpokenNext.addEventListener("click", () => {
        spokenIdx += 1;
        renderSpokenCard();
      });
    }

    if (btnVoiceDictate) {
      const RecognitionCtor =
        (typeof SpeechRecognition !== "undefined" && SpeechRecognition) ||
        (typeof webkitSpeechRecognition !== "undefined" && webkitSpeechRecognition);
      if (!RecognitionCtor) {
        btnVoiceDictate.disabled = true;
        btnVoiceDictate.title =
          "Speech recognition unavailable in this browser; type your spoken points instead.";
      } else {
        btnVoiceDictate.addEventListener("click", () => {
          const recognition = new RecognitionCtor();
          recognition.lang = "en-US";
          recognition.interimResults = false;
          recognition.maxAlternatives = 1;
          btnVoiceDictate.disabled = true;
          recognition.onresult = (event) => {
            const transcript = event.results[0] && event.results[0][0].transcript;
            if (transcript && spokenInput) {
              spokenInput.value = (spokenInput.value + " " + transcript).trim();
            }
          };
          recognition.onend = () => {
            btnVoiceDictate.disabled = false;
          };
          recognition.onerror = () => {
            btnVoiceDictate.disabled = false;
          };
          recognition.start();
        });
      }
    }

    applyFilters();
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", initCloudFundamentalsPage);
    } else {
      initCloudFundamentalsPage();
    }
  }

  const exported = {
    filterCloudQuestions: filterCloudQuestions,
    scoreCloudQuizAnswers: scoreCloudQuizAnswers,
    evaluateSpokenCloudAnswer: evaluateSpokenCloudAnswer,
    safeHttpUrl: safeHttpUrl,
  };

  if (typeof window !== "undefined") {
    window.CloudFundamentalsPractice = exported;
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = exported;
  }
})();
