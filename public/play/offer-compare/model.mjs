// Offer math: pay, equity and benefits for the first four years, after tax, in today's dollars. No DOM.
import { LIMITS, federalTax, ficaTax, stateTax, payrollTax, STATE_ADDBACK } from "./tax.mjs";

export const YEARS = 4;
export const CPI_MIN = -5, CPI_MAX = 20;

// Chance a private company's equity pays out anything. Judgment, anchored on Carta's graduation data (see the page):
// about 15-35% of seed companies reach Series B, and about 41% of the 2020 Series A cohort raised a Series B within two years against about 15% of the 2022 cohort.
export const STAGES = {
  seed: ["Seed or pre-seed", 0.2],
  a: ["Series A", 0.3],
  b: ["Series B", 0.45],
  c: ["Series C or D", 0.6],
  late: ["Late stage, pre-IPO", 0.8],
};

export const EQUITY_KINDS = { none: "No equity", rsu: "Public company RSUs", prsu: "Private company RSUs", options: "Private company options" };

export const defaultOffer = (name = "Offer") => ({
  name, base: 150000, raise: 3, bonusPct: 10, sure: 80, signon: 0, clawback: 12,
  kind: "none", stage: "b", chance: 45, shares: 0, price: 10, strike: 0, growth: 0, vestYears: 4, cliff: 12,
  contribPct: 6, matchRate: 50, matchCap: 6, premium: 200, hsa: 0, stipend: 0, commute: 0,
  live: "TX", work: "TX",
});
export const defaultGlobals = () => ({ status: "single", other: 0, stay: 48, cpi: 2.5 });

const num = (x) => (Number.isFinite(+x) ? +x : 0);

/** Fraction of an equity grant vested after `months`, with a cliff and monthly vesting after it. */
export function vestedFraction(months, vestYears, cliff) {
  const total = Math.max(1, num(vestYears) * 12);
  if (months < num(cliff)) return 0;
  return Math.min(months, total) / total;
}

const payChance = (o) => (o.kind === "none" ? 0 : o.kind === "rsu" ? 1 : Math.min(1, Math.max(0, num(o.chance) / 100)));

/** Value of the equity that vests in year y (1-based), as expected paper income, before tax. */
export function equityIncome(o, y, stayMonths) {
  if (o.kind === "none") return 0;
  const m = (k) => vestedFraction(Math.min(stayMonths, 12 * k), o.vestYears, o.cliff);
  const vestNow = (m(y) - m(y - 1)) * num(o.shares);
  const price = num(o.price) * (1 + num(o.growth) / 100) ** (y - 0.5);
  const strike = o.kind === "options" ? num(o.strike) : 0;
  return vestNow * Math.max(0, price - strike) * payChance(o);
}

/** One offer, year by year. Values are nominal and real (today's dollars) in `real`. */
export function evaluate(o, g, { noEquity = false } = {}) {
  const status = g.status, infl = Math.min(CPI_MAX, Math.max(CPI_MIN, num(g.cpi))) / 100, stay = Math.min(YEARS * 12, Math.max(0, num(g.stay)));
  const rows = [];
  for (let y = 1; y <= YEARS; y++) {
    const f = Math.min(12, Math.max(0, stay - 12 * (y - 1))) / 12;
    const salary = num(o.base) * (1 + num(o.raise) / 100) ** (y - 1) * f;
    const bonus = salary * num(o.bonusPct) / 100 * num(o.sure) / 100;
    const signon = y === 1 && stay >= num(o.clawback) ? num(o.signon) : 0;
    const stipend = num(o.stipend) * f;
    const equity = noEquity ? 0 : equityIncome(o, y, stay);
    const cash = salary + bonus + signon + stipend;
    const wages = cash + equity;
    const grow = (1 + infl) ** (y - 0.5);
    const premium = num(o.premium) * 12 * f * grow, commute = num(o.commute) * f * grow;
    const other = num(g.other);
    // Federal brackets, the standard deduction, the Social Security wage base and the 401(k) limit rise with the inflation input; state tables are held at 2026.
    const index = (1 + infl) ** (y - 1);
    const k401 = Math.min(LIMITS.k401 * index, num(o.contribPct) / 100 * salary);
    const match = Math.min(k401, num(o.matchCap) / 100 * salary) * num(o.matchRate) / 100;
    const hsa = num(o.hsa) * f;
    const incomeBase = Math.max(0, wages - k401 - premium) + other;
    const fed = federalTax(incomeBase, status, index) - federalTax(other, status, index);
    const addback = (c) => (STATE_ADDBACK[c] || []).reduce((n, k) => n + (k === "k401" ? k401 : hsa), 0);
    const st = (c) => stateTax(c, incomeBase + addback(c), status) - stateTax(c, other, status);
    const state = Math.max(st(o.live), st(o.work));
    const fica = ficaTax(wages - premium, status, other, index).total;
    const payroll = payrollTax(o.work, wages - premium, index);
    const tax = fed + state + fica + payroll;
    // 401(k) money is counted at face value as savings, so it is not subtracted; match and HSA money are added.
    const value = wages - tax - premium - commute + match + hsa;
    rows.push({ y, f, salary, bonus, signon, stipend, equity, cash, wages, premium, commute, k401, match, hsa, fed, state, fica, payroll, tax, value, real: value / grow });
  }
  const sum = (k) => rows.reduce((s, r) => s + r[k], 0);
  return { rows, year1: rows[0].value, total: sum("value"), real: sum("real"), tax: sum("tax"), equity: sum("equity"), headline: headline(o) };
}

/** What the offer letter leads with: base salary plus the target bonus. */
export const headline = (o) => num(o.base) * (1 + num(o.bonusPct) / 100);

/** Real four-year value split into pieces for the "what decides this" line. */
export function parts(o, g) {
  const full = evaluate(o, g), bare = evaluate(o, g, { noEquity: true });
  return { all: full.real, equity: full.real - bare.real, rest: bare.real };
}

/** Share price at which `b` ties `a` on real four-year value; null status if equity cannot decide it. */
export function breakEven(a, b, g) {
  const target = evaluate(a, g).real;
  const at = (p) => evaluate({ ...b, price: p }, g).real;
  if (b.kind === "none" || !(num(b.shares) > 0) || !(payChance(b) > 0)) return { status: "noequity" };
  if (at(0) >= target) return { status: "ahead" };
  let hi = Math.max(1, num(b.price), num(b.strike)) * 2;
  for (let i = 0; i < 60 && at(hi) < target; i++) hi *= 2;
  if (at(hi) < target) return { status: "never" };
  let lo = 0;
  for (let i = 0; i < 80; i++) { const mid = (lo + hi) / 2; if (at(mid) < target) lo = mid; else hi = mid; }
  const price = (lo + hi) / 2;
  return { status: "ok", price, times: num(b.price) > 0 ? price / num(b.price) : null };
}
