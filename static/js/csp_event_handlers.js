/**
 * Delegated DOM Event Handlers for Strict CSP Compliance (#3409)
 * ==============================================================
 * Replaces inline onclick/onchange/onsubmit/oninput attributes with declarative
 * data-csp-* hooks so templates require zero 'unsafe-inline' scripts or handlers.
 */
(function () {
  "use strict";

  function handleCspAction(el, evt) {
    var action = el.dataset.cspAction;
    if (!action) return;

    if (action === "history-back") {
      evt.preventDefault();
      window.history.back();
    } else if (action === "reload") {
      evt.preventDefault();
      window.location.reload();
    } else if (action === "print") {
      evt.preventDefault();
      window.print();
    } else if (action === "hide-parent") {
      if (el.parentElement) el.parentElement.classList.add("d-none");
    } else if (action === "hide-target") {
      var hideTarget = document.getElementById(el.dataset.cspTarget || "");
      if (hideTarget) hideTarget.classList.add("d-none");
    } else if (action === "remove-target") {
      var removeTarget = document.getElementById(el.dataset.cspTarget || "");
      if (removeTarget) removeTarget.remove();
    } else if (action === "show-modal") {
      var showDlg = document.getElementById(el.dataset.cspTarget || "");
      if (showDlg && typeof showDlg.showModal === "function") showDlg.showModal();
    } else if (action === "close-modal") {
      var closeDlg = document.getElementById(el.dataset.cspTarget || "");
      if (closeDlg && typeof closeDlg.close === "function") closeDlg.close();
    } else if (action === "reset-skill-filter") {
      var searchInput = document.getElementById("skillSearchInput");
      var prioritySel = document.getElementById("skillPriorityFilter");
      if (searchInput) searchInput.value = "";
      if (prioritySel) prioritySel.value = "ALL";
      if (searchInput) searchInput.dispatchEvent(new Event("input"));
    }
  }

  document.addEventListener("click", function (evt) {
    var stopEl = evt.target && evt.target.closest ? evt.target.closest("[data-csp-stop-propagation='true']") : null;
    if (stopEl) {
      evt.stopPropagation();
    }

    var confirmEl = evt.target && evt.target.closest ? evt.target.closest("button[data-csp-confirm], a[data-csp-confirm]") : null;
    if (confirmEl) {
      var msg = confirmEl.dataset.cspConfirm || "Are you sure?";
      if (!window.confirm(msg)) {
        evt.preventDefault();
        return;
      }
    }

    var actionEl = evt.target && evt.target.closest ? evt.target.closest("[data-csp-action]") : null;
    if (actionEl) {
      handleCspAction(actionEl, evt);
    }
  });

  document.addEventListener("change", function (evt) {
    var el = evt.target && evt.target.closest ? evt.target.closest("[data-csp-submit-on-change='true']") : null;
    if (el && el.form) {
      el.form.submit();
    }
  });

  document.addEventListener("input", function (evt) {
    var el = evt.target && evt.target.closest ? evt.target.closest("[data-csp-text-target]") : null;
    if (!el) return;
    var target = document.getElementById(el.dataset.cspTextTarget || "");
    if (target) {
      var suffix = el.dataset.cspTextSuffix || "";
      target.textContent = String(el.value) + suffix;
    }
  });

  document.addEventListener("submit", function (evt) {
    var form = evt.target && evt.target.closest ? evt.target.closest("form[data-csp-confirm]") : null;
    if (!form) return;
    var msg = form.dataset.cspConfirm || "Are you sure?";
    if (!window.confirm(msg)) {
      evt.preventDefault();
    }
  });
})();
