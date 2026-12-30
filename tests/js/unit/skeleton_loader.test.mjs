import fs from "node:fs";
import path from "node:path";
import { describe, it, expect, beforeEach, vi } from "vitest";
import { SkeletonLoader } from "../../../static/js/modules/skeleton-loader.js";

describe("SkeletonLoader centralized utility", () => {
  let container;

  beforeEach(() => {
    document.body.innerHTML = "";
    document.documentElement.classList.remove("reduced-motion");
    document.documentElement.removeAttribute("data-reduced-motion");
    container = document.createElement("div");
    container.id = "region";
    document.body.appendChild(container);
  });

  it("shows a skeleton with proper ARIA attributes and hides it cleanly", () => {
    SkeletonLoader.show(container, "dashboard", { count: 6 });

    expect(SkeletonLoader.isLoading(container)).toBe(true);
    expect(container.getAttribute("aria-busy")).toBe("true");
    expect(container.getAttribute("data-skeleton-active")).toBe("true");
    expect(container.getAttribute("data-skeleton-type")).toBe("dashboard");

    const roots = container.querySelectorAll("[data-skeleton-root]");
    expect(roots.length).toBe(1);

    const statusNodes = container.querySelectorAll('[role="status"]');
    expect(statusNodes.length).toBe(1);
    expect(statusNodes[0].textContent).toMatch(/loading/i);

    const decorative = container.querySelector(".skeleton-dashboard");
    expect(decorative.getAttribute("aria-hidden")).toBe("true");

    expect(container.querySelectorAll(".skeleton-stat-card").length).toBe(6);

    SkeletonLoader.hide(container);
    expect(SkeletonLoader.isLoading(container)).toBe(false);
    expect(container.getAttribute("aria-busy")).toBeNull();
    expect(container.querySelectorAll("[data-skeleton-root]").length).toBe(0);
  });

  it("supports all 10 required skeleton types and aliases", () => {
    const types = [
      "dashboard",
      "resume-analysis",
      "job-listing",
      "mock-interview",
      "skill-gap",
      "table",
      "card",
      "stat-card",
      "list",
      "profile",
    ];
    expect(SkeletonLoader.TYPES).toEqual(types);

    for (const type of types) {
      SkeletonLoader.show(container, type);
      expect(container.getAttribute("data-skeleton-type")).toBe(type);
      expect(container.querySelectorAll("[data-skeleton-root]").length).toBe(1);
      expect(container.querySelectorAll('[role="status"]').length).toBe(1);
    }

    SkeletonLoader.show(container, "jobs", { layout: "list", count: 3 });
    expect(container.getAttribute("data-skeleton-type")).toBe("job-listing");
    expect(container.querySelectorAll(".skeleton-job-list .skeleton-card").length).toBe(3);

    SkeletonLoader.show(container, "stats", { count: 4 });
    expect(container.getAttribute("data-skeleton-type")).toBe("stat-card");
    expect(container.querySelectorAll(".skeleton-stat-card").length).toBe(4);
  });

  it("does not duplicate skeleton DOM nodes on repeated show() calls", () => {
    SkeletonLoader.show(container, "card", { count: 2 });
    SkeletonLoader.show(container, "card", { count: 3 });
    SkeletonLoader.show(container, "list", { rows: 4 });

    expect(container.querySelectorAll("[data-skeleton-root]").length).toBe(1);
    expect(container.querySelectorAll('[role="status"]').length).toBe(1);
    expect(container.querySelectorAll(".skeleton-list-item").length).toBe(4);
  });

  it("replaces skeleton safely and escapes plain text strings without XSS", () => {
    SkeletonLoader.show(container, "card");
    SkeletonLoader.replace(container, "<img src=x onerror=alert(1)>Safe text");

    expect(SkeletonLoader.isLoading(container)).toBe(false);
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toBe("<img src=x onerror=alert(1)>Safe text");

    const p = document.createElement("p");
    p.textContent = "Real content";
    SkeletonLoader.show(container, "card");
    SkeletonLoader.replace(container, p);
    expect(container.firstChild).toBe(p);
    expect(container.textContent).toBe("Real content");
  });

  it("replaces skeleton with accessible error state and invokes retry callback", () => {
    const retrySpy = vi.fn();
    SkeletonLoader.show(container, "job-listing");
    SkeletonLoader.showError(
      container,
      "Unable to load job recommendations. Please try again.",
      retrySpy,
      { title: "Request Failed", backUrl: "/dashboard", backLabel: "Back to dashboard" }
    );

    expect(SkeletonLoader.isLoading(container)).toBe(false);
    expect(container.querySelector("[data-skeleton-root]")).toBeNull();

    const alert = container.querySelector('[role="alert"]');
    expect(alert).not.toBeNull();
    expect(alert.textContent).toContain("Unable to load job recommendations.");
    expect(alert.textContent).toContain("Request Failed");

    const retryBtn = container.querySelector("[data-skeleton-retry]");
    expect(retryBtn).not.toBeNull();
    expect(retryBtn.tagName).toBe("BUTTON");
    retryBtn.click();
    expect(retrySpy).toHaveBeenCalledTimes(1);
    expect(retryBtn.disabled).toBe(true);

    const backLink = alert.querySelector('a[href="/dashboard"]');
    expect(backLink).not.toBeNull();
    expect(backLink.textContent).toBe("Back to dashboard");
  });

  it("escapes untrusted HTML inside error and empty messages", () => {
    SkeletonLoader.showError(container, "<script>window.__xss=1</script>Oops");
    expect(container.querySelector("script")).toBeNull();
    expect(container.textContent).toContain("<script>window.__xss=1</script>Oops");

    SkeletonLoader.showEmpty(container, "<b>No records</b>");
    expect(container.querySelector("b")).toBeNull();
    expect(container.textContent).toContain("<b>No records</b>");
  });

  it("distinguishes empty state from loading and error states", () => {
    SkeletonLoader.show(container, "list");
    expect(container.querySelector("[data-skeleton-empty]")).toBeNull();

    const actionSpy = vi.fn();
    SkeletonLoader.showEmpty(container, "No applications recorded yet.", {
      title: "Nothing here",
      actionLabel: "Reset filters",
      actionCallback: actionSpy,
    });

    expect(SkeletonLoader.isLoading(container)).toBe(false);
    expect(container.querySelector('[role="alert"]')).toBeNull();
    const emptyEl = container.querySelector("[data-skeleton-empty]");
    expect(emptyEl).not.toBeNull();
    expect(emptyEl.getAttribute("role")).toBe("status");
    emptyEl.querySelector("button").click();
    expect(actionSpy).toHaveBeenCalledTimes(1);
  });

  it("keeps multiple skeleton containers completely independent", () => {
    const second = document.createElement("div");
    document.body.appendChild(second);

    SkeletonLoader.show(container, "dashboard");
    SkeletonLoader.show(second, "table", { rows: 3, cols: 4 });

    SkeletonLoader.hide(container);
    expect(SkeletonLoader.isLoading(container)).toBe(false);
    expect(SkeletonLoader.isLoading(second)).toBe(true);
    expect(second.querySelectorAll("tbody tr").length).toBe(3);

    SkeletonLoader.showError(second, "Failed");
    expect(SkeletonLoader.isLoading(second)).toBe(false);
    expect(container.querySelector('[role="alert"]')).toBeNull();
  });

  it("renders valid table-body skeleton rows, empty row, and error row", () => {
    const table = document.createElement("table");
    const tbody = document.createElement("tbody");
    table.appendChild(tbody);
    document.body.appendChild(table);

    SkeletonLoader.show(tbody, "table", { rows: 4, cols: 7, tableBodyMode: true });
    expect(tbody.getAttribute("aria-busy")).toBe("true");
    expect(tbody.querySelectorAll("tr.skeleton-table-row").length).toBe(4);
    expect(tbody.querySelectorAll("tr.skeleton-table-row td").length).toBe(28);
    expect(tbody.querySelectorAll('tr[role="status"]').length).toBe(1);

    SkeletonLoader.showError(tbody, "Table error", () => {}, { cols: 7, tableBodyMode: true });
    expect(tbody.getAttribute("aria-busy")).toBeNull();
    expect(tbody.querySelector("tr td").getAttribute("colspan")).toBe("7");
    expect(tbody.querySelector('[role="alert"]')).not.toBeNull();

    SkeletonLoader.showEmpty(tbody, "Empty table", { cols: 7, tableBodyMode: true });
    expect(tbody.querySelector("tr td").getAttribute("colspan")).toBe("7");
    expect(tbody.querySelector('[role="alert"]')).toBeNull();
    expect(tbody.querySelector("[data-skeleton-empty]")).not.toBeNull();
  });

  it("preserves existing DOM content and event listeners with preserveContent", () => {
    const input = document.createElement("textarea");
    input.value = "Active mock interview answer";
    const onInput = vi.fn();
    input.addEventListener("input", onInput);
    container.appendChild(input);

    SkeletonLoader.show(container, "mock-interview", { preserveContent: true });
    expect(input.classList.contains("d-none")).toBe(true);
    expect(input.value).toBe("Active mock interview answer");

    SkeletonLoader.hide(container);
    expect(input.classList.contains("d-none")).toBe(false);
    expect(input.value).toBe("Active mock interview answer");
    input.dispatchEvent(new Event("input"));
    expect(onInput).toHaveBeenCalledTimes(1);
  });

  it("disables shimmer animation when reduced motion is active", () => {
    document.documentElement.classList.add("reduced-motion");
    SkeletonLoader.show(container, "card");

    const root = container.querySelector("[data-skeleton-root]");
    expect(root.classList.contains("skeleton-static")).toBe(true);
    expect(container.querySelectorAll(".skeleton-shimmer").length).toBe(0);
    expect(container.querySelectorAll(".skeleton-static").length).toBeGreaterThan(0);

    const cssPath = path.resolve(process.cwd(), "static/css/components/skeleton.css");
    const css = fs.readFileSync(cssPath, "utf8");
    expect(css).toContain("--skeleton-base");
    expect(css).toContain("--skeleton-highlight");
    expect(css).toContain("--skeleton-radius");
    expect(css).toContain("--skeleton-animation-duration");
    expect(css).toContain('[data-bs-theme="dark"]');
    expect(css).toContain("@media (prefers-reduced-motion: reduce)");
  });

  it("aborts superseded requests via createRequestGuard()", () => {
    const guard = SkeletonLoader.createRequestGuard();
    const first = guard.next();
    expect(first.isCurrent()).toBe(true);
    expect(first.signal.aborted).toBe(false);

    const second = guard.next();
    expect(first.signal.aborted).toBe(true);
    expect(first.isCurrent()).toBe(false);
    expect(second.isCurrent()).toBe(true);
    expect(second.signal.aborted).toBe(false);

    guard.abort();
    expect(second.signal.aborted).toBe(true);
    expect(second.isCurrent()).toBe(false);
  });
});
