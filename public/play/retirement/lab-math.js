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

/** Indices of points that no other point beats on both lower risk (x) and higher return (y); ties are all kept. */
export function pareto(points) {
  return points.flatMap(([x, y], i) =>
    points.some(([x2, y2], j) => j !== i && x2 <= x && y2 >= y && (x2 < x || y2 > y)) ? [] : [i]);
}
