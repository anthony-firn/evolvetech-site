// Pure math for the inflation and frontier pages. Mirrors printer/personal_inflation.py and printer/deflator_study.py
// in the research repository; tools/test_retirement_lab.mjs checks the two agree.

export const monthIndex = (first, month) =>
  (Number(month.slice(0, 4)) - Number(first.slice(0, 4))) * 12 + Number(month.slice(5, 7)) - Number(first.slice(5, 7));

export const addMonths = (month, n) => {
  const t = Number(month.slice(0, 4)) * 12 + Number(month.slice(5, 7)) - 1 + n;
  return `${Math.floor(t / 12)}-${String((t % 12) + 1).padStart(2, "0")}`;
};

/**
 * Chained personal price index with the budget's quantities held fixed.
 * lines: [{key, monthly, fixed?, yearsLeft?, cap?, rate?}]; a line's category is its key unless `category` is given.
 * changes: {category: [monthly change]} where changes[c][i] is the change into month addMonths(changeFirst, i).
 * Returns n + 1 levels: the base month (1.0) and each of the n months after it.
 */
export function personalIndex(lines, changes, changeFirst, base, n) {
  const at = monthIndex(changeFirst, base) + 1;           // change into the month after the base
  const live = lines.filter((l) => l.monthly > 0);
  if (!live.length) return Array.from({ length: n + 1 }, (_, k) => cpiLevel(changes, at, k));
  const rel = live.map(() => 1);
  const out = [1];
  let all = 1;                                            // all-items CPI relative to the base, for capped lines
  const allHistory = [1];
  for (let k = 1; k <= n; k++) {
    const i = at + k - 1;
    all *= 1 + changes.everything[i];
    allHistory.push(all);
    let before = 0, after = 0;
    live.forEach((l, j) => {
      if (l.yearsLeft != null && k >= Math.round(l.yearsLeft * 12)) return;   // ended (a paid-off mortgage): leaves the shares
      const old = l.monthly * rel[j];
      if (l.fixed) { /* fixed in dollars */ }
      else if (l.rate != null) rel[j] *= (1 + l.rate) ** (1 / 12);
      else if (l.cap != null) { if (k % 12 === 0) rel[j] *= Math.min(1 + l.cap, allHistory[k] / allHistory[k - 12]); }
      else rel[j] *= 1 + changes[l.category || l.key][i];
      before += old; after += l.monthly * rel[j];
    });
    out.push(before > 0 ? out[k - 1] * (after / before) : out[k - 1]);
  }
  return out;
}

function cpiLevel(changes, at, k) {
  let v = 1;
  for (let i = 0; i < k; i++) v *= 1 + changes.everything[at + i];
  return v;
}

export const cpiIndex = (changes, changeFirst, base, n) =>
  personalIndex([{ key: "everything", monthly: 1 }], changes, changeFirst, base, n);

export const annualRate = (index) => (index.length > 1 ? index[index.length - 1] ** (12 / (index.length - 1)) - 1 : 0);

/** Each line's own yearly price change over the window (for the "what moves your rate" list). */
export function lineRates(lines, changes, changeFirst, base, n) {
  return lines.map((l) => ({ key: l.key, rate: annualRate(personalIndex([{ ...l, monthly: 1, yearsLeft: null }], changes, changeFirst, base, n)) }));
}

/** Real drawdown episodes [depth, months], same rule as deflator_study.drawdowns. */
export function drawdowns(real) {
  let peak = real[0], start = 0, depth = 0;
  const eps = [];
  real.forEach((v, i) => {
    if (v >= peak) {
      if (i - start > 1 || depth < 0) eps.push([depth, i - start]);
      peak = v; start = i; depth = 0;
    } else depth = Math.min(depth, v / peak - 1);
  });
  if (depth < 0) eps.push([depth, real.length - 1 - start]);
  return eps;
}

/** r: n monthly nominal returns; deflator: n + 1 levels from the month before the first return. */
export function metrics(r, deflator, drag = 0) {
  const real = [1 / deflator[0]];
  let nominal = 1;
  r.forEach((x, i) => { nominal *= 1 + x - drag / 12; real.push(nominal / deflator[i + 1]); });
  const eps = drawdowns(real);
  const longest = eps.reduce((m, [, len]) => Math.max(m, len), 0);
  const logs = real.slice(1).map((v, i) => Math.log(v / real[i]));
  const mean = logs.reduce((a, b) => a + b, 0) / logs.length;
  const sd = Math.sqrt(logs.reduce((a, b) => a + (b - mean) ** 2, 0) / logs.length);
  return {
    realCagr: (real[real.length - 1] / real[0]) ** (12 / r.length) - 1,
    worstDrop: eps.reduce((m, [d]) => Math.min(m, d), 0),
    longestYears: longest / 12,
    volatility: sd * Math.sqrt(12),
  };
}

/** Rebalancing choices: [months between rebalances on the calendar (0 = never), label]. */
export const REBALANCE = [[1, "Monthly"], [3, "Quarterly"], [6, "Twice a year"], [12, "Yearly"], [24, "Every 2 years"], [0, "Never"]];

/**
 * A portfolio's fund returns for the n months starting at `first`, or null when a fund starts later or ends sooner.
 * funds: {ticker: {first, r}}; alloc: {ticker: weight}.
 */
export function portfolioHistory(funds, alloc, first, n) {
  const tickers = Object.keys(alloc), total = tickers.reduce((a, t) => a + alloc[t], 0), cols = [];
  for (const t of tickers) {
    const f = funds[t], o = monthIndex(f.first, first);
    if (o < 0 || o + n > f.r.length) return null;
    cols.push(Float64Array.from(f.r.slice(o, o + n)));
  }
  const a0 = Number(first.slice(0, 4)) * 12 + Number(first.slice(5, 7)) - 1;
  return { cols, w: Float64Array.from(tickers.map((t) => alloc[t] / total)), a0, n };
}

/**
 * h monthly returns starting at row s (mirrors deflator_study.window_returns). Weights reset at the start, at months whose
 * absolute number (year * 12 + month - 1) is a multiple of `every` (0 = never), and where the window wraps to row 0.
 */
export function windowReturns(hist, s, h, every, out = new Float64Array(h)) {
  const { cols, w, a0, n } = hist, k = cols.length, hold = Float64Array.from(w);
  for (let t = 0; t < h; t++) {
    const i = (s + t) % n;
    if (t && (i === 0 || (every && (a0 + i) % every === 0))) {
      let sum = 0;
      for (let j = 0; j < k; j++) sum += hold[j];
      for (let j = 0; j < k; j++) hold[j] = w[j] * sum;
    }
    let before = 0, after = 0;
    for (let j = 0; j < k; j++) { before += hold[j]; hold[j] *= 1 + cols[j][i]; after += hold[j]; }
    out[t] = after / before - 1;
  }
  return out;
}

/**
 * A plan of h months started in every month of the history (wrapping to its start), mirrors deflator_study.spending_windows.
 * G[s]: real growth of $1 kept; A[s]: real value at the end of $1 spent at the start of every month. deflator: n + 1 levels.
 */
export function spendingWindows(hist, deflator, h, every, drag = 0) {
  const n = hist.n, G = new Float64Array(n), A = new Float64Array(n), fee = drag / 12;
  const real = (r, i) => ((1 + r - fee) * deflator[i]) / deflator[i + 1];
  // From a window's first reset on (a calendar rebalance, or the wrap to row 0) it follows the path that starts at row 0,
  // so only the months before that reset are simulated per window.
  const path = windowReturns(hist, 0, n, every), shared = new Float64Array(n), fresh = new Float64Array(n);
  for (let i = 0; i < n; i++) shared[i] = real(path[i], i);
  for (let s = 0; s < n; s++) {
    let q = s + 1;
    while (q < n && !(every && (hist.a0 + q) % every === 0)) q++;
    const len = Math.min(q - s, h);
    windowReturns(hist, s, len, every, fresh);
    let g = 1, a = 0;
    for (let t = 0; t < h; t++) {
      const i = (s + t) % n, x = t < len ? real(fresh[t], i) : shared[i];
      g *= x; a = (a + 1) * x;
    }
    G[s] = g; A[s] = a;
  }
  return { G, A };
}

/** Monthly spending per $1 saved that leaves `keep` per $1 at the end: B G - S A = keep B. A plan that ends >= 0 never ran dry. */
export const spendingRate = (G, A, keep) => Math.max(0, (G - keep) / A);

/** Indices of points that no other point beats on both lower risk (x) and higher return (y); ties are all kept. */
export function pareto(points) {
  return points.flatMap(([x, y], i) =>
    points.some(([x2, y2], j) => j !== i && x2 <= x && y2 >= y && (x2 < x || y2 > y)) ? [] : [i]);
}
