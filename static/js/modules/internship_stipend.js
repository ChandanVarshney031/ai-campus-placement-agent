/**
 * Internship Stipend vs. Living Cost Calculator & Editable Message Templates (#2713)
 */

function toNonNeg(val, fallback = 0) {
  const n = Number(val);
  if (!Number.isFinite(n) || n < 0) return fallback;
  return n;
}

/**
 * Computes net monthly gain or loss given stipend, reimbursements, and expenses.
 * @param {{
 *   monthlyStipend?: number,
 *   monthlyReimbursement?: number,
 *   monthlyLivingCost?: number,
 *   monthlyTravelCost?: number,
 *   oneTimeRelocationCost?: number,
 *   otherMonthlyCost?: number,
 *   durationMonths?: number,
 * }} inputs
 */
export function computeNetMonthlyStipend(inputs = {}) {
  const stipend = toNonNeg(inputs.monthlyStipend, 0);
  const reimbursement = toNonNeg(inputs.monthlyReimbursement, 0);
  const living = toNonNeg(inputs.monthlyLivingCost, 0);
  const travel = toNonNeg(inputs.monthlyTravelCost, 0);
  const relocation = toNonNeg(inputs.oneTimeRelocationCost, 0);
  const other = toNonNeg(inputs.otherMonthlyCost, 0);

  let months = Math.round(Number(inputs.durationMonths) || 2);
  if (!Number.isFinite(months) || months < 1) months = 1;
  months = Math.min(24, months);

  const monthlyRelocationAmortized = Math.round((relocation / months) * 100) / 100;
  const totalMonthlyInflow = Math.round((stipend + reimbursement) * 100) / 100;
  const totalMonthlyCost =
    Math.round((living + travel + monthlyRelocationAmortized + other) * 100) / 100;
  const netMonthlyBalance = Math.round((totalMonthlyInflow - totalMonthlyCost) * 100) / 100;
  const totalDurationNet = Math.round(netMonthlyBalance * months * 100) / 100;

  let outcome = "break_even";
  let outcomeLabel = "Break-Even";
  if (netMonthlyBalance > 0) {
    outcome = "gain";
    outcomeLabel = "Net Monthly Gain";
  } else if (netMonthlyBalance < 0) {
    outcome = "loss";
    outcomeLabel = "Net Monthly Loss";
  }

  return {
    durationMonths: months,
    totalMonthlyInflow,
    monthlyRelocationAmortized,
    totalMonthlyCost,
    netMonthlyBalance,
    totalDurationNet,
    outcome,
    outcomeLabel,
  };
}

export function initInternshipStipendTools() {
  if (typeof document === "undefined") return;
  const form = document.getElementById("stipendCalculatorForm");
  const templatesScript = document.getElementById("stipendTemplatesData");
  const templateSelect = document.getElementById("selectStipendTemplate");
  const subjectInput = document.getElementById("editableTemplateSubject");
  const bodyTextarea = document.getElementById("editableTemplateBody");
  const copyBtn = document.getElementById("btnCopyStipendMessage");
  const resetTemplateBtn = document.getElementById("btnResetStipendTemplate");

  let templates = [];
  if (templatesScript) {
    try {
      templates = JSON.parse(templatesScript.textContent || "[]");
    } catch {
      templates = [];
    }
  }

  function updateCalculator() {
    if (!form) return;
    const result = computeNetMonthlyStipend({
      monthlyStipend: document.getElementById("inputMonthlyStipend")?.value,
      monthlyReimbursement: document.getElementById("inputMonthlyReimbursement")?.value,
      monthlyLivingCost: document.getElementById("inputMonthlyLiving")?.value,
      monthlyTravelCost: document.getElementById("inputMonthlyTravel")?.value,
      oneTimeRelocationCost: document.getElementById("inputOneTimeRelocation")?.value,
      otherMonthlyCost: document.getElementById("inputOtherMonthly")?.value,
      durationMonths: document.getElementById("inputDurationMonths")?.value,
    });

    const netEl = document.getElementById("calcNetMonthlyValue");
    const outcomeBadge = document.getElementById("calcOutcomeBadge");
    const inflowEl = document.getElementById("calcTotalInflow");
    const costEl = document.getElementById("calcTotalCost");
    const totalPeriodEl = document.getElementById("calcTotalDurationNet");

    const absFmt = Math.abs(result.netMonthlyBalance).toLocaleString("en-IN", {
      maximumFractionDigits: 0,
    });
    const sign = result.netMonthlyBalance < 0 ? "-" : result.netMonthlyBalance > 0 ? "+" : "";

    if (netEl) netEl.textContent = `${sign}₹${absFmt} / month`;
    if (outcomeBadge) {
      outcomeBadge.textContent = result.outcomeLabel;
      outcomeBadge.className = `badge rounded-pill px-3 py-1 small ${
        result.outcome === "gain"
          ? "bg-success text-white"
          : result.outcome === "loss"
            ? "bg-danger text-white"
            : "bg-secondary text-white"
      }`;
    }
    if (inflowEl) {
      inflowEl.textContent = `₹${Math.round(result.totalMonthlyInflow).toLocaleString("en-IN")}`;
    }
    if (costEl) {
      costEl.textContent = `₹${Math.round(result.totalMonthlyCost).toLocaleString("en-IN")}`;
    }
    if (totalPeriodEl) {
      const periodSign = result.totalDurationNet < 0 ? "-" : result.totalDurationNet > 0 ? "+" : "";
      const periodAbs = Math.abs(Math.round(result.totalDurationNet)).toLocaleString("en-IN");
      totalPeriodEl.textContent = `${periodSign}₹${periodAbs} over ${result.durationMonths} mo`;
    }
  }

  function loadSelectedTemplate() {
    if (!templateSelect || !templates.length) return;
    const found = templates.find((t) => t.id === templateSelect.value) || templates[0];
    if (found) {
      if (subjectInput) subjectInput.value = found.subject || "";
      if (bodyTextarea) bodyTextarea.value = found.body || "";
    }
  }

  if (form) {
    form.querySelectorAll("input").forEach((inp) => {
      inp.addEventListener("input", updateCalculator);
    });
    updateCalculator();
  }

  if (templateSelect) {
    templateSelect.addEventListener("change", loadSelectedTemplate);
    loadSelectedTemplate();
  }

  if (resetTemplateBtn) {
    resetTemplateBtn.addEventListener("click", loadSelectedTemplate);
  }

  if (copyBtn) {
    copyBtn.addEventListener("click", async () => {
      const fullText = `Subject: ${subjectInput ? subjectInput.value : ""}\n\n${
        bodyTextarea ? bodyTextarea.value : ""
      }`;
      const statusEl = document.getElementById("templateCopyStatus");
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(fullText);
      }
      if (statusEl) statusEl.textContent = "Message copied to clipboard!";
    });
  }
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initInternshipStipendTools);
  } else {
    initInternshipStipendTools();
  }
}
