// The retirement lab's browser math must agree with the research code that produced its data.
// Fixture: printer/deflator_study.py export-site --fixture (retirement research). Run: node tools/test_retirement_lab.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { personalIndex, cpiIndex, annualRate, metrics, pareto, monthIndex, addMonths } from "../demos/retirement/lab-math.js";

const root = new URL("../", import.meta.url);
const data = JSON.parse(readFileSync(new URL("demos/retirement/frontier/data.json", root)));
const expected = JSON.parse(readFileSync(new URL("tools/fixtures/retirement-lab-expected.json", root)));
const changes = Object.fromEntries(Object.entries(data.categories).map(([k, v]) => [k, v.change]));
const first = data.categories_first_change;
const close = (a, b, tol, what) => assert.ok(Math.abs(a - b) <= tol * Math.max(1, Math.abs(b)), `${what}: ${a} vs ${b}`);
const lines = expected.budget.lines.map((l) => ({ ...l, yearsLeft: l.years_left }));

const idx = personalIndex(lines, changes, first, expected.base, expected.n);
for (const [k, v] of Object.entries(expected.index)) close(idx[Number(k)], v, 2e-5, `index[${k}]`);
close(annualRate(idx), expected.rate, 2e-6, "annual rate");

for (const [key, want] of Object.entries(expected.metrics)) {
  const [name, label] = key.split("|");
  const p = data.portfolios.find((x) => x.name === name);
  const s = monthIndex(p.first, want.start), e = monthIndex(p.first, want.end);
  const r = p.r.slice(s, e + 1);
  const base = addMonths(want.start, -1);
  const d = label === "cpi" ? cpiIndex(changes, first, base, r.length) : personalIndex(lines, changes, first, base, r.length);
  const got = metrics(r, d);
  close(got.realCagr, want.real_cagr, 2e-5, `${key} real CAGR`);
  close(got.worstDrop, want.worst_real_drop, 2e-4, `${key} worst drop`);
  close(got.longestYears, want.longest_real_drawdown_years, 1e-9, `${key} longest drawdown`);
  close(got.volatility, want.real_volatility, 2e-4, `${key} volatility`);
}

assert.deepEqual(pareto([[1, 1], [2, 3], [3, 2], [0.5, 0.5], [2, 3]]), [0, 1, 3, 4]);
const stamp = cpiIndex(changes, first, "2000-01", 12);
assert.equal(stamp.length, 13);
console.log("Retirement lab math matches the research code.");
