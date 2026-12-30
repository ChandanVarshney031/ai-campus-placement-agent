# UI Style Guide

Conventions for building accessible, consistent, theme-aware templates in **AI Campus Placement Agent**.

## Themes (Light & Dark Mode)

- Use Bootstrap 5.3 theme-aware utilities (`bg-body`, `bg-body-tertiary`, `text-body`, `text-body-secondary`, `border-subtle`) instead of hardcoded `bg-white` or `text-dark` classes.
- Always test both light and dark modes (`[data-bs-theme="dark"]`) and maintain at least **4.5:1** text contrast (WCAG AA) for body text, buttons, badges, and placeholders.
- Load `static/js/theme_session.js` on every standalone page so user theme selection persists across navigation.

## Spacing & Bootstrap 5 Rules

- Use valid Bootstrap 5 spacing utilities (`0`, `1`, `2`, `3`, `4`, `5`, `auto`). Do **not** use Tailwind-style `.5` classes (`p-1.5`, `px-1.5`, `py-1.5`).
- Keep interactive touch targets at least `44px` tall on mobile (`min-height: 44px`).
- Avoid `display: inline-flex` on native `<select>` elements (Chromium breaks the dropdown arrow onto a second line).

## Accessibility

- Every page should include one semantic `<h1>` and a `<main id="main-content" tabindex="-1">` landmark.
- Inline form validation errors must use `role="alert"` and avoid blocking `window.alert()` dialogs.
- External `target="_blank"` links must include `rel="noopener noreferrer"`.
- Icon-only buttons and toggles must declare descriptive `aria-label` attributes (and `aria-pressed` for toggles).

## Branding

- Render `{{ branding.product_name }}` dynamically and include `_brand_head.html` so white-label branding tokens apply consistently.
- Standardize default `theme-color` meta tags to `#2563eb`.

## Skeleton Loading System

Use the centralized skeleton system instead of ad-hoc spinners or per-page placeholders. Do not show skeletons on server-rendered content that is already present on initial load, and never add artificial delays.

### Shared Assets

- Stylesheet: `static/css/components/skeleton.css` (included in `templates/base.html` and standalone templates: `dashboard.html`, `index.html`, `interview.html`, `interview_experiences.html`, `applications.html`).
- JavaScript ES module: `static/js/modules/skeleton-loader.js` (also attached as `window.SkeletonLoader` and re-exported by `static/js/modules/common.js`).
- Jinja partials: `templates/components/skeletons/` (`_macros.html`, `dashboard.html`, `resume_analysis.html`, `job_listing.html`, `mock_interview.html`, `skill_gap.html`, `table.html`, `card.html`, `stats.html`, `list.html`, `profile.html`).

### CSS Design Tokens

- `--skeleton-base`: Neutral placeholder fill (light `#e2e8f0`, dark `#21262d`).
- `--skeleton-highlight`: Compositor-only `transform` shimmer highlight (light `#f8fafc`, dark `#30363d`).
- `--skeleton-radius` / `--skeleton-radius-sm`: Reuses `--border-radius-md` / `--border-radius-sm`.
- `--skeleton-animation-duration`: Shimmer cycle duration (`1.5s`).
- `--skeleton-error-bg`, `--skeleton-error-border`, `--skeleton-error-ink`: Theme-aware alert tokens.
- Under `@media (prefers-reduced-motion: reduce)`, `html.reduced-motion`, or `[data-reduced-motion="true"]`, shimmer animations are disabled and static neutral shapes remain visible.

### JavaScript API (`SkeletonLoader`)

All DOM construction uses safe `document.createElement` / `textContent` APIs (never raw `innerHTML`).

- `SkeletonLoader.show(container, type, options)`: Shows one accessible skeleton (`aria-busy="true"`, single polite `role="status"` label, `aria-hidden="true"` shapes). Replaces any existing skeleton so repeated calls never duplicate nodes. Options: `count`, `rows`, `cols`, `width`, `animated`, `layout` (`"card"` | `"list"`), `label`, `showHeader`, `showFooter`, `includeInput`, `preserveContent`, `tableBodyMode`.
- `SkeletonLoader.hide(container)`: Removes skeleton/error/empty overlays, restores preserved children, and clears `aria-busy`.
- `SkeletonLoader.replace(container, content)`: Clears loading state and inserts a `Node`, `DocumentFragment`, node array, or escaped plain text string.
- `SkeletonLoader.showError(container, message, retryCallback, options)`: Clears skeleton and `aria-busy`, renders a `role="alert"` error card with a keyboard-accessible Retry button (disabled on click to prevent duplicate submits) and optional `backUrl`/`backLabel`.
- `SkeletonLoader.showEmpty(container, message, options)`: Renders a calm `role="status"` empty state distinct from loading and error states (for valid 0-record responses).
- `SkeletonLoader.isLoading(container)`: Returns `true` while an active skeleton is displayed.
- `SkeletonLoader.createRequestGuard()`: Returns an `AbortController`-backed guard (`next()`, `abort()`, `isCurrent(id)`, `signal`) to cancel stale requests when users switch filters or views rapidly.

### Supported Types

`dashboard`, `resume-analysis`, `job-listing` (`card`/`list`), `mock-interview`, `skill-gap`, `table` (including `<tbody>` mode via `tableBodyMode: true`), `card`, `stat-card` (`stats`), `list`, `profile`.

### Loading State Lifecycle

- `IDLE -> LOADING -> SUCCESS`: Call `show()`, fetch with `guard.signal`, verify `req.isCurrent()`, call `hide()` (or `replace()`), and render real content (or `showEmpty()` for 0 records).
- `IDLE -> LOADING -> ERROR`: On non-abort failure, call `showError()` with a retry callback so the skeleton never stays stuck visible.
- Active interactive sessions (e.g. mock interview timers and inputs) must pass `preserveContent: true` or scope the skeleton strictly to the async sub-region (such as the evaluation bubble).
