# Theme Flash Prevention (FOUC) & Verification Checklist (#2937)

An inline script (`templates/_theme_head.html`) runs synchronously inside `<head>` before any CSS stylesheet loads so `data-bs-theme`, `data-theme-preference`, and `style.colorScheme` are applied prior to first paint. When JavaScript is disabled, `static/css/style.css` applies dark variables under `@media (prefers-color-scheme: dark)` whenever `:root:not([data-bs-theme])` matches.

## Manual Verification Checklist

1. **First Visit (No Saved Choice)**
   - Clear `sessionStorage.themePreference` and `localStorage.theme`.
   - With OS / DevTools `prefers-color-scheme: dark`, reload `/` and `/login`: confirm no initial white/light flash and `<html data-bs-theme="dark" data-theme-preference="system">` is set before external stylesheets finish loading.
   - Switch OS / DevTools to `prefers-color-scheme: light` and reload: confirm `<html data-bs-theme="light">`.

2. **Saved Light Overrides Dark OS**
   - Switch theme selector/button to **Light** (`themePreference = "light"` / `theme = "light"`).
   - Enable OS / DevTools `prefers-color-scheme: dark` and reload across pages (`/`, `/dashboard/...`, `/login`, `/404`): confirm page immediately renders Light (`data-bs-theme="light"` wins over OS dark).

3. **Saved Dark Overrides Light OS**
   - Switch theme selector/button to **Dark** (`themePreference = "dark"` / `theme = "dark"`).
   - Set OS / DevTools to `prefers-color-scheme: light` and hard-reload across pages: confirm zero light flash and immediate Dark rendering (`data-bs-theme="dark"` wins over OS light).

4. **Disabled JavaScript**
   - Disable JavaScript in browser DevTools.
   - Set `prefers-color-scheme: dark` and reload `/` and `/login`: confirm dark background and text tokens apply automatically via `@media (prefers-color-scheme: dark)` for `:root:not([data-bs-theme])`.
   - Set `prefers-color-scheme: light` and reload: confirm light surface colors remain intact.
