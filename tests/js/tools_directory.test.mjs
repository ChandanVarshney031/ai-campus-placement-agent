import assert from "node:assert/strict";
import { createRequire } from "node:module";
import test from "node:test";

const require = createRequire(import.meta.url);
const { initToolsDirectory } = require("../../static/js/tools_directory.js");

function createFakeElement({ id = "", attrs = {}, classNames = [], value = "", text = "" } = {}) {
  const classes = new Set(classNames);
  const attributes = new Map(Object.entries(attrs));
  const listeners = new Map();
  let focused = false;

  return {
    id,
    value,
    textContent: text,
    style: {},
    dataset: Object.fromEntries(
      Object.entries(attrs)
        .filter(([k]) => k.startsWith("data-"))
        .map(([k, v]) => [
          k.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase()),
          v,
        ])
    ),
    classList: {
      add: (...items) => items.forEach((c) => classes.add(c)),
      remove: (...items) => items.forEach((c) => classes.delete(c)),
      toggle: (c, force) => {
        if (force === undefined) {
          if (classes.has(c)) classes.delete(c);
          else classes.add(c);
        } else if (force) {
          classes.add(c);
        } else {
          classes.delete(c);
        }
      },
      contains: (c) => classes.has(c),
    },
    setAttribute(k, v) {
      attributes.set(k, String(v));
    },
    getAttribute(k) {
      return attributes.has(k) ? attributes.get(k) : null;
    },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    dispatchEvent(evt) {
      const fns = listeners.get(evt.type) || [];
      for (const fn of fns) fn(evt);
    },
    focus() {
      focused = true;
    },
    isFocused() {
      return focused;
    },
  };
}

function buildFakeDirectoryDom() {
  const searchInput = createFakeElement({ id: "toolsSearchInput", value: "" });
  const formEl = createFakeElement({ id: "toolsFilterForm" });
  const categoryInput = createFakeElement({ id: "toolsActiveCategoryInput", value: "All" });
  const statusEl = createFakeElement({ id: "toolsResultStatus" });
  const emptyStateEl = createFakeElement({ id: "toolsEmptyState", classNames: ["d-none"] });
  const gridEl = createFakeElement({ id: "toolsDirectoryGrid" });
  const resetBtn = createFakeElement({ id: "toolsResetFiltersBtn" });
  const emptyResetBtn = createFakeElement({ id: "toolsEmptyResetBtn" });
  const catGroupEl = createFakeElement({ id: "toolsCategoryFilterGroup" });

  const cards = [
    createFakeElement({
      attrs: {
        "data-tool-card": "true",
        "data-category": "Resume & Profile",
        "data-search-text": "language & english score checker cefr ielts toefl",
      },
    }),
    createFakeElement({
      attrs: {
        "data-tool-card": "true",
        "data-category": "Practice & Coding",
        "data-search-text": "system design whiteboard architecture scaling distributed",
      },
    }),
    createFakeElement({
      attrs: {
        "data-tool-card": "true",
        "data-category": "Guides & Community",
        "data-search-text": "placed senior stories alumni timelines advice",
      },
    }),
  ];

  const catButtons = [
    createFakeElement({
      attrs: { "data-category": "All", "aria-pressed": "true" },
      classNames: ["btn-primary", "tools-category-btn"],
    }),
    createFakeElement({
      attrs: { "data-category": "Practice & Coding", "aria-pressed": "false" },
      classNames: ["btn-outline-secondary", "tools-category-btn"],
    }),
    createFakeElement({
      attrs: { "data-category": "Resume & Profile", "aria-pressed": "false" },
      classNames: ["btn-outline-secondary", "tools-category-btn"],
    }),
  ];

  const byId = {
    toolsSearchInput: searchInput,
    toolsFilterForm: formEl,
    toolsActiveCategoryInput: categoryInput,
    toolsResultStatus: statusEl,
    toolsEmptyState: emptyStateEl,
    toolsDirectoryGrid: gridEl,
    toolsResetFiltersBtn: resetBtn,
    toolsEmptyResetBtn: emptyResetBtn,
    toolsCategoryFilterGroup: catGroupEl,
  };

  const doc = {
    getElementById: (id) => byId[id] || null,
    querySelectorAll: (selector) => {
      if (selector === "[data-tool-card='true']") return cards;
      if (selector === ".tools-category-btn") return catButtons;
      return [];
    },
  };

  return { doc, searchInput, statusEl, emptyStateEl, resetBtn, cards, catButtons };
}

test("initToolsDirectory handles missing DOM gracefully without throwing", () => {
  assert.equal(initToolsDirectory(null), null);
  assert.equal(initToolsDirectory({ getElementById: () => null }), null);
});

test("search input, category buttons, reset, and keyboard shortcuts filter accurately", () => {
  const { doc, searchInput, statusEl, emptyStateEl, resetBtn, cards, catButtons } =
    buildFakeDirectoryDom();

  const controller = initToolsDirectory(doc);
  assert.ok(controller);
  assert.equal(statusEl.textContent, "Showing 3 of 3 tools.");
  assert.equal(emptyStateEl.classList.contains("d-none"), true);

  // Filter by keyword
  searchInput.value = "cefr";
  searchInput.dispatchEvent({ type: "input" });
  assert.equal(cards[0].classList.contains("d-none"), false);
  assert.equal(cards[1].classList.contains("d-none"), true);
  assert.equal(cards[2].classList.contains("d-none"), true);
  assert.equal(statusEl.textContent, "Showing 1 of 3 tools.");

  // Clear via Escape key on search input
  searchInput.dispatchEvent({ type: "keydown", key: "Escape", preventDefault() {} });
  assert.equal(searchInput.value, "");
  assert.equal(statusEl.textContent, "Showing 3 of 3 tools.");

  // Category filter button click + aria-pressed sync
  catButtons[1].dispatchEvent({ type: "click" });
  assert.equal(catButtons[1].getAttribute("aria-pressed"), "true");
  assert.equal(catButtons[0].getAttribute("aria-pressed"), "false");
  assert.equal(cards[1].classList.contains("d-none"), false);
  assert.equal(cards[0].classList.contains("d-none"), true);
  assert.equal(statusEl.textContent, "Showing 1 of 3 tools in Practice & Coding.");

  // ArrowRight keyboard navigation moves focus between category pills
  catButtons[0].dispatchEvent({ type: "keydown", key: "ArrowRight", preventDefault() {} });
  assert.equal(catButtons[1].isFocused(), true);
  catButtons[0].dispatchEvent({ type: "keydown", key: "End", preventDefault() {} });
  assert.equal(catButtons[2].isFocused(), true);

  // Empty state appears when zero tools match and clears on reset
  searchInput.value = "nonexistent-keyword";
  searchInput.dispatchEvent({ type: "input" });
  assert.equal(emptyStateEl.classList.contains("d-none"), false);
  assert.equal(statusEl.textContent, "Showing 0 of 3 tools in Practice & Coding.");

  resetBtn.dispatchEvent({ type: "click" });
  assert.equal(emptyStateEl.classList.contains("d-none"), true);
  assert.equal(statusEl.textContent, "Showing 3 of 3 tools.");
  assert.equal(searchInput.isFocused(), true);
});
