/**
 * Sticky Analysis Section Navigation & Accessible Scrollspy (#2439)
 * =================================================================
 * - Filters section anchors to targets present in the rendered report.
 * - Smooth-scrolls (or jumps immediately under reduced motion) on click/Enter.
 * - Highlights the currently visible section while scrolling (`aria-current`).
 * - Supports mobile collapsible dropdown toggle + Escape / Arrow key navigation.
 */
(function (root, factory) {
  if (typeof module !== "undefined" && module.exports) {
    module.exports = factory();
  } else {
    var api = factory();
    root.AnalysisSectionNav = api;
    if (typeof document !== "undefined") {
      if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", function () {
          api.initAnalysisSectionNav(document);
        });
      } else {
        api.initAnalysisSectionNav(document);
      }
    }
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function checkReducedMotion(rootDoc) {
    var doc = rootDoc || (typeof document !== "undefined" ? document : null);
    if (typeof isReducedMotion === "function") {
      try {
        return Boolean(isReducedMotion());
      } catch (_err) {}
    }
    if (doc && doc.documentElement) {
      if (
        doc.documentElement.getAttribute("data-reduced-motion") === "true" ||
        (doc.documentElement.classList &&
          doc.documentElement.classList.contains("reduced-motion"))
      ) {
        return true;
      }
    }
    if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
      try {
        return Boolean(window.matchMedia("(prefers-reduced-motion: reduce)").matches);
      } catch (_err) {}
    }
    return false;
  }

  function computeActiveSectionId(sections, scrollY, stickyOffsetPx) {
    if (!sections || !sections.length) return null;
    var threshold = Number(scrollY || 0) + Number(stickyOffsetPx || 140);
    var activeId = sections[0].id;
    for (var i = 0; i < sections.length; i++) {
      var sec = sections[i];
      if (sec.top <= threshold) {
        activeId = sec.id;
      }
    }
    return activeId;
  }

  function getScrollBehavior(reduced) {
    return reduced ? "auto" : "smooth";
  }

  function focusSectionTarget(targetEl) {
    if (!targetEl) return;
    if (!targetEl.hasAttribute("tabindex")) {
      targetEl.setAttribute("tabindex", "-1");
    }
    try {
      targetEl.focus({ preventScroll: true });
    } catch (_err) {
      try {
        targetEl.focus();
      } catch (_err2) {}
    }
  }

  function initAnalysisSectionNav(rootDoc) {
    var doc = rootDoc || (typeof document !== "undefined" ? document : null);
    if (!doc) return null;
    var navEl = doc.getElementById("analysisSectionNav");
    if (!navEl) return null;

    var dropdownBtn = doc.getElementById("analysisSectionDropdownBtn");
    var dropdownMenu = doc.getElementById("analysisSectionDropdownMenu");
    var activeLabelEl = doc.getElementById("analysisSectionActiveLabel");

    var allLinks = Array.prototype.slice.call(navEl.querySelectorAll(".analysis-section-link"));
    var sectionMap = {};
    var sectionOrder = [];

    for (var i = 0; i < allLinks.length; i++) {
      var link = allLinks[i];
      var targetId = link.getAttribute("data-section-target") || "";
      var targetEl = targetId ? doc.getElementById(targetId) : null;
      if (!targetEl) {
        var li = link.parentElement;
        if (li && li.classList) li.classList.add("d-none");
        continue;
      }
      if (!sectionMap[targetId]) {
        sectionMap[targetId] = {
          id: targetId,
          el: targetEl,
          label: (link.textContent || "").trim(),
          links: [],
        };
        sectionOrder.push(sectionMap[targetId]);
      }
      sectionMap[targetId].links.push(link);
    }

    if (!sectionOrder.length) {
      navEl.classList.add("d-none");
      return null;
    }

    var currentActiveId = sectionOrder[0].id;

    function setActiveSection(targetId) {
      if (!sectionMap[targetId]) return;
      currentActiveId = targetId;
      for (var k = 0; k < sectionOrder.length; k++) {
        var item = sectionOrder[k];
        var isActive = item.id === targetId;
        for (var m = 0; m < item.links.length; m++) {
          var anchor = item.links[m];
          if (anchor.classList) {
            anchor.classList.toggle("is-active", isActive);
          }
          if (isActive) {
            anchor.setAttribute("aria-current", "location");
          } else {
            anchor.removeAttribute("aria-current");
          }
        }
      }
      if (activeLabelEl) {
        activeLabelEl.textContent = sectionMap[targetId].label;
      }
    }

    function setDropdownOpen(open) {
      if (!dropdownBtn || !dropdownMenu) return;
      dropdownBtn.setAttribute("aria-expanded", open ? "true" : "false");
      if (dropdownMenu.classList) {
        dropdownMenu.classList.toggle("d-none", !open);
      }
    }

    function closeDropdown(returnFocus) {
      setDropdownOpen(false);
      if (returnFocus && dropdownBtn && typeof dropdownBtn.focus === "function") {
        dropdownBtn.focus();
      }
    }

    function scrollToTarget(targetId) {
      var info = sectionMap[targetId];
      if (!info || !info.el) return;
      setActiveSection(targetId);
      closeDropdown(false);
      var behavior = getScrollBehavior(checkReducedMotion(doc));
      if (typeof info.el.scrollIntoView === "function") {
        try {
          info.el.scrollIntoView({ behavior: behavior, block: "start" });
        } catch (_err) {
          info.el.scrollIntoView();
        }
      }
      focusSectionTarget(info.el);
    }

    for (var j = 0; j < allLinks.length; j++) {
      allLinks[j].addEventListener("click", function (event) {
        var tid = event.currentTarget.getAttribute("data-section-target");
        if (tid && sectionMap[tid]) {
          event.preventDefault();
          scrollToTarget(tid);
        }
      });
    }

    if (dropdownBtn && dropdownMenu) {
      dropdownBtn.addEventListener("click", function () {
        var expanded = dropdownBtn.getAttribute("aria-expanded") === "true";
        setDropdownOpen(!expanded);
        if (!expanded) {
          var activeItem = dropdownMenu.querySelector(".analysis-section-link.is-active");
          var firstItem = activeItem || dropdownMenu.querySelector(".analysis-section-link");
          if (firstItem && typeof firstItem.focus === "function") {
            firstItem.focus();
          }
        }
      });

      dropdownMenu.addEventListener("keydown", function (event) {
        var visibleItems = Array.prototype.slice.call(
          dropdownMenu.querySelectorAll("li:not(.d-none) .analysis-section-link")
        );
        if (!visibleItems.length) return;
        var currIdx = visibleItems.indexOf(doc.activeElement);
        if (event.key === "Escape") {
          event.preventDefault();
          closeDropdown(true);
        } else if (event.key === "ArrowDown") {
          event.preventDefault();
          var nextIdx = currIdx >= 0 ? (currIdx + 1) % visibleItems.length : 0;
          visibleItems[nextIdx].focus();
        } else if (event.key === "ArrowUp") {
          event.preventDefault();
          var prevIdx =
            currIdx > 0 ? currIdx - 1 : visibleItems.length - 1;
          visibleItems[prevIdx].focus();
        }
      });

      doc.addEventListener("click", function (event) {
        if (!navEl.contains(event.target)) {
          setDropdownOpen(false);
        }
      });
    }

    var desktopList = doc.getElementById("analysisSectionList");
    if (desktopList) {
      desktopList.addEventListener("keydown", function (event) {
        var visibleDesktop = Array.prototype.slice.call(
          desktopList.querySelectorAll("li:not(.d-none) .analysis-section-link")
        );
        if (!visibleDesktop.length) return;
        var idx = visibleDesktop.indexOf(doc.activeElement);
        if (idx < 0) return;
        if (event.key === "ArrowRight") {
          event.preventDefault();
          visibleDesktop[(idx + 1) % visibleDesktop.length].focus();
        } else if (event.key === "ArrowLeft") {
          event.preventDefault();
          visibleDesktop[(idx - 1 + visibleDesktop.length) % visibleDesktop.length].focus();
        }
      });
    }

    function updateActiveFromScroll() {
      var scrollTop =
        (typeof window !== "undefined" && typeof window.scrollY === "number"
          ? window.scrollY
          : 0) ||
        (doc.documentElement ? doc.documentElement.scrollTop : 0) ||
        0;
      var snapshots = [];
      for (var s = 0; s < sectionOrder.length; s++) {
        var secEl = sectionOrder[s].el;
        var rectTop =
          typeof secEl.getBoundingClientRect === "function"
            ? secEl.getBoundingClientRect().top + scrollTop
            : secEl.offsetTop || 0;
        snapshots.push({ id: sectionOrder[s].id, top: rectTop });
      }
      var nextId = computeActiveSectionId(snapshots, scrollTop, 160);
      if (nextId && nextId !== currentActiveId) {
        setActiveSection(nextId);
      }
    }

    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      var ticking = false;
      window.addEventListener(
        "scroll",
        function () {
          if (ticking) return;
          ticking = true;
          var run = function () {
            ticking = false;
            updateActiveFromScroll();
          };
          if (typeof window.requestAnimationFrame === "function") {
            window.requestAnimationFrame(run);
          } else {
            run();
          }
        },
        { passive: true }
      );
    }

    setActiveSection(currentActiveId);
    return {
      setActiveSection: setActiveSection,
      scrollToTarget: scrollToTarget,
      getActiveSectionId: function () {
        return currentActiveId;
      },
      updateActiveFromScroll: updateActiveFromScroll,
    };
  }

  return {
    checkReducedMotion: checkReducedMotion,
    computeActiveSectionId: computeActiveSectionId,
    getScrollBehavior: getScrollBehavior,
    initAnalysisSectionNav: initAnalysisSectionNav,
  };
});
