// Offer comparator page. Math is in model.mjs and tax.mjs; inflation comes from the retirement research data on this site.
import { evaluate, parts, breakEven, defaultOffer, defaultGlobals, STAGES, EQUITY_KINDS, YEARS, CPI_MIN, CPI_MAX } from "./model.mjs";
import { STATES, SOURCES, LIMITS } from "./tax.mjs";
import { cpiIndex, annualRate, addMonths } from "../retirement/lab-math.js";

const STORE = "evolvetech.offercompare.v1";
const $ = (id) => document.getElementById(id);
const money = (n) => (n < 0 ? "-$" : "$") + Math.round(Math.abs(n)).toLocaleString("en-US");
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const LETTERS = "ABCD";

// [key, label, kind, min, max, step, unit/help, shown only for equity kinds]
const GROUPS = [
  ["Pay", [
    ["base", "Base salary", "num", 0, 5e6, 1000, "$ a year"],
    ["raise", "Yearly raise", "num", 0, 20, 0.5, "% a year"],
    ["bonusPct", "Target bonus", "num", 0, 200, 1, "% of base"],
    ["sure", "How sure is the bonus", "range", 0, 100, 5, "% of target you expect to receive"],
    ["signon", "Sign-on bonus", "num", 0, 2e6, 1000, "$ paid in year 1"],
    ["clawback", "Sign-on clawback", "num", 0, 48, 1, "months you must stay or pay it back"],
    ["stipend", "Remote or other taxable stipend", "num", 0, 1e5, 100, "$ a year"],
  ]],
  ["Equity", [
    ["kind", "Type", "kind"],
    ["stage", "Company stage", "stage", null, null, null, null, "private"],
    ["chance", "Chance it pays out", "range", 0, 100, 5, "% (starts from the stage; change it if you know more)", "private"],
    ["shares", "Shares or units", "num", 0, 1e8, 100, "total granted", "any"],
    ["price", "Price per share today", "num", 0, 1e5, 0.01, "$ per share. Use the common stock (409A) price if you can get it; a recruiter often quotes the higher preferred price from the last round, and the chance above does not correct for that", "any"],
    ["strike", "Strike price", "num", 0, 1e5, 0.01, "$ per share", "options"],
    ["growth", "Share price change", "num", -50, 100, 1, "% a year (0 is cautious)", "any"],
    ["vestYears", "Vests over", "num", 1, 8, 1, "years, monthly after the cliff", "any"],
    ["cliff", "Cliff", "num", 0, 24, 1, "months before anything vests", "any"],
  ]],
  ["Benefits and costs", [
    ["contribPct", "Your 401(k) contribution", "num", 0, 100, 1, "% of base (limit " + money(LIMITS.k401) + ")"],
    ["matchRate", "Employer match", "num", 0, 200, 5, "% of what you put in"],
    ["matchCap", "Match stops at", "num", 0, 100, 1, "% of base"],
    ["premium", "Health premium you pay", "num", 0, 5000, 10, "$ a month"],
    ["hsa", "Employer HSA money", "num", 0, 8750, 50, "$ a year (limit " + money(LIMITS.hsaFamily) + ")"],
    ["commute", "Commute or office cost", "num", 0, 5e4, 100, "$ a year, at today's prices"],
  ]],
  ["Where you live and work", [["live", "State you live in", "state", null, null, null, "Where you are a resident on December 31."], ["work", "State you work in", "state", null, null, null, "Where you physically do the work. For a remote job that is usually your home state, not the employer's. The page assumes you live and work in these states, and taxes you at the higher of the two states' income tax (an approximation of the credit for tax paid to another state, ignoring reciprocity agreements). A few states, such as New York, tax remote work for an in-state employer."]]],
];
const KINDS_PRIVATE = new Set(["prsu", "options"]);

const PRESETS = {
  three: ["Three fictional offers: big company, startup, steady employer", [
    { name: "Example Corp (public RSUs)", base: 165000, bonusPct: 15, sure: 90, signon: 25000, clawback: 12, kind: "rsu", shares: 1000, price: 120, vestYears: 4, cliff: 12, matchRate: 50, matchCap: 6, premium: 150, commute: 3000, live: "WA", work: "WA" },
    { name: "Example Labs (Series B options)", base: 135000, bonusPct: 0, kind: "options", stage: "b", chance: 45, shares: 60000, price: 4, strike: 1.25, growth: 0, matchRate: 0, premium: 100, live: "WA", work: "WA" },
    { name: "Example Health System", base: 150000, bonusPct: 8, sure: 70, kind: "none", contribPct: 8, matchRate: 100, matchCap: 5, premium: 250, hsa: 1000, live: "WA", work: "WA" },
  ]],
  states: ["Same job, two states: remote in Texas, office in California", [
    { name: "Example Remote (Texas)", base: 150000, bonusPct: 10, sure: 80, stipend: 1200, live: "TX", work: "TX" },
    { name: "Example Office (California)", base: 170000, bonusPct: 10, sure: 80, commute: 4800, live: "CA", work: "CA" },
  ]],
};

const state = { g: defaultGlobals(), offers: [] };
let cpiRates = null;

function offerFrom(p, i) { const o = { ...defaultOffer(`Offer ${LETTERS[i]}`), ...p }; if (p.kind && !p.chance) o.chance = Math.round((STAGES[o.stage]?.[1] ?? 0.45) * 100); return o; }

// ---------------------------------------------------------------- inputs
function field(o, i, [key, label, type, min, max, step, help, show]) {
  const id = `o${i}-${key}`;
  const wrap = el("div", { className: "of" });
  if (show) wrap.dataset.show = show;
  const lab = el("label", { htmlFor: id }, label);
  let input;
  if (type === "kind") {
    input = el("select", { id }, ...Object.entries(EQUITY_KINDS).map(([v, t]) => el("option", { value: v, textContent: t })));
  } else if (type === "stage") {
    input = el("select", { id }, ...Object.entries(STAGES).map(([v, [t]]) => el("option", { value: v, textContent: t })));
  } else if (type === "state") {
    input = el("select", { id }, ...Object.entries(STATES).sort((a, b) => a[1][0].localeCompare(b[1][0])).map(([c, s]) => el("option", { value: c, textContent: s[0] })));
  } else {
    input = el("input", { id, type: type === "range" ? "range" : "number", min, max, step, inputMode: "decimal" });
  }
  input.value = o[key];
  const out = el("output", { htmlFor: id });
  const sync = () => { out.textContent = type === "range" ? input.value + "%" : ""; };
  input.addEventListener("input", () => {
    if (type === "num" || type === "range") { const v = Number(input.value); if (input.value === "" || !Number.isFinite(v)) return; o[key] = v; } else o[key] = input.value;
    if (key === "stage") { o.chance = Math.round(STAGES[o.stage][1] * 100); $(`o${i}-chance`).value = o.chance; $(`o${i}-chance`).dispatchEvent(new Event("sync")); }
    if (key === "kind") visibility(i);
    sync(); update();
  });
  input.addEventListener("sync", sync); sync();
  wrap.append(lab, input, out);
  if (help) wrap.append(el("small", {}, help));
  return wrap;
}
function visibility(i) {
  const o = state.offers[i], root = $(`offer-${i}`);
  for (const w of root.querySelectorAll("[data-show]")) {
    const s = w.dataset.show;
    w.hidden = o.kind === "none" || (s === "private" && !KINDS_PRIVATE.has(o.kind)) || (s === "options" && o.kind !== "options");
  }
}
function buildOffers() {
  const box = $("offers"); box.replaceChildren();
  state.offers.forEach((o, i) => {
    const card = el("section", { className: "offer", id: `offer-${i}` });
    const name = el("input", { type: "text", className: "name", value: o.name, maxLength: 40 });
    name.setAttribute("aria-label", `Name of offer ${LETTERS[i]}`);
    name.addEventListener("input", () => { o.name = name.value; update(); });
    const head = el("div", { className: "offer-head" }, el("span", { className: "badge", textContent: LETTERS[i] }), name);
    if (state.offers.length > 2) { const rm = el("button", { type: "button", className: "chip", textContent: "Remove" }); rm.addEventListener("click", () => { state.offers.splice(i, 1); buildOffers(); update(); }); head.append(rm); }
    card.append(head);
    GROUPS.forEach(([title, fields]) => {
      const d = el("details", { className: "group", open: true }, el("summary", {}, title));
      for (const f of fields) d.append(field(o, i, f));
      card.append(d);
    });
    box.append(card); visibility(i);
  });
  $("add").hidden = state.offers.length >= 4;
}

// ---------------------------------------------------------------- results
const row = (label, cells, cls = "") => el("tr", { className: cls }, el("th", { scope: "row", textContent: label }), ...cells.map((c) => el("td", { className: "num", textContent: c })));
function render() {
  const g = state.g, offers = state.offers;
  const ev = offers.map((o) => evaluate(o, g)), pt = offers.map((o) => parts(o, g));
  const head = $("res-head"); head.replaceChildren(el("th", { scope: "col", textContent: "" }), ...offers.map((o, i) => el("th", { scope: "col", textContent: `${LETTERS[i]}: ${o.name || "Offer"}` })));
  const body = $("res-body"); body.replaceChildren();
  const best = ev.reduce((b, e, i) => (e.real > ev[b].real ? i : b), 0);
  body.append(
    row("Headline: base plus target bonus", ev.map((e) => money(e.headline))),
    row("Year 1, after tax (nominal)", ev.map((e) => money(e.year1))),
    row(`${YEARS}-year total, after tax`, ev.map((e) => money(e.total))),
    row(`${YEARS}-year total, at today's prices`, ev.map((e, i) => money(e.real) + (i === best && offers.length > 1 ? "  ▲" : "")), "key"),
    row("  of which equity, after tax", pt.map((p) => money(p.equity))),
    row("  of which everything else", pt.map((p) => money(p.rest))),
    row(`Tax paid over ${YEARS} years (income, FICA, state payroll programs)`, ev.map((e) => money(e.tax))),
  );
  const be = $("res-be"); be.replaceChildren();
  if (offers.length > 1) {
    for (let i = 1; i < offers.length; i++) {
      const r = breakEven(offers[0], offers[i], g);
      const who = `${LETTERS[i]} vs ${LETTERS[0]}`;
      const tx = r.status === "ok" ? `${who}: ${LETTERS[i]} ties ${LETTERS[0]} if its share price today is ${money2(r.price)}${r.times ? ` (${r.times.toFixed(1)}x the ${money2(offers[i].price)} you entered)` : ""}.`
        : r.status === "ahead" ? `${who}: ${LETTERS[i]} is ahead even if its equity ends up worth nothing.`
        : r.status === "never" ? `${who}: no share price makes ${LETTERS[i]} catch up.`
        : `${who}: ${LETTERS[i]} has no equity to solve for, so there is no break-even price.`;
      be.append(el("li", { textContent: tx }));
    }
  }
  $("decides").textContent = decides(offers, ev, pt, best);
  const bars = $("bars"); bars.replaceChildren();
  const top = Math.max(...ev.map((e) => e.real), 1);
  ev.forEach((e, i) => bars.append(el("div", { className: "bar" }, el("span", { textContent: `${LETTERS[i]}: ${offers[i].name || "Offer"}` }), el("meter", { min: 0, max: top, value: Math.max(0, e.real), title: money(e.real) }), el("b", { textContent: money(e.real) }))));
  const det = $("detail"); det.replaceChildren();
  ev.forEach((e, i) => {
    const t = el("table", { className: "grid" }, el("caption", { textContent: `${LETTERS[i]}: ${offers[i].name || "Offer"}, year by year (nominal dollars)` }));
    t.append(el("thead", {}, el("tr", {}, el("th", { scope: "col", textContent: "" }), ...e.rows.map((r) => el("th", { scope: "col", textContent: `Year ${r.y}` })))));
    const tb = el("tbody");
    for (const [lab, k, neg] of [["Salary", "salary"], ["Bonus (expected)", "bonus"], ["Sign-on", "signon"], ["Stipend", "stipend"], ["Equity (expected, vested)", "equity"], ["Federal income tax", "fed", 1], ["State income tax", "state", 1], ["Social Security and Medicare", "fica", 1], ["State payroll programs (CA SDI, NJ, NY, WA, RI)", "payroll", 1], ["Health premium", "premium", 1], ["Commute or office", "commute", 1], ["401(k) match", "match"], ["Employer HSA", "hsa"], ["Value", "value"], ["Value at today's prices", "real"]])
      tb.append(row(lab, e.rows.map((r) => money(neg ? -r[k] : r[k])), k === "real" || k === "value" ? "key" : ""));
    t.append(tb); det.append(el("details", {}, el("summary", { textContent: `${LETTERS[i]}: ${offers[i].name || "Offer"}` }), el("div", { className: "table-wrap" }, t)));
  });
}
const money2 = (n) => "$" + (n >= 100 ? Math.round(n).toLocaleString("en-US") : n.toFixed(2));

function decides(offers, ev, pt, best) {
  if (offers.length < 2) return "";
  const order = ev.map((_, i) => i).sort((a, b) => ev[b].real - ev[a].real);
  const [w, r] = order, gap = ev[w].real - ev[r].real;
  const name = (i) => `${LETTERS[i]}, "${offers[i].name || "offer"}"`;
  if (gap < 0.02 * Math.max(ev[w].real, 1)) return `${name(w)} and ${name(r)} are within 2% of each other over ${YEARS} years at today's prices, so decide on things this page cannot price.`;
  const eqGap = pt[w].equity - pt[r].equity, restGap = pt[w].rest - pt[r].rest;
  const f = (n) => money(Math.abs(n));
  let why;
  if (Math.abs(eqGap) > Math.abs(restGap) && eqGap > 0) why = `Equity decides it: ${name(w)} is ${f(eqGap)} ahead on equity after tax and ${restGap >= 0 ? f(restGap) + " ahead" : f(restGap) + " behind"} on everything else.`;
  else if (eqGap < 0 && restGap > 0) why = `${name(w)} wins on cash and benefits (${f(restGap)} ahead) even though ${name(r)} is ${f(eqGap)} ahead on equity. If ${LETTERS[r]}'s equity does well, that changes.`;
  else why = `Cash and benefits decide it: ${name(w)} is ${f(restGap)} ahead there; equity moves it by ${f(eqGap)}.`;
  return `${name(w)} comes out ${f(gap)} ahead of ${name(r)} over ${YEARS} years, after tax, at today's prices. ${why}`;
}

// ---------------------------------------------------------------- globals, inflation, saving
function setupGlobals() {
  const sel = $("status"); sel.addEventListener("change", () => { state.g.status = sel.value; update(); });
  const other = $("other"); other.addEventListener("input", () => { const v = Number(other.value); if (Number.isFinite(v) && v >= 0) { state.g.other = v; update(); } });
  const stay = $("stay"); stay.addEventListener("input", () => { const v = Number(stay.value); if (Number.isFinite(v) && v >= 0) { state.g.stay = Math.min(48, v); update(); } });
  const cpi = $("cpi"); cpi.addEventListener("input", () => { const v = Number(cpi.value); if (cpi.value !== "" && Number.isFinite(v)) { state.g.cpi = Math.min(CPI_MAX, Math.max(CPI_MIN, v)); update(); } });
  for (const b of document.querySelectorAll("[data-cpi]")) b.addEventListener("click", () => { const k = b.dataset.cpi; const v = k === "target" ? 2 : cpiRates?.[k]; if (v != null) { state.g.cpi = +(v * (k === "target" ? 1 : 100)).toFixed(2); cpi.value = state.g.cpi; update(); } });
  for (const [k, [label]] of Object.entries(PRESETS)) {
    const b = el("button", { type: "button", className: "chip", textContent: label }); b.addEventListener("click", () => load(k)); $("presets").append(b);
  }
  $("add").addEventListener("click", () => { state.offers.push(offerFrom({}, state.offers.length)); buildOffers(); update(); });
  $("remember").addEventListener("change", (e) => { if (e.target.checked) save(); else try { localStorage.removeItem(STORE); } catch { /* storage blocked */ } });
  $("forget").addEventListener("click", () => { try { localStorage.removeItem(STORE); } catch { /* blocked */ } $("remember").checked = false; $("status-line").textContent = "Saved copy removed from this device."; });
  for (const [t, p] of Object.values(STAGES)) $("stage-rows").append(el("tr", {}, el("th", { scope: "row", textContent: t }), el("td", { className: "num", textContent: Math.round(p * 100) + "%" })));
  const src = $("sources-list"); for (const [t, u] of SOURCES) src.append(el("li", {}, el("a", { href: u, rel: "noopener", textContent: t })));
}
function syncGlobals() { $("status").value = state.g.status; $("other").value = state.g.other; $("stay").value = state.g.stay; $("cpi").value = state.g.cpi; }
function load(key) { state.offers = PRESETS[key][1].map(offerFrom); state.g = defaultGlobals(); if (cpiRates) state.g.cpi = +(cpiRates.decade * 100).toFixed(2); syncGlobals(); buildOffers(); update(); }

function save() { try { localStorage.setItem(STORE, JSON.stringify({ g: state.g, offers: state.offers })); $("status-line").textContent = "Saved on this device only."; } catch { $("status-line").textContent = "This browser would not save. Everything still works."; } }
function restore(raw) {
  if (!raw || typeof raw !== "object" || !Array.isArray(raw.offers)) return false;
  const d = defaultOffer(), okNum = (v) => typeof v === "number" && Number.isFinite(v);
  const offers = raw.offers.slice(0, 4).map((p, i) => {
    const o = offerFrom({}, i);
    for (const k of Object.keys(d)) { const v = p?.[k]; if (typeof v === typeof d[k] && (typeof v !== "number" || okNum(v))) o[k] = typeof v === "string" ? v.slice(0, 40) : v; }
    if (!EQUITY_KINDS[o.kind]) o.kind = "none"; if (!STAGES[o.stage]) o.stage = "b"; if (!STATES[o.live]) o.live = "TX"; if (!STATES[o.work]) o.work = "TX";
    return o;
  });
  if (offers.length < 2) return false;
  const g = defaultGlobals(); for (const k of Object.keys(g)) { const v = raw.g?.[k]; if (typeof v === typeof g[k] && (typeof v !== "number" || okNum(v))) g[k] = v; }
  if (g.status !== "joint") g.status = "single";
  g.cpi = Math.min(CPI_MAX, Math.max(CPI_MIN, g.cpi)); g.stay = Math.min(48, Math.max(0, g.stay)); g.other = Math.max(0, g.other);
  state.offers = offers; state.g = g; return true;
}

let queued = false;
function update() { if (queued) return; queued = true; queueMicrotask(() => { queued = false; render(); if ($("remember").checked) save(); }); }

async function main() {
  setupGlobals();
  let saved = null; try { saved = JSON.parse(localStorage.getItem(STORE) || "null"); } catch { saved = null; }
  if (restore(saved)) { $("remember").checked = true; syncGlobals(); buildOffers(); update(); } else load("three");
  try {
    const F = await (await fetch("../retirement/frontier/data.json")).json();
    const changes = { everything: F.categories.everything.change }, first = F.categories_first_change;
    cpiRates = {};
    for (const [k, n] of [["decade", 120], ["five", 60]]) cpiRates[k] = annualRate(cpiIndex(changes, first, addMonths(F.last, -n), n));
    $("cpi-note").textContent = `Last 10 years of US CPI-U (BLS, through ${F.last}): ${(cpiRates.decade * 100).toFixed(1)}% a year. Last 5 years: ${(cpiRates.five * 100).toFixed(1)}%.`;
    for (const b of document.querySelectorAll("[data-cpi]")) b.disabled = false;
    if (!$("remember").checked) { state.g.cpi = +(cpiRates.decade * 100).toFixed(2); syncGlobals(); update(); }
  } catch { $("cpi-note").textContent = "Could not load the CPI history, so inflation stays at the 2.5% default. Change it above."; }
}
main();
