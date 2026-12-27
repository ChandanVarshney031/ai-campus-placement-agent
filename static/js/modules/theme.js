/**
 * Theme Management Module (static/js/modules/theme.js)
 * ====================================================
 * Manages light / dark / system theme switching (#158),
 * defaults to system preference, remembers choice for the session,
 * and prevents flash of unstyled content (FOUC).
 */

const SESSION_KEY = "themePreference";
const VALID_PREFS = new Set(["light", "dark", "system"]);

export function getThemePreference() {
  try {
    const stored = sessionStorage.getItem(SESSION_KEY);
    if (stored && VALID_PREFS.has(stored)) {
      return stored;
    }
  } catch (e) {
    // Graceful fallback
  }
  try {
    const savedLocal = localStorage.getItem("theme");
    if (savedLocal === "dark" || savedLocal === "light") {
      return savedLocal;
    }
  } catch (e) {
    // Graceful fallback
  }
  return "system";
}

export function resolveTheme(preference = getThemePreference()) {
  if (preference === "dark" || preference === "light") {
    return preference;
  }
  if (typeof window !== "undefined" && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    return "dark";
  }
  return "light";
}

// Early theme resolution to prevent flash of unstyled content (FOUC) (#158)
try {
  const initialPref = getThemePreference();
  const initialTheme = resolveTheme(initialPref);
  document.documentElement.setAttribute("data-bs-theme", initialTheme);
  document.documentElement.setAttribute("data-theme-preference", initialPref);
} catch (e) {
  // Graceful fallback
}

/**
 * Resolves preferred color scheme based on session choice,
 * defaulting to the system preference (prefers-color-scheme).
 * @returns {string}
 */
export function getPreferredTheme() {
  return resolveTheme(getThemePreference());
}

/**
 * Sets the active theme on document root and updates all toggles/selects.
 * @param {string} theme - 'dark' or 'light'
 */
export function setTheme(theme, preference = getThemePreference()) {
  document.documentElement.setAttribute("data-bs-theme", theme);
  document.documentElement.setAttribute("data-theme-preference", preference);
  document.documentElement.style.colorScheme = theme;

  document.querySelectorAll(".theme-toggle-btn").forEach((btn) => updateThemeIcon(btn, theme, preference));
  document.querySelectorAll(".theme-mode-select").forEach((sel) => {
    if (sel.value !== preference) {
      sel.value = preference;
    }
  });

  if (typeof window !== "undefined" && typeof window.CustomEvent === "function") {
    try {
      window.dispatchEvent(new CustomEvent("themechange", { detail: { theme, preference } }));
    } catch (e) {
      // Ignore
    }
  }
}

export function setThemePreference(preference) {
  const pref = VALID_PREFS.has(preference) ? preference : "system";
  try {
    sessionStorage.setItem(SESSION_KEY, pref);
  } catch (e) {
    // Ignore storage error
  }
  try {
    if (pref === "dark" || pref === "light") {
      localStorage.setItem("theme", pref);
    } else {
      localStorage.removeItem("theme");
    }
  } catch (e) {
    // Ignore storage error
  }
  const resolved = resolveTheme(pref);
  setTheme(resolved, pref);
  return { preference: pref, theme: resolved };
}

/**
 * Updates theme toggle button icon and accessible title.
 * @param {HTMLElement} btn
 * @param {string} theme
 * @param {string} preference
 */
export function updateThemeIcon(btn, theme, preference = getThemePreference()) {
  if (preference === "system") {
    btn.innerHTML = '<i class="fa-solid fa-desktop text-primary"></i>';
    btn.title = `Theme: System (${theme}) — click for Light`;
  } else if (theme === "dark") {
    btn.innerHTML = '<i class="fa-solid fa-moon text-info"></i>';
    btn.title = "Theme: Dark — click for System";
  } else {
    btn.innerHTML = '<i class="fa-solid fa-sun text-warning"></i>';
    btn.title = "Theme: Light — click for Dark";
  }
  btn.setAttribute("aria-label", btn.title);
}

/**
 * Initializes listeners on theme selects & toggle buttons and syncs system changes.
 */
export function initThemeToggle() {
  const pref = getThemePreference();
  setTheme(resolveTheme(pref), pref);

  document.querySelectorAll(".theme-mode-select").forEach((sel) => {
    if (sel.dataset.themeBound === "1") return;
    sel.dataset.themeBound = "1";
    sel.addEventListener("change", (e) => {
      setThemePreference(e.target.value);
    });
  });

  document.querySelectorAll(".theme-toggle-btn").forEach((btn) => {
    if (btn.dataset.themeBound === "1") return;
    btn.dataset.themeBound = "1";
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      const current = getThemePreference();
      const next = current === "system" ? "light" : current === "light" ? "dark" : "system";
      setThemePreference(next);
    });
  });

  if (window.matchMedia && !window.__themeMediaBound) {
    window.__themeMediaBound = true;
    try {
      const mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
      const handleSystemChange = () => {
        if (getThemePreference() === "system") {
          setTheme(resolveTheme("system"), "system");
        }
      };
      if (typeof mediaQuery.addEventListener === "function") {
        mediaQuery.addEventListener("change", handleSystemChange);
      } else if (typeof mediaQuery.addListener === "function") {
        mediaQuery.addListener(handleSystemChange);
      }
    } catch (mqErr) {
      console.debug("matchMedia listener not supported:", mqErr);
    }
  }
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initThemeToggle);
  } else {
    initThemeToggle();
  }
}
