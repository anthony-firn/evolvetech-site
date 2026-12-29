// 2026 US wage-tax pieces for the offer comparator. Pure functions, no DOM; tools/test_offer_compare.mjs checks them by hand.
// Federal, FICA and the 401(k)/HSA limits follow IRS and SSA notices and are exact for ordinary wages.
// State tables are the Tax Foundation's 2026 single and joint columns (CA from the FTB's 2026 indexing, MA surtax from MA DOR) and are
// approximations: other states' credits, local taxes, phase-outs (CT, others) and the payroll programs not listed in PAYROLL are left out.

export const YEAR = 2026;
export const LIMITS = { k401: 24500, hsaSelf: 4400, hsaFamily: 8750, ssWageBase: 184500 };

// [start, rate] pairs: each rate applies from its start to the next start.
const FED = {
  single: { std: 16100, brackets: [[0, .10], [12400, .12], [50400, .22], [105700, .24], [201775, .32], [256225, .35], [640600, .37]], addlMedicare: 200000 },
  joint: { std: 32200, brackets: [[0, .10], [24800, .12], [100800, .22], [211400, .24], [403550, .32], [512450, .35], [768700, .37]], addlMedicare: 250000 },
};

export function bracketTax(income, brackets, scale = 1) {
  let tax = 0;
  for (let i = 0; i < brackets.length; i++) {
    const lo = brackets[i][0] * scale, hi = i + 1 < brackets.length ? brackets[i + 1][0] * scale : Infinity;
    if (income > lo) tax += (Math.min(income, hi) - lo) * brackets[i][1];
  }
  return tax;
}

/** Federal income tax on wages: `income` is gross wages minus pre-tax deductions (401(k), health premium). */
export function federalTax(income, status = "single", index = 1) {
  const f = FED[status];
  return bracketTax(Math.max(0, income - f.std * index), f.brackets, index);
}

/** Employee Social Security + Medicare on `wages` (after the section 125 premium, before 401(k)).
 *  `otherWages` is a spouse's wages: for joint filers the 0.9% Additional Medicare Tax threshold ($250,000) applies to combined wages (Form 8959). */
export function ficaTax(wages, status = "single", otherWages = 0, index = 1) {
  const w = Math.max(0, wages), o = status === "joint" ? Math.max(0, otherWages) : 0, t = FED[status].addlMedicare;
  const ss = Math.min(w, LIMITS.ssWageBase * index) * .062;
  const medicare = w * .0145 + (Math.max(0, w + o - t) - Math.max(0, o - t)) * .009;
  return { ss, medicare, total: ss + medicare };
}

const N = null;
// code: [name, single [standard deduction, personal exemption, brackets, credit], joint [same], extras]
// Brackets are [start, rate] pairs on taxable income. Credits are the personal exemption credit (CA only; other states' credits are left out).
// Extras: surtax [threshold, rate] on taxable income above the threshold (never doubled for joint); recapture {bracket index: AGI trigger} for NY.
const s = (std, ex, br, credit = 0) => ({ std, ex, br, credit });
const NYB = [[0, .039], [8500, .044], [11700, .0515], [13900, .054], [80650, .059], [215400, .0685], [1077550, .0965], [5000000, .103], [25000000, .109]];
const NYJ = [[0, .039], [17150, .044], [23600, .0515], [27900, .054], [161550, .059], [323200, .0685], [2155350, .0965], [5000000, .103], [25000000, .109]];
const CAS = [[0, .01], [11456, .02], [27157, .04], [42861, .06], [59498, .08], [75197, .093], [384109, .103], [460927, .113], [768213, .123]];
const CAJ = [[0, .01], [22912, .02], [54314, .04], [85722, .06], [118996, .08], [150394, .093], [768218, .103], [921854, .113], [1536426, .123]];
export const STATES = {
  AL: ["Alabama", s(3000, 1500, [[0, .02], [500, .04], [3000, .05]]), s(8500, 3000, [[0, .02], [1000, .04], [6000, .05]])],
  AK: ["Alaska"],
  AZ: ["Arizona", s(8350, 0, [[0, .025]]), s(16700, 0, [[0, .025]])],
  AR: ["Arkansas", s(2470, 0, [[0, .02], [4600, .039]]), s(4940, 0, [[0, .02], [4600, .039]])],
  CA: ["California", s(5900, 0, CAS, 158), s(11800, 0, CAJ, 316), { surtax: [1000000, .01] }],
  CO: ["Colorado", s(16100, 0, [[0, .044]]), s(32200, 0, [[0, .044]])],
  CT: ["Connecticut", s(0, 15000, [[0, .02], [10000, .045], [50000, .055], [100000, .06], [200000, .065], [250000, .069], [500000, .0699]]), s(0, 24000, [[0, .02], [20000, .045], [100000, .055], [200000, .06], [400000, .065], [500000, .069], [1000000, .0699]])],
  DE: ["Delaware", s(3250, 0, [[0, 0], [2000, .022], [5000, .039], [10000, .048], [20000, .052], [25000, .0555], [60000, .066]]), s(6500, 0, [[0, 0], [2000, .022], [5000, .039], [10000, .048], [20000, .052], [25000, .0555], [60000, .066]])],
  DC: ["District of Columbia", s(16100, 0, [[0, .04], [10000, .06], [40000, .065], [60000, .085], [250000, .0925], [500000, .0975], [1000000, .1075]]), s(32200, 0, [[0, .04], [10000, .06], [40000, .065], [60000, .085], [250000, .0925], [500000, .0975], [1000000, .1075]])],
  FL: ["Florida"],
  GA: ["Georgia", s(12000, 0, [[0, .0519]]), s(24000, 0, [[0, .0519]])],
  HI: ["Hawaii", s(4400, 1144, [[0, .014], [9600, .032], [14400, .055], [19200, .064], [24000, .068], [36000, .072], [48000, .076], [125000, .079], [175000, .0825], [225000, .09], [275000, .10], [325000, .11]]), s(8800, 2288, [[0, .014], [19200, .032], [28800, .055], [38400, .064], [48000, .068], [72000, .072], [96000, .076], [250000, .079], [350000, .0825], [450000, .09], [550000, .10], [650000, .11]])],
  ID: ["Idaho", s(16100, 0, [[0, 0], [4811, .053]]), s(32200, 0, [[0, 0], [9622, .053]])],
  IL: ["Illinois", s(0, 2925, [[0, .0495]]), s(0, 5850, [[0, .0495]])],
  IN: ["Indiana", s(0, 1000, [[0, .0295]]), s(0, 2000, [[0, .0295]])],
  IA: ["Iowa", s(16100, 0, [[0, .038]]), s(32200, 0, [[0, .038]])],
  KS: ["Kansas", s(3605, 9160, [[0, .052], [23000, .0558]]), s(8240, 18320, [[0, .052], [46000, .0558]])],
  KY: ["Kentucky", s(3360, 0, [[0, .035]]), s(3360, 0, [[0, .035]])],
  LA: ["Louisiana", s(12875, 0, [[0, .03]]), s(25750, 0, [[0, .03]])],
  ME: ["Maine", s(8350, 5300, [[0, .058], [27399, .0675], [64849, .0715]]), s(16700, 10600, [[0, .058], [54849, .0675], [129749, .0715]])],
  MD: ["Maryland", s(3350, 3200, [[0, .02], [1000, .03], [2000, .04], [3000, .0475], [100000, .05], [125000, .0525], [150000, .055], [250000, .0575], [500000, .0625], [1000000, .065]]), s(6700, 6400, [[0, .02], [1000, .03], [2000, .04], [3000, .0475], [150000, .05], [175000, .0525], [225000, .055], [300000, .0575], [600000, .0625], [1200000, .065]])],
  MA: ["Massachusetts", s(0, 4400, [[0, .05]]), s(0, 8800, [[0, .05]]), { surtax: [1107750, .04] }],
  MI: ["Michigan", s(0, 5900, [[0, .0425]]), s(0, 11800, [[0, .0425]])],
  MN: ["Minnesota", s(15300, 0, [[0, .0535], [33310, .068], [109430, .0785], [203150, .0985]]), s(30600, 0, [[0, .0535], [48700, .068], [193480, .0785], [337930, .0985]])],
  MS: ["Mississippi", s(2300, 6000, [[0, 0], [10000, .04]]), s(4600, 12000, [[0, 0], [10000, .04]])],
  MO: ["Missouri", s(16100, 0, [[0, 0], [1348, .02], [2696, .025], [4044, .03], [5392, .035], [6740, .04], [8088, .045], [9436, .047]]), s(32200, 0, [[0, 0], [1348, .02], [2696, .025], [4044, .03], [5392, .035], [6740, .04], [8088, .045], [9436, .047]])],
  MT: ["Montana", s(16100, 0, [[0, .047], [47500, .0565]]), s(32200, 0, [[0, .047], [95000, .0565]])],
  NE: ["Nebraska", s(8850, 0, [[0, .0246], [4130, .0351], [24760, .0455]]), s(17700, 0, [[0, .0246], [8250, .0351], [49530, .0455]])],
  NV: ["Nevada"],
  NH: ["New Hampshire"],
  NJ: ["New Jersey", s(0, 1000, [[0, .014], [20000, .0175], [35000, .035], [40000, .05525], [75000, .0637], [500000, .0897], [1000000, .1075]]), s(0, 2000, [[0, .014], [20000, .0175], [50000, .0245], [70000, .035], [80000, .05525], [150000, .0637], [500000, .0897], [1000000, .1075]])],
  NM: ["New Mexico", s(16100, 0, [[0, .015], [5500, .032], [16500, .043], [33500, .047], [66500, .049], [210000, .059]]), s(32200, 0, [[0, .015], [8000, .032], [25000, .043], [50000, .047], [100000, .049], [315000, .059]])],
  NY: ["New York", s(8000, 0, NYB), s(16050, 0, NYJ), { recapture: { single: { 4: 107650, 5: 215400, 6: 1077550, 7: 5000000, 8: 25000000 }, joint: { 3: 107650, 4: 161550, 5: 323200, 6: 2155350, 7: 5000000, 8: 25000000 } } }],
  NC: ["North Carolina", s(12750, 0, [[0, .0399]]), s(25500, 0, [[0, .0399]])],
  ND: ["North Dakota", s(16100, 0, [[0, 0], [48475, .0195], [244825, .025]]), s(32200, 0, [[0, 0], [80975, .0195], [298075, .025]])],
  OH: ["Ohio", s(0, 2400, [[0, 0], [26050, .0275]]), s(0, 4800, [[0, 0], [26050, .0275]])],
  OK: ["Oklahoma", s(6350, 1000, [[0, 0], [3750, .025], [4900, .035], [7200, .045]]), s(12700, 2000, [[0, 0], [7500, .025], [9800, .035], [14400, .045]])],
  OR: ["Oregon", s(2910, 0, [[0, .0475], [4550, .0675], [11400, .0875], [125000, .099]]), s(5820, 0, [[0, .0475], [9100, .0675], [22800, .0875], [250000, .099]])],
  PA: ["Pennsylvania", s(0, 0, [[0, .0307]]), s(0, 0, [[0, .0307]])],
  RI: ["Rhode Island", s(11200, 5250, [[0, .0375], [82050, .0475], [186450, .0599]]), s(22400, 10500, [[0, .0375], [82050, .0475], [186450, .0599]])],
  SC: ["South Carolina", s(8350, 0, [[0, 0], [3640, .03], [18230, .06]]), s(16700, 0, [[0, 0], [3640, .03], [18230, .06]])],
  SD: ["South Dakota"],
  TN: ["Tennessee"],
  TX: ["Texas"],
  UT: ["Utah", s(0, 0, [[0, .045]]), s(0, 0, [[0, .045]])],
  VT: ["Vermont", s(7650, 5300, [[0, .0335], [49400, .066], [119700, .076], [249700, .0875]]), s(15300, 10600, [[0, .0335], [82500, .066], [199450, .076], [304000, .0875]])],
  VA: ["Virginia", s(8750, 930, [[0, .02], [3000, .03], [5000, .05], [17000, .0575]]), s(17500, 1860, [[0, .02], [3000, .03], [5000, .05], [17000, .0575]])],
  WA: ["Washington"],
  WV: ["West Virginia", s(0, 2000, [[0, .0222], [10000, .0296], [25000, .0333], [40000, .0444], [60000, .0482]]), s(0, 4000, [[0, .0222], [10000, .0296], [25000, .0333], [40000, .0444], [60000, .0482]])],
  WI: ["Wisconsin", s(13960, 700, [[0, .035], [15110, .044], [51950, .053], [332720, .0765]]), s(25840, 1400, [[0, .035], [20150, .044], [69260, .053], [443630, .0765]])],
  WY: ["Wyoming"],
};
export const NO_TAX = Object.keys(STATES).filter((c) => !STATES[c][1]);

// Income that a state taxes although it is pre-tax or tax-free federally: Pennsylvania taxes 401(k) deferrals (PA DOR Personal Income Tax Guide,
// "Gross Compensation"); California and New Jersey tax employer HSA money.
export const STATE_ADDBACK = { PA: ["k401"], CA: ["hsa"], NJ: ["hsa"] };

/** State income tax on `income` (federal-style AGI: wages minus pre-tax deductions). Uses the state's own joint table. */
export function stateTax(code, income, status = "single") {
  const row = STATES[code];
  if (!row || !row[1]) return 0;
  const t = status === "joint" ? row[2] : row[1], extra = row[3] || {};
  const ti = Math.max(0, income - t.std - t.ex);
  let tax = bracketTax(ti, t.br);
  if (extra.recapture) tax = nyRecapture(tax, ti, income, t.br, extra.recapture[status === "joint" ? "joint" : "single"]);
  if (extra.surtax) tax += Math.max(0, ti - extra.surtax[0]) * extra.surtax[1];
  return Math.max(0, tax - credit(code, t, income, status));
}

// California cuts each exemption credit by $6 per $2,500 (or part) of AGI over $252,203 (single) / $504,411 (joint): FTB 2025 Form 540 booklet,
// AGI Limitation Worksheet (the 2026 thresholds publish in late December, so these are the 2025 ones). Joint filers have two credits.
function credit(code, t, agi, status) {
  if (!t.credit) return 0;
  if (code !== "CA") return t.credit;
  const over = Math.max(0, agi - (status === "joint" ? 504411 : 252203));
  return Math.max(0, t.credit - 6 * Math.ceil(over / 2500) * (status === "joint" ? 2 : 1));
}

/** New York tax benefit recapture (Tax Law 601(d-1)): above the AGI trigger for the bracket reached, a flat rate phases in over $50,000 of AGI. */
function nyRecapture(sched, ti, agi, br, triggers) {
  let k = 0;
  for (let i = 0; i < br.length; i++) if (ti >= br[i][0]) k = i;
  if (!(k in triggers)) return sched;
  const base = k > 0 && (k - 1) in triggers ? br[k - 1][1] * br[k][0] - bracketTax(br[k][0], br) : 0;
  const phase = Math.min(1, Math.max(0, (agi - triggers[k]) / 50000));
  return sched + base + (ti * br[k][1] - sched - base) * phase;
}

// Employee-paid state payroll programs on wages earned in the state (2026). [rate, wage cap or null, label]
// Not modeled: MA, CO, CT, OR, MN, DE and ME paid-leave premiums, HI temporary disability, NY disability (DBL), NJ worker unemployment and workforce fund (0.425% of the first $44,800), PA employee unemployment tax, and employer-only programs.
export const PAYROLL = {
  CA: [[.013, null, "CA SDI"]],
  NJ: [[.0019 + .0023, 171100, "NJ TDI and FLI"]],
  NY: [[.00432, 411.91 / .00432, "NY Paid Family Leave"]],
  WA: [[.0058, null, "WA Cares"], [.0113 * .7143, 184500, "WA Paid Family and Medical Leave (employee share)"]],
  RI: [[.011, 100000, "RI TDI"]],
};
/** Employee payroll-program tax in the work state. `wages` includes 401(k) deferrals and excludes section 125 premiums. */
export function payrollTax(code, wages, index = 1) {
  return (PAYROLL[code] || []).reduce((sum, [rate, cap]) => sum + Math.min(Math.max(0, wages), cap ? cap * index : Infinity) * rate, 0);
}

export const SOURCES = [
  ["IRS, 2026 federal brackets and standard deductions (Rev. Proc. 2025-32)", "https://www.irs.gov/newsroom/irs-releases-tax-inflation-adjustments-for-tax-year-2026-including-amendments-from-the-one-big-beautiful-bill"],
  ["IRS, 2026 401(k) limit of $24,500", "https://www.irs.gov/newsroom/401k-limit-increases-to-24500-for-2026-ira-limit-increases-to-7500"],
  ["IRS, 2026 HSA limits (Rev. Proc. 2025-19)", "https://www.irs.gov/irb/2025-21_IRB"],
  ["SSA, 2026 Social Security wage base of $184,500 (Federal Register notice)", "https://www.govinfo.gov/content/pkg/FR-2025-11-03/pdf/2025-19763.pdf"],
  ["IRS, Medicare tax rates and the 0.9% additional tax (Topic 560)", "https://www.irs.gov/taxtopics/tc560"],
  ["California FTB, Tax News October 2026: 2026 indexing (standard deduction, exemption credit, rate schedules)", "https://www.ftb.ca.gov/about-ftb/newsroom/tax-news/2026/10.html"],
  ["California FTB, 2025 Form 540 booklet: AGI limitation worksheet for the exemption credit", "https://www.ftb.ca.gov/forms/2025/2025-540-booklet.pdf"],
  ["California EDD, SDI rate of 1.3% with no wage limit", "https://edd.ca.gov/en/payroll_taxes/rates_and_withholding"],
  ["Massachusetts DOR, 2026 4% surtax threshold of $1,107,750", "https://www.mass.gov/info-details/massachusetts-tax-rates"],
  ["New York DFS, 2026 Paid Family Leave rate 0.432%, cap $411.91", "https://www.dfs.ny.gov/apps-and-licensing/health-insurers/pfl-rate-decision-2026-page"],
  ["New Jersey DOL, 2026 TDI and FLI rates and $171,100 wage base", "https://myleavebenefits.nj.gov/worker/tdi/"],
  ["Washington ESD, 2026 Paid Family and Medical Leave premium 1.13% (the 71.43% employee share is approximate: from search summaries of the ESD notice); WA Cares 0.58%", "https://esd.wa.gov/about-us/news-release/2025/paid-family-medical-leave-premium-rate-increases-113-2026"],
  ["Rhode Island DLT, 2026 TDI rate of 1.1% on the first $100,000", "https://dlt.ri.gov/press-releases/2026-tax-rates-unemployment-insurance-and-temporary-disability-insurance"],
  ["New York State IT-201 instructions, tax computation for New York AGI over $107,650 (benefit recapture)", "https://www.tax.ny.gov/forms/current-forms/it/it201i.htm"],
  ["Pennsylvania DOR, Personal Income Tax Guide: gross compensation", "https://www.pa.gov/agencies/revenue/resources/tax-guides/personal-income-tax-guide"],
  ["Tax Foundation, 2026 state individual income tax rates and brackets", "https://taxfoundation.org/data/all/state/state-income-tax-rates-2026/"],
  ["Carta Data Minute, seed to Series A and B graduation rates", "https://carta.com/data/linkedin-seed-to-series-b-only-15-to-35-percent/"],
  ["Carta Data Minute, Series A to Series B graduation by cohort", "https://carta.com/data/linkedin-series-a-to-series-b-harder-now/"],
];
