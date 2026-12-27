/**
 * Session-Persistent 3-Way Theme Manager (Light / Dark / System)
 * ==============================================================
 * - Defaults to 'system' (follows prefers-color-scheme).
 * - Remembers the user's choice for the browser session via sessionStorage.
 * - Syncs both <select class="theme-mode-select"> and <button class="theme-toggle-btn">.
 * - Dispatches 'themechange' on window when the resolved theme changes.
 */
(function (root, factory) {
  if (typeof module !== "undefined" && module.exports) {
    module.exports = factory();
  } else {
    var api = factory();
    root.ThemeSession = api;
    api.applyInitialTheme();
    if (typeof document !== "undefined") {
      if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", api.initThemeControls);
      } else {
        api.initThemeControls();
      }
    }
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var SESSION_KEY = "themePreference";
  var VALID_PREFS = { light: true, dark: true, system: true };

  function getSessionStorage() {
    try {
      return typeof sessionStorage !== "undefined" ? sessionStorage : null;
    } catch (e) {
      return null;
    }
  }

  function getLocalStorage() {
    try {
      return typeof localStorage !== "undefined" ? localStorage : null;
    } catch (e) {
      return null;
    }
  }

  function getSystemPrefersDark() {
    try {
      return !!(
        typeof window !== "undefined" &&
        window.matchMedia &&
        window.matchMedia("(prefers-color-scheme: dark)").matches
      );
    } catch (e) {
      return false;
    }
  }

  function getThemePreference() {
    var store = getSessionStorage();
    if (store) {
      var stored = store.getItem(SESSION_KEY);
      if (stored && VALID_PREFS[stored]) {
        return stored;
      }
    }
    var local = getLocalStorage();
    if (local) {
      var savedLocal = local.getItem("theme");
      if (savedLocal === "dark" || savedLocal === "light") {
        return savedLocal;
      }
    }
    return "system";
  }

  function resolveTheme(preference) {
    var pref = VALID_PREFS[preference] ? preference : "system";
    if (pref === "dark" || pref === "light") {
      return pref;
    }
    return getSystemPrefersDark() ? "dark" : "light";
  }

  function updateControls(preference, resolvedTheme) {
    if (typeof document === "undefined") return;

    var selects = document.querySelectorAll(".theme-mode-select");
    selects.forEach(function (sel) {
      if (sel.value !== preference) {
        sel.value = preference;
      }
    });

    var buttons = document.querySelectorAll(".theme-toggle-btn");
    buttons.forEach(function (btn) {
      if (preference === "system") {
        btn.innerHTML = '<i class="fa-solid fa-desktop text-primary"></i>';
        btn.title = "Theme: System (" + resolvedTheme + ") — click for Light";
      } else if (preference === "dark") {
        btn.innerHTML = '<i class="fa-solid fa-moon text-info"></i>';
        btn.title = "Theme: Dark — click for System";
      } else {
        btn.innerHTML = '<i class="fa-solid fa-sun text-warning"></i>';
        btn.title = "Theme: Light — click for Dark";
      }
      btn.setAttribute("aria-label", btn.title);
    });
  }

  function applyThemePreference(preference) {
    var pref = VALID_PREFS[preference] ? preference : "system";
    var resolved = resolveTheme(pref);

    if (typeof document !== "undefined" && document.documentElement) {
      document.documentElement.setAttribute("data-bs-theme", resolved);
      document.documentElement.setAttribute("data-theme-preference", pref);
      document.documentElement.style.colorScheme = resolved;
    }

    updateControls(pref, resolved);

    if (typeof window !== "undefined" && typeof window.CustomEvent === "function") {
      try {
        window.dispatchEvent(
          new window.CustomEvent("themechange", {
            detail: { theme: resolved, preference: pref },
          })
        );
      } catch (e) {
        // Ignore in restricted environments
      }
    }

    return { preference: pref, theme: resolved };
  }

  function setThemePreference(preference) {
    var pref = VALID_PREFS[preference] ? preference : "system";
    var store = getSessionStorage();
    if (store) {
      store.setItem(SESSION_KEY, pref);
    }
    var local = getLocalStorage();
    if (local) {
      if (pref === "dark" || pref === "light") {
        local.setItem("theme", pref);
      } else {
        local.removeItem("theme");
      }
    }
    return applyThemePreference(pref);
  }

  function cycleThemePreference() {
    var current = getThemePreference();
    var next = current === "system" ? "light" : current === "light" ? "dark" : "system";
    return setThemePreference(next);
  }

  function applyInitialTheme() {
    return applyThemePreference(getThemePreference());
  }

  function initThemeControls() {
    if (typeof document === "undefined") return;
    applyInitialTheme();

    document.querySelectorAll(".theme-mode-select").forEach(function (sel) {
      if (sel.dataset.themeBound === "1") return;
      sel.dataset.themeBound = "1";
      sel.addEventListener("change", function (e) {
        setThemePreference(e.target.value);
      });
    });

    document.querySelectorAll(".theme-toggle-btn").forEach(function (btn) {
      if (btn.dataset.themeBound === "1") return;
      btn.dataset.themeBound = "1";
      btn.addEventListener("click", function (e) {
        e.preventDefault();
        cycleThemePreference();
      });
    });

    if (typeof window !== "undefined" && window.matchMedia && !window.__themeMediaBound) {
      window.__themeMediaBound = true;
      try {
        var mq = window.matchMedia("(prefers-color-scheme: dark)");
        var onChange = function () {
          if (getThemePreference() === "system") {
            applyThemePreference("system");
          }
        };
        if (typeof mq.addEventListener === "function") {
          mq.addEventListener("change", onChange);
        } else if (typeof mq.addListener === "function") {
          mq.addListener(onChange);
        }
      } catch (e) {
        // Ignore
      }
    }
  }

  return {
    SESSION_KEY: SESSION_KEY,
    getThemePreference: getThemePreference,
    resolveTheme: resolveTheme,
    setThemePreference: setThemePreference,
    cycleThemePreference: cycleThemePreference,
    applyInitialTheme: applyInitialTheme,
    initThemeControls: initThemeControls,
  };
});
