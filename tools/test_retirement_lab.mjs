// The retirement lab's browser math must agree with the research code that produced its data.
// Fixture: printer/deflator_study.py export-site --fixture (retirement research). Run: node tools/test_retirement_lab.mjs
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { personalIndex, cpiIndex, annualRate, pareto } from "../demos/retirement/lab-math.js";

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

assert.deepEqual(pareto([[1, 1], [2, 3], [3, 2], [0.5, 0.5], [2, 3]]), [0, 1, 3, 4]);
const stamp = cpiIndex(changes, first, "2000-01", 12);
assert.equal(stamp.length, 13);
console.log("Retirement lab math matches the research code.");

// Data whose terms do not allow republishing must not come back (removed December 2026): testfol.io fund histories and
// testfol.io backtest results, and Freddie Mac's PMMS mortgage rates. The fixture holds truncated hashes of 12-value windows of
// those series, not the series; any data file on the site, or any retirement page file, whose numbers contain one fails.
const FP = JSON.parse(readFileSync(new URL("tools/fixtures/removed-data-fingerprints.json", root)));
const SETS = FP.sets.map((set) => ({ name: set.name, hashes: new Set(set.hashes) }));
const NUM = /-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?/g;
const fingerprint = (xs) => createHash("sha256").update(xs.join(",")).digest("hex").slice(0, FP.hex);
function* walk(dir) {
  for (const entry of readdirSync(new URL(dir, root), { withFileTypes: true })) {
    const path = `${dir}${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") yield* walk(path + "/"); } else yield path;
  }
}
const RETIREMENT = ["public/play/retirement/", "demos/retirement/", "public/projects/retirement/"];
let scanned = 0;
for (const top of ["public/", "demos/", "bunny-only/"]) {
  for (const path of walk(top)) {
    const page = RETIREMENT.some((d) => path.startsWith(d));
    if (!page && !/\.(json|csv)$/.test(path)) continue;
    if (page && !/\.(json|csv|js|mjs|html|txt)$/.test(path)) continue;
    const text = readFileSync(new URL(path, root), "utf8");
    const xs = (text.match(NUM) || []).map((x) => Number(x).toFixed(FP.digits));
    for (let i = 0; i + FP.window <= xs.length; i++) {
      const w = xs.slice(i, i + FP.window);
      if (new Set(w).size < FP.min_distinct) continue;
      const h = fingerprint(w), hit = SETS.find((set) => set.hashes.has(h));
      assert.ok(!hit, `${path} contains part of a removed data set: ${hit?.name}`);
    }
    if (page) {
      assert.doesNotMatch(text, /testfol|freddie\s*mac|\bPMMS\b|MORTGAGE30US/i, `${path} names a removed data source`);
    }
    scanned++;
  }
}
assert.equal(data.funds, undefined, "frontier data must not carry fund returns");
assert.ok(!(data.portfolios || []).some((p) => Array.isArray(p.r)), "frontier data must not carry portfolio returns");
// The income explorer's strategy results were withdrawn in December 2026; /play/retirement/ shows a notice instead.
for (const path of ["public/play/retirement/data.json", "public/play/retirement/explorer.js", "demos/retirement/extract.py"]) {
  assert.ok(!existsSync(new URL(path, root)), `${path} is part of the withdrawn income explorer`);
}
console.log(`No removed third-party data in ${scanned} site files.`);
