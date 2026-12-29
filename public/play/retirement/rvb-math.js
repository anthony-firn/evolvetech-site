// Pure math for the rent-or-buy planner. Mirrors printer/rent_vs_buy.py in the research repository line for line;
// tools/test_retirement_lab.mjs checks the two agree. Money is in today's dollars.
import { monthIndex, addMonths } from "./lab-math.js";

export const DEFAULTS = {
  down: 0.2, closing: 0.03, selling: 0.06, insurance: 0.005, upkeep: 0.01, hoa: 0, pmi: 0.005, term: 30,
  drag: 0.005, inflation: null, portfolio: "10-year Treasuries", real: 0.04, refi: true,
};
// Where the renter's savings go: the H.15-based histories in the housing data, or STEADY (o.real a year after CPI-U).
export const INVEST = { "T-bills": "bills", "10-year Treasuries": "bonds" };
export const STEADY = "Steady return";
export const REFI_GAP = 0.01, REFI_COST = 0.01, MAX_YEARS = 30;

const later = (a, b) => (a > b ? a : b);
const earlier = (a, b) => (a < b ? a : b);

export function levels(bp) {
  const out = [1];
  for (const c of bp) out.push(out[out.length - 1] * (1 + c / 1e4));
  return out;
}

/** Quarter-to-quarter changes -> monthly levels, each quarter's change spread evenly over its three months. */
export function quarterlyLevels(bp) {
  const out = [1];
  for (const c of bp) {
    const q = 1 + c / 1e4, base = out[out.length - 1];
    out.push(base * q ** (1 / 3), base * q ** (2 / 3), base * q);
  }
  return out;
}

/** Monthly arrays on the months shared by the place, CPI-U, the investment and the mortgage-rate history.
 * portfolio is a key of INVEST, or STEADY: then the return is `real` a year above CPI-U. */
export function series(housing, frontier, place, portfolio, real = DEFAULTS.real) {
  const inv = housing.invest, steady = portfolio === STEADY;
  const port = { first: inv.first, r: steady ? inv.bills : inv[INVEST[portfolio]] };
  const cpiFirst = frontier.categories_first_change, cpiChange = frontier.categories.everything.change;
  const portLast = addMonths(port.first, port.r.length - 1);
  const rateLast = addMonths(housing.mortgage.first, housing.mortgage.rate.length - 1);
  const first = [place.first, addMonths(port.first, -1), housing.mortgage.first, addMonths(cpiFirst, -1)].reduce(later);
  const last = [housing.last, portLast, rateLast, addMonths(cpiFirst, cpiChange.length - 1)].reduce(earlier);
  const n = monthIndex(first, last), off = monthIndex(place.first, first);
  const home = quarterlyLevels(place.home).slice(off, off + n + 1);
  const roff = monthIndex(housing.rents.first, first);
  const rent = levels(housing.rents.change[place.rent_key]).slice(roff, roff + n + 1);
  const cpi = [1], ret = [], rate = [];
  for (let k = 0; k < n; k++) {
    const m = addMonths(first, k + 1);
    const step = 1 + cpiChange[monthIndex(cpiFirst, m)];
    cpi.push(cpi[k] * step);
    ret.push(steady ? (1 + real) ** (1 / 12) * step - 1 : port.r[monthIndex(port.first, m)]);
  }
  for (let k = 0; k <= n; k++) rate.push(housing.mortgage.rate[monthIndex(housing.mortgage.first, addMonths(first, k))]);
  return { first, last, home, rent, cpi, ret, rate };
}

export function payment(loan, annualRate, months) {
  const r = annualRate / 12;
  if (loan <= 0) return 0;
  return r === 0 ? loan / months : (loan * r) / (1 - (1 + r) ** -months);
}

/** The first month's costs: mortgage, PMI, tax, insurance and upkeep, HOA, and the rent. */
export function firstMonth(o, price, rent, rate) {
  const loan = price * (1 - o.down);
  return {
    mortgage: payment(loan, rate, o.term * 12), pmi: loan > 0.8 * price + 1e-9 ? (o.pmi * loan) / 12 : 0,
    tax: (o.tax * price) / 12, insurance_upkeep: ((o.insurance + o.upkeep) * price) / 12, hoa: o.hoa, rent,
  };
}

/** Buyer and renter wealth at the end of each year in purchase-month dollars: [[buyer, renter], ...]. */
export function simulate(o, price, rent, rate, home, rentp, cpi, ret, years, going = null) {
  const loan = price * (1 - o.down), n = o.term * 12, pmiOn = loan > 0.8 * price + 1e-9, cap = o.cap;
  let pay = payment(loan, rate, n), bal = loan, wb = 0, wr = price * (o.down + o.closing), base = price;
  const out = [];
  for (let k = 0; k < years * 12; k++) {
    if (o.refi && going && k > 0 && k < n && bal > 0 && going[k] <= rate - REFI_GAP) {
      bal *= 1 + REFI_COST;
      rate = going[k];
      pay = payment(bal, rate, n - k);
    }
    const value = price * home[k];
    if (cap && k && k % 12 === 0) base *= Math.min(1 + cap, cpi[k] / cpi[k - 12]);
    const assessed = cap ? Math.min(base, value) : value;
    const own = (k < n ? pay : 0) + (o.tax * assessed) / 12 + ((o.insurance + o.upkeep) * value) / 12
      + o.hoa * cpi[k] + (pmiOn && bal > 0.78 * price ? (o.pmi * loan) / 12 : 0);
    const rentK = rent * rentp[k];
    if (own > rentK) wr += own - rentK; else wb += rentK - own;
    const grow = 1 + ret[k] - o.drag / 12;
    wb *= grow; wr *= grow;
    if (k < n) bal = Math.max(0, bal * (1 + rate / 12) - pay);
    if ((k + 1) % 12 === 0) out.push([(price * home[k + 1] * (1 - o.selling) - bal + wb) / cpi[k + 1], wr / cpi[k + 1]]);
  }
  return out;
}

export function quantile(sorted, q) {
  if (!sorted.length) return null;
  const x = q * (sorted.length - 1), lo = Math.floor(x), hi = Math.min(lo + 1, sorted.length - 1);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (x - lo);
}

/** Today's price, rent and o.rate through every historical window of real changes plus o.inflation, per year stayed. */
export function fromToday(o, price, rent, s, step = 1, maxYears = MAX_YEARS) {
  const g = (1 + o.inflation) ** (1 / 12), n = s.home.length - 1;
  const leads = Array.from({ length: maxYears }, () => []);
  for (let start = 0; start < n - 11; start += step) {
    const years = Math.min(maxYears, Math.floor((n - start) / 12));
    const h0 = s.home[start], r0 = s.rent[start], c0 = s.cpi[start];
    const home = [], rentp = [], cpi = [], ret = [], going = [];
    for (let k = 0; k <= years * 12; k++) {
      going.push((o.rate * s.rate[start + k]) / s.rate[start]);
      const c = s.cpi[start + k] / c0, infl = g ** k;
      home.push((s.home[start + k] / h0 / c) * infl);
      rentp.push((s.rent[start + k] / r0 / c) * infl);
      cpi.push(infl);
      if (k < years * 12) ret.push(((1 + s.ret[start + k]) / (s.cpi[start + k + 1] / s.cpi[start + k])) * g - 1);
    }
    simulate(o, price, rent, o.rate, home, rentp, cpi, ret, years, going).forEach(([b, w], y) => leads[y].push(b - w));
  }
  return leads.map((xs, i) => {
    xs.sort((a, b) => a - b);
    return {
      years: i + 1, windows: xs.length, ahead: xs.length ? xs.filter((x) => x > 0).length / xs.length : null,
      median: quantile(xs, 0.5), p10: quantile(xs, 0.1), p90: quantile(xs, 0.9),
    };
  });
}

/** Buying in month `start` (index into the series) at that month's price, rent and mortgage rate; today's dollars. */
export function history(o, price, rent, s, start) {
  const n = s.home.length - 1, years = Math.min(MAX_YEARS, Math.floor((n - start) / 12));
  const h0 = s.home[start], r0 = s.rent[start], c0 = s.cpi[start];
  const p0 = (price * h0) / s.home[n], rent0 = (rent * r0) / s.rent[n];
  const oo = { ...o, hoa: (o.hoa * c0) / s.cpi[n] };
  const home = [], rentp = [], cpi = [], going = [];
  for (let k = 0; k <= years * 12; k++) {
    home.push(s.home[start + k] / h0); rentp.push(s.rent[start + k] / r0); cpi.push(s.cpi[start + k] / c0);
    going.push(s.rate[start + k] / 100);
  }
  const ret = s.ret.slice(start, start + years * 12), scale = s.cpi[n] / c0;
  const rows = simulate(oo, p0, rent0, s.rate[start] / 100, home, rentp, cpi, ret, years, going);
  return {
    price: p0 * scale, rent: rent0 * scale, rate: s.rate[start] / 100,
    years: rows.map(([b, w], i) => ({ years: i + 1, buyer: b * scale, renter: w * scale })),
  };
}

/** Price-to-rent ratio now, and in every month of the place's history. */
export function priceToRent(price, rent, s) {
  const n = s.home.length - 1, now = price / (12 * rent);
  return [now, s.home.map((h, k) => (now * (h / s.home[n])) / (s.rent[k] / s.rent[n]))];
}

export function options(housing, place, overrides = {}) {
  return {
    ...DEFAULTS, tax: place.tax, cap: place.cap, rate: housing.today.mortgage_rate / 100,
    inflation: housing.today.inflation / 100, ...overrides,
  };
}

/** Share of yearly-start windows in which buying today at the place's own price and rent is ahead after `years`. */
export function odds(place, s, o, years, step = 12) {
  const row = fromToday({ ...o, tax: place.tax, cap: place.cap }, place.price, place.rent, s, step, years)[years - 1];
  return [row.ahead, row.windows];
}
