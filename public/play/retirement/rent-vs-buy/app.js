// Rent or buy, where you live: the planner page. The math is in ../rvb-math.js (mirrors printer/rent_vs_buy.py).
import { series, firstMonth, fromToday, history, priceToRent, odds, MAX_YEARS, STEADY } from "../rvb-math.js";
import { monthIndex } from "../lab-math.js";
import { lineChart } from "../linechart.js";
import { Scatter } from "../scatter.js";

// Where the renter's savings go: [investment in rvb-math, label, line class]. One chart line each. T-bills and Treasuries are
// histories from Treasury yields (Federal Reserve H.15); "steady" is the visitor's own assumption, not history.
const INVEST = {
  cash: ["T-bills", "T-bills", "s1"],
  bonds: ["10-year Treasuries", "Treasuries", "s2"],
  steady: [STEADY, "Steady", "s3"],
};
const investLabel = (k) => (k === "steady" ? `a steady ${pct(state.real, 1)} a year after inflation` : INVEST[k][1]);
const STORE = "evolvetech.rentbuy.v1";
const $ = (id) => document.getElementById(id);
const money = (n) => (n < 0 ? "−$" : "$") + Math.round(Math.abs(n)).toLocaleString("en-US");
const short = (n) => {
  const a = Math.abs(n), s = a >= 1e6 ? (a / 1e6).toFixed(a >= 1e7 ? 0 : 1) + "M" : a >= 1e3 ? Math.round(a / 1e3) + "K" : Math.round(a);
  return (n < 0 ? "−$" : "$") + s;
};
const pct = (x, d = 0) => (x * 100).toFixed(d) + "%";
const ratio = (x) => x.toFixed(1) + "×";

// [input id, state key, label, min, max, step, input -> state, state -> input, readout]
const pctIn = (v) => v / 100, pctOut = (x) => +(x * 100).toFixed(2);
const RANGES = {
  "main-ranges": [
    ["years", "years", "Years you'd stay", 1, 30, 1, Number, (x) => x, (x) => `${x} year${x > 1 ? "s" : ""}`],
    ["down", "down", "Down payment", 0, 100, 1, pctIn, pctOut, (x) => `${pct(x)} (${money(state.price * x)})`],
    ["rate", "rate", "Mortgage rate", 2, 12, 0.05, pctIn, pctOut, (x) => pct(x, 2)],
  ],
  "more-ranges": [
    ["closing", "closing", "Closing costs to buy", 0, 6, 0.25, pctIn, pctOut, (x) => `${pct(x, 2)} of the price`],
    ["selling", "selling", "Costs to sell", 0, 10, 0.5, pctIn, pctOut, (x) => `${pct(x, 1)} of the value`],
    ["tax", "tax", "Property tax", 0, 4, 0.01, pctIn, pctOut, (x) => `${pct(x, 2)} a year`],
    ["insurance", "insurance", "Home insurance", 0, 3, 0.05, pctIn, pctOut, (x) => `${pct(x, 2)} of value a year`],
    ["upkeep", "upkeep", "Upkeep and repairs", 0, 4, 0.1, pctIn, pctOut, (x) => `${pct(x, 1)} of value a year`],
    ["hoa", "hoa", "HOA dues", 0, 2000, 10, Number, (x) => x, (x) => (x ? `${money(x)} a month` : "none")],
    ["pmi", "pmi", "Mortgage insurance (PMI)", 0, 2, 0.05, pctIn, pctOut, (x) => `${pct(x, 2)} of the loan a year under 20% down`],
    ["drag", "drag", "Tax cost on investments", 0, 2, 0.1, pctIn, pctOut, (x) => (x ? `${pct(x, 1)} a year` : "none")],
    ["inflation", "inflation", "Inflation ahead", 0, 6, 0.05, pctIn, pctOut, (x) => `${pct(x, 2)} a year`],
    ["real", "real", "Steady return (your assumption)", 0, 8, 0.25, pctIn, pctOut, (x) => `${pct(x, 2)} a year after inflation`],
  ],
};

let H, F, PLACES, BY_ID, scatter, mapToken = 0;
const state = {
  place: "US", price: 0, rent: 0, tax: 0.01, cap: false, years: 10, down: 0.2, rate: 0.07, term: 30, closing: 0.03,
  selling: 0.06, insurance: 0.005, upkeep: 0.01, hoa: 0, pmi: 0.005, refi: true, drag: 0.005, inflation: 0.02, real: 0.04,
  invest: "bonds", year: 1990, mapX: "pr",
};
const cache = new Map();
const seriesFor = (place, invest) => {
  const key = place.id + "|" + invest + (invest === "steady" ? "|" + state.real : "");
  if (!cache.has(key)) cache.set(key, series(H, F, place, INVEST[invest][0], state.real));
  return cache.get(key);
};
const opts = (invest = state.invest) => ({
  down: state.down, closing: state.closing, selling: state.selling, insurance: state.insurance, upkeep: state.upkeep,
  hoa: state.hoa, pmi: state.pmi, term: state.term, drag: state.drag, inflation: state.inflation, refi: state.refi,
  portfolio: INVEST[invest][0], real: state.real, tax: state.tax, cap: state.cap ? 0.02 : null, rate: state.rate,
});

// ---------------------------------------------------------------- inputs
function buildRanges() {
  for (const [box, rows] of Object.entries(RANGES)) {
    for (const [id, key, label, min, max, step, toState] of rows) {
      const row = document.createElement("div"); row.className = "option-row range-row";
      const l = document.createElement("label"); l.htmlFor = id; l.textContent = label;
      const input = Object.assign(document.createElement("input"), { id, type: "range", min, max, step });
      const out = Object.assign(document.createElement("output"), { id: id + "-out" }); out.htmlFor = id;
      input.addEventListener("input", () => { state[key] = toState(Number(input.value)); schedule(); });
      row.append(l, input, out); $(box).append(row);
    }
  }
}

function syncInputs() {
  for (const rows of Object.values(RANGES)) {
    for (const [id, key, , , , , , toInput, fmt] of rows) { $(id).value = toInput(state[key]); $(id + "-out").value = fmt(state[key]); }
  }
  $("price").value = Math.round(state.price); $("price-range").value = Math.round(state.price);
  $("rent").value = Math.round(state.rent); $("rent-range").value = Math.round(state.rent);
  $("cap").checked = state.cap; $("refi").checked = state.refi;
  for (const [id, key] of [["invest", "invest"], ["term", "term"], ["map-x", "mapX"]]) {
    $(id).querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.value === String(state[key]))));
  }
}

function segmented(id, options, key, cast = String) {
  for (const [value, label] of options) {
    const b = document.createElement("button"); b.type = "button"; b.className = "chip"; b.textContent = label; b.dataset.value = value;
    b.addEventListener("click", () => { state[key] = cast(value); syncInputs(); schedule(); });
    $(id).append(b);
  }
}

function setPlace(id) {
  const place = BY_ID.get(id);
  if (!place) return;
  Object.assign(state, { place: id, price: place.price, rent: place.rent, tax: place.tax, cap: Boolean(place.cap) });
  $("place").value = place.name;
  syncInputs(); schedule();
}

// ---------------------------------------------------------------- results
let pending = 0;
function schedule() { cancelAnimationFrame(pending); pending = requestAnimationFrame(update); }

function update() {
  const place = BY_ID.get(state.place);
  for (const rows of Object.values(RANGES)) for (const [id, key, , , , , , , fmt] of rows) $(id + "-out").value = fmt(state[key]);
  const s = seriesFor(place, state.invest), o = opts();
  const curves = Object.fromEntries(Object.keys(INVEST).map((k) =>
    [k, fromToday(opts(k), state.price, state.rent, k === state.invest ? s : seriesFor(place, k))]));
  const rows = curves[state.invest], at = rows[Math.min(state.years, MAX_YEARS) - 1];
  const fm = firstMonth(o, state.price, state.rent, state.rate);
  const own = fm.mortgage + fm.pmi + fm.tax + fm.insurance_upkeep + fm.hoa;
  const startYear = Number(s.first.slice(0, 4)), endYear = Number(s.last.slice(0, 4));

  $("place-note").textContent = `Typical 3-bedroom home in ${place.name}: ${money(place.price)}, rent ${money(place.rent)} a month, ` +
    `property tax ${pct(place.tax, 2)} a year. Prices since ${place.first.slice(0, 4)}; rents follow ` +
    (place.rent_from === "metro" ? "this metro's own BLS index." : place.rent_from === "region" ? "its Census region's BLS index." : "the US index.");
  $("result-sub").textContent = `Buying today at ${pct(state.rate, 2)} against renting and investing in ${investLabel(state.invest)}, ` +
    `run through ${place.name}'s history from ${startYear} to ${endYear}. Amounts are in ${endYear} dollars.`;
  $("t-own").textContent = money(own);
  $("t-own-note").textContent = `mortgage ${money(fm.mortgage)}${fm.pmi ? ` + PMI ${money(fm.pmi)}` : ""}, tax ${money(fm.tax)}, ` +
    `insurance and upkeep ${money(fm.insurance_upkeep)}${fm.hoa ? `, HOA ${money(fm.hoa)}` : ""}`;
  $("t-rent").textContent = money(state.rent);
  $("t-rent-note").textContent = own > state.rent ? `the renter invests the ${money(own - state.rent)} difference`
    : `the buyer invests the ${money(state.rent - own)} difference`;
  $("t-odds").textContent = at.windows ? pct(at.ahead) : "–";
  $("t-odds-note").textContent = at.windows ? `of ${at.windows} histories, staying ${state.years} year${state.years > 1 ? "s" : ""}`
    : `no history long enough for a ${state.years}-year stay here`;
  const [prNow, prHist] = priceToRent(state.price, state.rent, s);
  const sorted = [...prHist].sort((a, b) => a - b);
  $("t-pr").textContent = ratio(prNow);
  $("t-pr-note").textContent = `typical here since ${startYear}: ${ratio(sorted[Math.floor(sorted.length / 2)])}`;

  const even = rows.findIndex((r) => r.windows && r.ahead >= 0.5);
  const lead = at.windows ? `After ${state.years} years the typical history left the ${at.median >= 0 ? "buyer" : "renter"} ahead by ${money(Math.abs(at.median))}; ` +
    `the worst tenth ${at.p10 >= 0 ? "still left the buyer ahead by " + money(at.p10) : "left the renter ahead by " + money(-at.p10)}, ` +
    `the best tenth ${at.p90 >= 0 ? "left the buyer ahead by " + money(at.p90) : "still left the renter ahead by " + money(-at.p90)}. ` : "";
  $("odds-line").textContent = lead + (even >= 0 ? `Buying came out ahead in most histories from year ${even + 1}.`
    : "Buying did not come out ahead in most histories within 30 years with these choices.");
  drawOdds(curves);
  drawPast(place, s, o);
  if ($("remember").checked) save();
  const token = ++mapToken;
  setTimeout(() => { if (token === mapToken) drawMap(o); }, 60);     // the map is the slow part: let sliders settle first
}

function drawOdds(curves) {
  const legend = $("odds-legend"); legend.replaceChildren();
  for (const [k, [, label, cls]] of Object.entries(INVEST)) {
    const span = document.createElement("span"); const key = document.createElement("i"); key.className = `key line ${cls}`;
    span.append(key, `Renter in ${k === "steady" ? investLabel(k) : label}` + (k === state.invest ? " (your choice)" : "")); legend.append(span);
  }
  const even = document.createElement("span"), dash = document.createElement("i");
  dash.className = "key dash"; even.append(dash, "Even odds"); legend.append(even);
  const order = Object.keys(INVEST).filter((k) => k !== state.invest).concat(state.invest);   // your choice on top
  const lineSeries = order.map((k) => ({
    label: INVEST[k][1], cls: `series ${INVEST[k][2]}${k === state.invest ? " chosen" : ""}`,
    values: curves[k].map((r) => (r.windows ? r.ahead : null)),
  }));
  lineChart($("odds-chart"), lineSeries, {
    ariaLabel: `Chance buying comes out ahead by years stayed, for a renter who invests in T-bills, 10-year Treasuries or ${investLabel("steady")}`,
    lo: 0, hi: 1, yTicks: [0, 0.25, 0.5, 0.75, 1], yFormat: (v) => pct(v), height: 230, right: 64,
    xTicks: [0, 4, 9, 14, 19, 24, 29].map((i) => [i, i === 0 ? "1 yr" : String(i + 1)]),
    ref: { y: 0.5, label: "even" }, marker: state.years - 1, endLabel: (s) => s.label,
    tipTitle: (i) => `Stay ${i + 1} year${i ? "s" : ""}`,
    tipRows: (i) => Object.entries(INVEST).map(([k, [, label]]) => {
      const r = curves[k][i];
      const who = k === "steady" ? investLabel(k) : label;
      return [r.windows ? pct(r.ahead) : "–", r.windows ? `renter in ${who}; typical lead ${r.median >= 0 ? "buyer" : "renter"} ${short(Math.abs(r.median))}` : `renter in ${who}: no window`];
    }),
  });
}

function drawPast(place, s, o) {
  const first = Number(s.first.slice(0, 4)) + 1, last = Number(s.last.slice(0, 4)) - 1;
  $("year").min = first; $("year").max = last;
  state.year = Math.max(first, Math.min(last, state.year));
  $("year").value = state.year; $("year-out").value = state.year;
  const h = history(o, state.price, state.rent, s, monthIndex(s.first, `${state.year}-01`));
  const buyer0 = h.price * (1 - o.selling) - h.price * (1 - o.down), renter0 = h.price * (o.down + o.closing);
  const buyer = [buyer0, ...h.years.map((r) => r.buyer)], renter = [renter0, ...h.years.map((r) => r.renter)];
  const lo = Math.min(0, ...buyer, ...renter), hi = Math.max(...buyer, ...renter);
  const step = [5e3, 1e4, 2.5e4, 5e4, 1e5, 2.5e5, 5e5, 1e6, 2.5e6, 5e6].find((v) => (hi - lo) / v <= 5) || 1e7;
  const yTicks = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1; v += step) yTicks.push(v);
  const every = buyer.length > 20 ? 5 : buyer.length > 8 ? 2 : 1;
  lineChart($("past-chart"), [{ label: "Renter", values: renter, cls: "dashed" }, { label: "Buyer", values: buyer, cls: "solid" }], {
    ariaLabel: `Buyer and renter wealth after buying in ${state.year}`, lo, hi, yTicks, yFormat: short, height: 220, left: 56,
    xTicks: buyer.map((_, i) => i).filter((i) => i % every === 0).map((i) => [i, String(state.year + i)]),
    marker: Math.min(state.years, buyer.length - 1), endLabel: (s, v) => `${s.label} ${short(v)}`,
    tipTitle: (i) => `${state.year + i} (${i} year${i === 1 ? "" : "s"} in)`,
    tipRows: (i) => [[money(buyer[i]), "buyer"], [money(renter[i]), "renter"]],
  });
  const y = Math.min(state.years, h.years.length), row = h.years[y - 1];
  $("past-line").textContent = `Bought in ${state.year} for ${money(h.price)} (in ${s.last.slice(0, 4)} dollars) at ${pct(h.rate, 2)}, against rent of ` +
    `${money(h.rent)}: after ${y} year${y > 1 ? "s" : ""} the buyer had ${money(row.buyer)} and the renter ${money(row.renter)}` +
    (y < state.years ? ` (history ends ${s.last.slice(0, 4)}).` : ".");
}

function drawMap(o) {
  const metros = PLACES.filter((p) => p.kind === "metro");
  const points = [];
  for (const p of metros) {
    const [ahead, windows] = odds(p, seriesFor(p, state.invest), o, state.years);
    if (!windows) continue;
    const pr = p.price / (12 * p.rent);
    points.push({ id: p.id, name: p.name, slot: 1, x: state.mapX === "pr" ? pr : p.price, y: ahead, p, pr, windows,
      detail: [["typical home", money(p.price)], ["rent", money(p.rent) + " a month"], [state.mapX === "pr" ? "price" : "price-to-rent", state.mapX === "pr" ? short(p.price) : ratio(pr)]] });
  }
  const isPr = state.mapX === "pr";
  Object.assign(scatter.opts, isPr
    ? { xLabel: "Price-to-rent", xFormat: ratio, xTicksFormat: (v) => v.toFixed(0) + "×" }
    : { xLabel: "Typical home price", xFormat: short, xTicksFormat: short });
  scatter.update(points, { selected: BY_ID.get(state.place)?.kind === "metro" ? state.place : null });
  const skipped = metros.length - points.length;
  $("map-note").textContent = `${points.length} metro areas with at least ${state.years} years of history` +
    (skipped ? ` (${skipped} have less)` : "") + `. On the frontier: ${[...scatter.frontier].map((id) => BY_ID.get(id).name.split(",")[0]).join("; ")}.`;
  const body = $("map-rows"); body.replaceChildren();
  for (const pt of [...points].sort((a, b) => b.y - a.y || a.name.localeCompare(b.name))) {
    const tr = document.createElement("tr");
    for (const [text, num] of [[pt.name], [money(pt.p.price), 1], [money(pt.p.rent), 1], [ratio(pt.pr), 1], [pct(pt.y), 1]]) {
      const td = document.createElement(num ? "td" : "th"); if (num) td.className = "num"; else td.scope = "row";
      td.textContent = text; tr.append(td);
    }
    body.append(tr);
  }
}

// ---------------------------------------------------------------- saving on this device only
const KEPT = ["place", "price", "rent", "tax", "cap", "years", "down", "rate", "term", "closing", "selling", "insurance", "upkeep",
  "hoa", "pmi", "refi", "drag", "inflation", "real", "invest", "year", "mapX"];
function save() { try { localStorage.setItem(STORE, JSON.stringify(Object.fromEntries(KEPT.map((k) => [k, state[k]])))); } catch { /* blocked */ } }
function restore(saved) {
  for (const k of KEPT) {
    const v = saved[k], d = state[k];
    if (typeof v === typeof d && (typeof v !== "number" || Number.isFinite(v))) state[k] = v;
  }
  if (!BY_ID.has(state.place)) state.place = "US";
  if (!INVEST[state.invest]) state.invest = "bonds";      // "mix" and "stocks", saved before December 2026, no longer exist
  $("place").value = BY_ID.get(state.place).name;
}

async function main() {
  [H, F] = await Promise.all([fetch("data.json").then((r) => r.json()), fetch("../frontier/data.json").then((r) => r.json())]);
  PLACES = [...H.places].sort((a, b) => (a.kind === "us" ? -1 : b.kind === "us" ? 1 : b.pop - a.pop));
  BY_ID = new Map(PLACES.map((p) => [p.id, p]));
  const list = $("places");
  for (const p of PLACES) list.append(Object.assign(document.createElement("option"), { value: p.name }));
  Object.assign(state, { rate: H.today.mortgage_rate / 100, inflation: H.today.inflation / 100 });
  const rateMonth = new Date(H.today.mortgage_date + "-15T12:00:00").toLocaleDateString("en-US", { month: "long", year: "numeric" });
  buildRanges();
  const note = (id, text) => $(id).closest(".range-row").after(Object.assign(document.createElement("p"), { className: "small", textContent: text }));
  note("rate", `Starting value: the 10-year Treasury yield for ${rateMonth} (${pct(H.today.treasury10 / 100, 2)}) plus ` +
    `${H.today.mortgage_spread.toFixed(1)} points, an estimate rather than a quoted rate. Enter the rate you are offered.`);
  note("inflation", `Default: the bond market's 10-year expectation for ${rateMonth}, ${pct(H.today.inflation / 100, 2)} (10-year Treasury yield less the inflation-indexed yield).`);
  note("real", "Used only when the renter invests in a steady return: the same real return every month, with no ups and downs. It stands in for investments with no open history here, such as stocks.");
  segmented("invest", Object.entries(INVEST).map(([k, [, label]]) => [k, label]), "invest");
  segmented("term", [["30", "30 years"], ["15", "15 years"]], "term", Number);
  segmented("map-x", [["pr", "Lower price-to-rent"], ["price", "Lower price"]], "mapX");
  scatter = new Scatter($("map"), {
    label: "Metro areas by how cheap homes are and how often buying came out ahead", xLabel: "Price-to-rent", yLabel: "Buying came out ahead",
    xHint: "pricier", yHint: "buying wins more often", xFormat: ratio, yFormat: (v) => pct(v), yTicksFormat: (v) => pct(v),
    onSelect: (id) => setPlace(id), height: 440,
  });
  const pick = () => {
    const name = $("place").value.trim().toLowerCase();
    const p = PLACES.find((x) => x.name.toLowerCase() === name);
    if (p) setPlace(p.id); else if (name) $("place-note").textContent = "Pick a place from the list (metro areas and states).";
  };
  $("place").addEventListener("change", pick);
  $("place").addEventListener("keydown", (e) => { if (e.key === "Enter") pick(); });
  const money2 = (id, key) => {
    for (const el of [$(id), $(id + "-range")]) {
      el.addEventListener("input", () => {
        const v = Number(el.value);
        if (!(v > 0)) return;
        state[key] = v; (el.id === id ? $(id + "-range") : $(id)).value = v; schedule();
      });
    }
  };
  money2("price", "price"); money2("rent", "rent");
  $("cap").addEventListener("change", (e) => { state.cap = e.target.checked; schedule(); });
  $("refi").addEventListener("change", (e) => { state.refi = e.target.checked; schedule(); });
  $("year").addEventListener("input", (e) => { state.year = Number(e.target.value); schedule(); });
  $("reset").addEventListener("click", () => setPlace(state.place));
  $("remember").addEventListener("change", (e) => { if (e.target.checked) save(); else try { localStorage.removeItem(STORE); } catch { /* blocked */ } });
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(STORE) || "null"); } catch { saved = null; }
  if (saved && typeof saved === "object") { $("remember").checked = true; restore(saved); syncInputs(); schedule(); } else setPlace("US");
  addEventListener("resize", () => { clearTimeout(main.t); main.t = setTimeout(schedule, 120); });
  document.addEventListener("themechange", schedule);
}

main().catch((error) => { $("result-sub").textContent = "Could not load the housing data: " + error; });
