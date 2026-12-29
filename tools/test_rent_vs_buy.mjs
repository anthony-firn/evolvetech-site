// The rent-or-buy planner's browser math must agree with the research code that produced its data.
// Fixture: printer/rent_vs_buy.py fixture (retirement research). Run: node tools/test_rent_vs_buy.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { series, options, firstMonth, fromToday, history, priceToRent, odds, STEADY } from "../demos/retirement/rvb-math.js";
import { monthIndex } from "../demos/retirement/lab-math.js";

const root = new URL("../", import.meta.url);
const read = (path) => JSON.parse(readFileSync(new URL(path, root)));
const housing = read("demos/retirement/rent-vs-buy/data.json");
const frontier = read("demos/retirement/frontier/data.json");
const expected = read("tools/fixtures/rent-vs-buy-expected.json");
const close = (a, b, tol, what) => {
  if (a === null || b === null) return assert.equal(a, b, what);
  assert.ok(Math.abs(a - b) <= tol * Math.max(1, Math.abs(b)), `${what}: ${a} vs ${b}`);
};
const rows = (got, want, what) => {
  assert.equal(got.length, want.length, `${what} length`);
  want.forEach((w, i) => {
    assert.equal(got[i].windows, w.windows, `${what} year ${w.years} windows`);
    for (const k of ["ahead", "median", "p10", "p90"]) close(got[i][k], w[k], 1e-7, `${what} year ${w.years} ${k}`);
  });
};

for (const [id, want] of Object.entries(expected.places)) {
  const place = housing.places.find((p) => p.id === id);
  const o = options(housing, place, { down: 0.1, hoa: 150 });
  for (const [k, v] of Object.entries(want.options)) assert.deepEqual(o[k], v, `${id} option ${k}`);
  const s = series(housing, frontier, place, o.portfolio, o.real);
  assert.equal(s.first, want.first); assert.equal(s.last, want.last);
  close(s.cpi.at(-1), want.cpi_end, 1e-9, `${id} cpi`); close(s.home.at(-1), want.home_end, 1e-9, `${id} home`);
  close(s.rent.at(-1), want.rent_end, 1e-9, `${id} rent`);
  const fm = firstMonth(o, place.price, place.rent, o.rate);
  for (const [k, v] of Object.entries(want.first_month)) close(fm[k], v, 1e-9, `${id} first month ${k}`);
  const [now, hist] = priceToRent(place.price, place.rent, s);
  close(now, want.price_to_rent[0], 1e-9, `${id} p/r`); close(hist[0], want.price_to_rent[1], 1e-9, `${id} p/r first`);
  close(hist[Math.floor(hist.length / 2)], want.price_to_rent[2], 1e-9, `${id} p/r middle`);
  rows(fromToday(o, place.price, place.rent, s), want.from_today, `${id} from today`);
  const h = history(o, place.price, place.rent, s, monthIndex(s.first, "1990-01"));
  close(h.price, want.history.price, 1e-9, `${id} history price`); close(h.rate, want.history.rate, 1e-12, `${id} history rate`);
  want.history.years.forEach((w, i) => {
    close(h.years[i].buyer, w.buyer, 1e-8, `${id} history buyer ${w.years}`);
    close(h.years[i].renter, w.renter, 1e-8, `${id} history renter ${w.years}`);
  });
  const [ahead, windows] = odds(place, s, { ...o, down: 0.2 }, 10);
  close(ahead, want.odds[0], 1e-12, `${id} odds`); assert.equal(windows, want.odds[1]);
  if (want.from_today_cash) {
    const oc = { ...o, portfolio: "T-bills" };
    rows(fromToday(oc, place.price, place.rent, series(housing, frontier, place, oc.portfolio)), want.from_today_cash, `${id} cash`);
  }
  if (want.from_today_steady) {
    const os = { ...o, portfolio: STEADY, real: 0.03 };
    rows(fromToday(os, place.price, place.rent, series(housing, frontier, place, STEADY, 0.03)), want.from_today_steady, `${id} steady`);
  }
}
console.log(`Rent-or-buy math matches the research code (${Object.keys(expected.places).length} places).`);
