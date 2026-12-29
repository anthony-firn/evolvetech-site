// Portfolio results (frontier and spending plan) are paused until they are rebuilt on openly licensed data; see index.html.
import { personalIndex, cpiIndex, annualRate, lineRates, monthIndex, addMonths } from "../lab-math.js";
import { lineChart } from "../linechart.js";

// [key, label, group]; the mortgage is fixed in dollars, every other line follows its own CPI category.
const LINES = [
  ["rent", "Rent", "Home"], ["mortgage", "Mortgage payment (fixed rate)", "Home"], ["property_tax", "Property tax", "Home"],
  ["home_insurance", "Home insurance", "Home"], ["home_upkeep", "Upkeep, furnishings, household help", "Home"],
  ["groceries", "Groceries", "Food"], ["dining", "Eating out", "Food"],
  ["energy", "Electricity and gas", "Utilities"], ["water_trash", "Water, sewer and trash", "Utilities"], ["phone_internet", "Phone and internet", "Utilities"],
  ["gasoline", "Gasoline", "Getting around"], ["car_insurance", "Car insurance", "Getting around"], ["car_upkeep", "Car repairs and fees", "Getting around"],
  ["car_purchase", "Buying cars", "Getting around"], ["travel", "Airfare and transit", "Getting around"],
  ["health_insurance", "Health insurance", "Health"], ["medical", "Doctors, dental and drugs", "Health"],
  ["clothing", "Clothing", "Everything else"], ["recreation", "Recreation, hobbies, trips", "Everything else"],
  ["personal_other", "Personal care and other", "Everything else"], ["everything", "Anything else (follows CPI-U)", "Everything else"],
];
// BLS Consumer Expenditure Survey 2025, reference person 65 or older ($/year from FRED CXU…LB0407M), per month.
// Excludes cash contributions and personal insurance/pensions. Vehicle insurance vs repairs and property tax vs upkeep
// are estimated splits of "other vehicle expenses" ($3,760) and owned-dwelling costs other than mortgage interest ($7,285).
const RETIREE = {
  rent: 297, mortgage: 155, property_tax: 267, home_insurance: 108, home_upkeep: 629, groceries: 451, dining: 235,
  energy: 212, water_trash: 75, phone_internet: 104, gasoline: 146, car_insurance: 158, car_upkeep: 155, car_purchase: 306,
  travel: 78, health_insurance: 451, medical: 215, clothing: 115, recreation: 365, personal_other: 280, everything: 0,
};
const owner = { rent: 0, mortgage: 0, property_tax: RETIREE.property_tax, home_insurance: RETIREE.home_insurance, home_upkeep: RETIREE.home_upkeep };
const PRESETS = {
  cpi: { label: "Average household (CPI-U)", lines: { everything: 4800 }, note: "Everything follows CPI-U, so your rate equals CPI-U." },
  retiree: { label: "Retiree 65+", lines: RETIREE, years: 15, note: "Average spending of households 65 and older (BLS, 2025). Mortgage interest is an average across owners with and without a loan." },
  renter: { label: "Retiree who rents", lines: { ...RETIREE, rent: 1060, mortgage: 0, property_tax: 0, home_insurance: 0, home_upkeep: 396 },
            note: "Example: the 65+ average with owners' housing costs moved into rent." },
  outright: { label: "Owns home outright", lines: { ...RETIREE, ...owner }, note: "Example: the 65+ average with no rent or mortgage." },
  mortgage: { label: "Paying a mortgage", lines: { ...RETIREE, ...owner, mortgage: 1200 }, years: 20,
              note: "Example: the 65+ average with a $1,200 fixed-rate payment and 20 years left." },
};
const STORE = "evolvetech.budget.v1";
const $ = (id) => document.getElementById(id);
const pct = (x, d = 1) => (x * 100).toFixed(d) + "%";
const pts = (x) => (x >= 0 ? "+" : "−") + Math.abs(x * 100).toFixed(2);
const money = (n) => "$" + Math.round(n).toLocaleString("en-US");

// `plan` keeps the spending-plan settings of a saved budget file so they survive until that section returns.
const state = { lines: { ...RETIREE }, years: 15, prop13: false, preset: "retiree", start: 1988, plan: null };
let DATA, CHANGES, END, queued = false;

/** Redraw once per animation frame however many inputs fire. */
function schedule() {
  if (queued) return;
  queued = true;
  requestAnimationFrame(() => { queued = false; update(); });
}

function budgetLines() {
  return LINES.map(([key]) => ({
    key, monthly: Number(state.lines[key]) || 0,
    ...(key === "mortgage" ? { fixed: true, yearsLeft: state.years } : {}),
    ...(key === "property_tax" && state.prop13 ? { cap: 0.02 } : {}),
  }));
}

function buildInputs() {
  const groups = new Map();
  for (const [key, label, group] of LINES) {
    if (!groups.has(group)) {
      const fs = document.createElement("fieldset"); const lg = document.createElement("legend"); lg.textContent = group;
      fs.append(lg); groups.set(group, fs); $("lines").append(fs);
    }
    const row = document.createElement("div"); row.className = "line-row";
    const lab = document.createElement("label"); lab.htmlFor = "in-" + key; lab.textContent = label;
    const note = document.createElement("small"); note.id = "rate-" + key; lab.append(note);
    const range = document.createElement("input"); range.type = "range"; range.min = 0; range.max = 3000; range.step = 5;
    range.setAttribute("aria-label", label + " slider");
    const amt = document.createElement("span"); amt.className = "amt";
    const num = document.createElement("input"); num.type = "number"; num.id = "in-" + key; num.min = 0; num.max = 100000; num.step = 5; num.inputMode = "numeric";
    amt.append("$", num);
    const set = (v, fromRange) => {
      state.lines[key] = Math.max(0, Math.min(100000, Number(v) || 0)); state.preset = null;
      if (fromRange) num.value = state.lines[key]; else range.value = Math.min(3000, state.lines[key]);
      markPreset(); schedule();
    };
    range.addEventListener("input", () => set(range.value, true));
    num.addEventListener("change", () => set(num.value, false));
    row.append(lab, range, amt); groups.get(group).append(row);
    row.dataset.key = key;
  }
}

function syncInputs() {
  for (const [key] of LINES) {
    const v = state.lines[key] || 0;
    $("in-" + key).value = v;
    $("in-" + key).closest(".line-row").querySelector("input[type=range]").value = Math.min(3000, v);
  }
  $("mortgage-years").value = state.years; $("mortgage-years-out").value = state.years;
  $("prop13").checked = state.prop13;
}

function markPreset() {
  document.querySelectorAll("#presets button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.preset === state.preset)));
  $("preset-note").textContent = state.preset ? PRESETS[state.preset].note : "Your own mix.";
}

function applyPreset(name) {
  const p = PRESETS[name];
  state.lines = Object.fromEntries(LINES.map(([k]) => [k, p.lines[k] || 0]));
  if (p.years) state.years = p.years;
  state.preset = name; syncInputs(); markPreset(); update();
}

function window_() {
  const base = addMonths(`${state.start}-01`, -1);
  return { base, n: monthIndex(base, END) };
}

function update() {
  const lines = budgetLines();
  const total = lines.reduce((a, l) => a + l.monthly, 0);
  $("total").textContent = money(total) + " a month";
  const { base, n } = window_();
  const first = DATA.categories_first_change;
  const you = total > 0 ? personalIndex(lines, CHANGES, first, base, n) : cpiIndex(CHANGES, first, base, n);
  const cpi = cpiIndex(CHANGES, first, base, n);
  const ry = annualRate(you), rc = annualRate(cpi);
  $("rate-sub").textContent = `Average yearly price change for your budget, ${state.start} to ${END.slice(0, 4)}.`;
  $("t-you").textContent = pct(ry, 2); $("t-cpi").textContent = pct(rc, 2); $("t-gap").textContent = pts(ry - rc);
  $("dollar-line").textContent = `What cost you $1.00 in ${state.start} costs ${money100(you[n])} now; at CPI-U it would be ${money100(cpi[n])}.`;
  drawInflation(you, cpi, base);
  drivers(lines, total, base, n);
  if ($("remember").checked) save();
}

const money100 = (v) => "$" + v.toFixed(2);

function drivers(lines, total, base, n) {
  const rates = Object.fromEntries(lineRates(lines, CHANGES, DATA.categories_first_change, base, n).map((r) => [r.key, r.rate]));
  for (const [key] of LINES) $("rate-" + key).textContent = (key === "mortgage" ? "fixed: 0.0%" : (rates[key] >= 0 ? "+" : "") + pct(rates[key])) + " a year";
  const list = $("drivers"); list.replaceChildren();
  if (!total) return;
  const head = document.createElement("li"); head.className = "head";
  head.append("Biggest lines", Object.assign(document.createElement("span"), { textContent: "Share" }), Object.assign(document.createElement("span"), { textContent: "Prices/yr" }));
  list.append(head);
  lines.filter((l) => l.monthly > 0).sort((a, b) => b.monthly - a.monthly).slice(0, 6).forEach((l) => {
    const li = document.createElement("li");
    const label = LINES.find(([k]) => k === l.key)[1];
    const share = document.createElement("span"); share.textContent = pct(l.monthly / total, 0);
    const rate = document.createElement("span"); rate.textContent = l.fixed ? "0.0%" : (l.cap ? "≤2.0%" : pct(rates[l.key]));
    li.append(label, share, rate); list.append(li);
  });
}

function drawInflation(you, cpi, base) {
  const hi = Math.max(...you, ...cpi), lo = Math.min(1, ...you, ...cpi);
  const step = [0.1, 0.25, 0.5, 1, 2, 5].find((s) => (hi - lo) / s <= 5) || 10;
  const yTicks = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) yTicks.push(v);
  const y0 = Number(base.slice(0, 4)) + 1, y1 = Number(END.slice(0, 4));
  const every = Math.ceil((y1 - y0) / 6 / 5) * 5 || 5, xTicks = [];
  for (let y = Math.ceil(y0 / every) * every; y <= y1; y += every) xTicks.push([monthIndex(base, `${y}-01`), String(y)]);
  lineChart($("inflation-chart"), [{ label: "CPI-U", values: cpi, cls: "cpi" }, { label: "You", values: you, cls: "you" }], {
    ariaLabel: `Price level for your budget and for CPI-U since ${state.start}`, lo, hi, yTicks, xTicks, height: 190,
    yFormat: (v) => "$" + v.toFixed(v < 10 ? 2 : 0), endLabel: (s, v) => `${s.label} ${money100(v)}`,
    tipTitle: (i) => addMonths(base, i), tipRows: (i) => [[money100(you[i]), "your budget"], [money100(cpi[i]), "CPI-U"]],
  });
}

function snapshot() {
  return { version: 1, lines: state.lines, mortgageYears: state.years, prop13: state.prop13, ...(state.plan ? { plan: state.plan } : {}) };
}
function save() { try { localStorage.setItem(STORE, JSON.stringify(snapshot())); } catch { /* storage blocked */ } }
function load(obj) {
  if (!obj || typeof obj !== "object" || typeof obj.lines !== "object") throw new Error("Not a budget file");
  state.lines = Object.fromEntries(LINES.map(([k]) => [k, Math.max(0, Math.min(100000, Number(obj.lines[k]) || 0))]));
  state.years = Math.max(1, Math.min(30, Number(obj.mortgageYears) || 15)); state.prop13 = Boolean(obj.prop13); state.preset = null;
  const plan = obj.plan && typeof obj.plan === "object" ? obj.plan : null;
  state.plan = plan && Object.fromEntries(["every", "age", "planTo", "savings", "spend"]
    .filter((k) => Number.isFinite(Number(plan[k]))).map((k) => [k, Number(plan[k])]));
  syncInputs(); markPreset(); update();
}

async function main() {
  DATA = await (await fetch("data.json")).json();
  CHANGES = Object.fromEntries(Object.entries(DATA.categories).map(([k, v]) => [k, v.change]));
  END = DATA.last;
  $("start").max = Number(END.slice(0, 4)) - 1;
  for (const [name, p] of Object.entries(PRESETS)) {
    const b = document.createElement("button"); b.type = "button"; b.textContent = p.label; b.dataset.preset = name;
    b.addEventListener("click", () => applyPreset(name)); $("presets").append(b);
  }
  buildInputs();
  $("mortgage-years").addEventListener("input", (e) => { state.years = Number(e.target.value); $("mortgage-years-out").value = state.years; schedule(); });
  $("prop13").addEventListener("change", (e) => { state.prop13 = e.target.checked; schedule(); });
  $("start").addEventListener("input", (e) => { state.start = Number(e.target.value); $("start-out").value = state.start; schedule(); });
  $("remember").addEventListener("change", (e) => { if (e.target.checked) save(); else try { localStorage.removeItem(STORE); } catch { /* blocked */ } });
  $("download").addEventListener("click", () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(snapshot(), null, 1)], { type: "application/json" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: "my-budget.json" }); a.click(); URL.revokeObjectURL(url);
  });
  $("open-file").addEventListener("change", async (e) => {
    const file = e.target.files[0]; if (!file) return;
    try { load(JSON.parse(await file.text())); } catch (err) { $("preset-note").textContent = "Could not read that file: " + err.message; }
    e.target.value = "";
  });
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(STORE) || "null"); } catch { saved = null; }
  if (saved) { $("remember").checked = true; load(saved); } else applyPreset("retiree");
  addEventListener("resize", () => { clearTimeout(main.t); main.t = setTimeout(update, 120); });
  document.addEventListener("themechange", update);
}

main().catch((error) => { $("rate-sub").textContent = "Could not load the research data: " + error; });
