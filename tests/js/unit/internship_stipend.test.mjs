// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import {
  computeNetMonthlyStipend,
  initInternshipStipendTools,
} from "../../../static/js/modules/internship_stipend.js";

describe("internship_stipend module (#2713)", () => {
  it("computes net monthly gain and loss accurately", () => {
    const gain = computeNetMonthlyStipend({
      monthlyStipend: 35000,
      monthlyReimbursement: 1500,
      monthlyLivingCost: 16000,
      monthlyTravelCost: 2500,
      oneTimeRelocationCost: 6000,
      durationMonths: 3,
    });
    expect(gain.totalMonthlyInflow).toBe(36500);
    expect(gain.totalMonthlyCost).toBe(20500);
    expect(gain.netMonthlyBalance).toBe(16000);
    expect(gain.outcomeLabel).toBe("Net Monthly Gain");

    const loss = computeNetMonthlyStipend({
      monthlyStipend: 10000,
      monthlyLivingCost: 12000,
      monthlyTravelCost: 2000,
      oneTimeRelocationCost: 4000,
      durationMonths: 2,
    });
    expect(loss.netMonthlyBalance).toBe(-6000);
    expect(loss.outcomeLabel).toBe("Net Monthly Loss");
  });

  it("updates net outcome live on DOM input and keeps message template editable", () => {
    const templates = [
      {
        id: "t1",
        label: "Template 1",
        subject: "Relocation Question",
        body: "Hi Recruiter, could relocation be covered?",
      },
    ];

    document.body.innerHTML = `
      <form id="stipendCalculatorForm">
        <input id="inputMonthlyStipend" value="15000" />
        <input id="inputMonthlyReimbursement" value="0" />
        <input id="inputMonthlyLiving" value="18000" />
        <input id="inputMonthlyTravel" value="2000" />
        <input id="inputOneTimeRelocation" value="4000" />
        <input id="inputOtherMonthly" value="0" />
        <input id="inputDurationMonths" value="2" />
      </form>
      <span id="calcOutcomeBadge"></span>
      <div id="calcNetMonthlyValue"></div>
      <span id="calcTotalInflow"></span>
      <span id="calcTotalCost"></span>
      <span id="calcTotalDurationNet"></span>
      <select id="selectStipendTemplate"><option value="t1">Template 1</option></select>
      <input id="editableTemplateSubject" />
      <textarea id="editableTemplateBody"></textarea>
      <button type="button" id="btnResetStipendTemplate">Reset</button>
      <button type="button" id="btnCopyStipendMessage">Copy</button>
      <span id="templateCopyStatus"></span>
      <script id="stipendTemplatesData" type="application/json">${JSON.stringify(templates)}</script>
    `;

    initInternshipStipendTools();

    expect(document.getElementById("calcOutcomeBadge").textContent).toBe("Net Monthly Loss");
    expect(document.getElementById("calcNetMonthlyValue").textContent).toContain("-₹7,000");

    // Change stipend to 30000 -> updates live to Gain
    const stipendInp = document.getElementById("inputMonthlyStipend");
    stipendInp.value = "30000";
    stipendInp.dispatchEvent(new Event("input"));
    expect(document.getElementById("calcOutcomeBadge").textContent).toBe("Net Monthly Gain");
    expect(document.getElementById("calcNetMonthlyValue").textContent).toContain("+₹8,000");

    // Message template is editable
    const bodyEl = document.getElementById("editableTemplateBody");
    bodyEl.value = "Custom edited message to recruiter";
    expect(bodyEl.value).toBe("Custom edited message to recruiter");
  });
});
