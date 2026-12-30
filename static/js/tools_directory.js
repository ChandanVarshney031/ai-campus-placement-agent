/**
 * Keyboard-Accessible Tools Directory Filtering (#3407)
 * ======================================================
 * Filters rendered `[data-tool-card]` elements derived from the single backend
 * registry without duplicating any tool catalog in JS or throwing on partial DOM.
 */
(function (root) {
  "use strict";

  function normalizeText(value) {
    return String(value || "")
      .trim()
      .toLowerCase();
  }

  function matchesCard(searchText, cardCategory, query, activeCategory) {
    var catFilter = normalizeText(activeCategory);
    if (catFilter && catFilter !== "all" && normalizeText(cardCategory) !== catFilter) {
      return false;
    }
    var q = normalizeText(query);
    if (!q) {
      return true;
    }
    var haystack = normalizeText(searchText);
    var terms = q.split(/\s+/).filter(Boolean);
    for (var i = 0; i < terms.length; i += 1) {
      if (haystack.indexOf(terms[i]) === -1) {
        return false;
      }
    }
    return true;
  }

  function setButtonPressedState(buttons, activeCategory) {
    var targetCat = normalizeText(activeCategory) || "all";
    for (var i = 0; i < buttons.length; i += 1) {
      var btn = buttons[i];
      var btnCat = normalizeText(
        btn && btn.dataset ? btn.dataset.category : btn && btn.getAttribute("data-category")
      );
      var isSelected = btnCat === targetCat;
      if (typeof btn.setAttribute === "function") {
        btn.setAttribute("aria-pressed", isSelected ? "true" : "false");
      }
      if (btn.classList) {
        btn.classList.toggle("btn-primary", isSelected);
        btn.classList.toggle("btn-outline-secondary", !isSelected);
      }
    }
  }

  function initToolsDirectory(doc) {
    var targetDoc = doc || (typeof document !== "undefined" ? document : null);
    if (!targetDoc || typeof targetDoc.getElementById !== "function") {
      return null;
    }

    var gridEl = targetDoc.getElementById("toolsDirectoryGrid");
    var searchInput = targetDoc.getElementById("toolsSearchInput");
    if (!gridEl || !searchInput) {
      return null;
    }

    var formEl = targetDoc.getElementById("toolsFilterForm");
    var categoryInput = targetDoc.getElementById("toolsActiveCategoryInput");
    var statusEl = targetDoc.getElementById("toolsResultStatus");
    var emptyStateEl = targetDoc.getElementById("toolsEmptyState");
    var resetBtn = targetDoc.getElementById("toolsResetFiltersBtn");
    var emptyResetBtn = targetDoc.getElementById("toolsEmptyResetBtn");
    var catGroupEl = targetDoc.getElementById("toolsCategoryFilterGroup");

    var cards = Array.prototype.slice.call(
      targetDoc.querySelectorAll ? targetDoc.querySelectorAll("[data-tool-card='true']") : []
    );
    var categoryButtons = Array.prototype.slice.call(
      targetDoc.querySelectorAll ? targetDoc.querySelectorAll(".tools-category-btn") : []
    );

    var state = {
      query: searchInput.value || "",
      category: (categoryInput && categoryInput.value) || "All",
    };

    function applyFilters() {
      var visibleCount = 0;
      for (var i = 0; i < cards.length; i += 1) {
        var card = cards[i];
        var searchText =
          (card.dataset && card.dataset.searchText) ||
          (card.getAttribute && card.getAttribute("data-search-text")) ||
          card.textContent ||
          "";
        var cardCat =
          (card.dataset && card.dataset.category) ||
          (card.getAttribute && card.getAttribute("data-category")) ||
          "";
        var visible = matchesCard(searchText, cardCat, state.query, state.category);
        if (visible) {
          visibleCount += 1;
        }
        if (card.classList) {
          card.classList.toggle("d-none", !visible);
        } else if (card.style) {
          card.style.display = visible ? "" : "none";
        }
      }

      setButtonPressedState(categoryButtons, state.category);
      if (categoryInput) {
        categoryInput.value = state.category;
      }

      if (emptyStateEl && emptyStateEl.classList) {
        emptyStateEl.classList.toggle("d-none", visibleCount > 0);
      }

      if (statusEl) {
        var catSuffix =
          normalizeText(state.category) && normalizeText(state.category) !== "all"
            ? " in " + state.category
            : "";
        statusEl.textContent =
          "Showing " + visibleCount + " of " + cards.length + " tools" + catSuffix + ".";
      }

      return visibleCount;
    }

    function resetAllFilters(focusSearch) {
      state.query = "";
      state.category = "All";
      searchInput.value = "";
      applyFilters();
      if (focusSearch && typeof searchInput.focus === "function") {
        searchInput.focus();
      }
    }

    searchInput.addEventListener("input", function () {
      state.query = searchInput.value || "";
      applyFilters();
    });

    searchInput.addEventListener("keydown", function (evt) {
      if (evt && evt.key === "Escape" && searchInput.value) {
        if (typeof evt.preventDefault === "function") evt.preventDefault();
        state.query = "";
        searchInput.value = "";
        applyFilters();
      }
    });

    if (formEl) {
      formEl.addEventListener("submit", function (evt) {
        if (evt && typeof evt.preventDefault === "function") {
          evt.preventDefault();
        }
        state.query = searchInput.value || "";
        applyFilters();
      });
    }

    for (var j = 0; j < categoryButtons.length; j += 1) {
      (function (btn, index) {
        btn.addEventListener("click", function () {
          var chosen =
            (btn.dataset && btn.dataset.category) ||
            (btn.getAttribute && btn.getAttribute("data-category")) ||
            "All";
          state.category = chosen;
          applyFilters();
        });

        btn.addEventListener("keydown", function (evt) {
          if (!evt || !categoryButtons.length) return;
          var nextIdx = -1;
          if (evt.key === "ArrowRight" || evt.key === "ArrowDown") {
            nextIdx = (index + 1) % categoryButtons.length;
          } else if (evt.key === "ArrowLeft" || evt.key === "ArrowUp") {
            nextIdx = (index - 1 + categoryButtons.length) % categoryButtons.length;
          } else if (evt.key === "Home") {
            nextIdx = 0;
          } else if (evt.key === "End") {
            nextIdx = categoryButtons.length - 1;
          }
          if (nextIdx !== -1) {
            if (typeof evt.preventDefault === "function") evt.preventDefault();
            var nextBtn = categoryButtons[nextIdx];
            if (nextBtn && typeof nextBtn.focus === "function") {
              nextBtn.focus();
            }
          }
        });
      })(categoryButtons[j], j);
    }

    if (catGroupEl && typeof catGroupEl.addEventListener === "function") {
      catGroupEl.addEventListener("keydown", function (evt) {
        if (evt && evt.key === "Escape") {
          resetAllFilters(true);
        }
      });
    }

    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        resetAllFilters(true);
      });
    }

    if (emptyResetBtn) {
      emptyResetBtn.addEventListener("click", function () {
        resetAllFilters(true);
      });
    }

    applyFilters();

    return {
      state: state,
      applyFilters: applyFilters,
      resetAllFilters: resetAllFilters,
    };
  }

  if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", function () {
        initToolsDirectory(document);
      });
    } else {
      initToolsDirectory(document);
    }
  }

  var api = {
    normalizeText: normalizeText,
    matchesCard: matchesCard,
    initToolsDirectory: initToolsDirectory,
  };

  if (root && typeof root === "object") {
    root.ToolsDirectory = api;
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
