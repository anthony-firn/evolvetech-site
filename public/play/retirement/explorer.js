import { Scatter } from "./scatter.js";

const FUNDS = {
  VTI: "US total stock market", VBR: "US small-cap value stocks", SPMO: "US momentum stocks", XLP: "US consumer staples", XLU: "US utilities",
  XLV: "US health care", REIT: "Real estate trusts", NTSX: "Stocks + Treasuries, 1.5x", RSSB: "Global stocks + bonds, return-stacked",
  TQQQ: "Nasdaq-100, 3x daily leverage", GDE: "Stocks + gold, return-stacked", GLD: "Gold", UGL: "Gold, 2x daily leverage",
  DBMF: "Managed futures (trend)", KMLM: "Managed futures (trend)", BND: "US bonds", TLT: "Long US Treasuries",
  ZROZ: "Long zero-coupon Treasuries", TYD: "7–10 year Treasuries, 3x daily leverage", TMF: "Long Treasuries, 3x daily leverage",
  UUP: "US dollar index",
};
const LEVERAGED = new Set(["TQQQ", "UGL", "TYD", "TMF"]);
const $ = (id) => document.getElementById(id);
const money = (n) => "$" + Math.round(n).toLocaleString("en-US");
const pct = (x, digits = 0) => (x * 100).toFixed(digits) + "%";
const state = { amount: 250000, scenario: "base", sort: "print_typical", group: "All", selected: null, inflation: 0, mapRisk: "deep_dip" };
let DATA, map;

function monthly(rate) { return (rate * state.amount) / 12; }

// Pay rises with CPI-U. If your costs rise `gap` faster a year, pay in year t buys (1 + gap)^-t of what it buys at CPI-U.
// Income metrics are restated with the average of that factor over their years (mid-year), treating real pay as level.
const PERIODS = { print_typical: [0, 40], print_bad: [0, 40], print_lean_month: [0, 40], print_y1_10_typ: [0, 10],
                  print_y1_10_bad: [0, 10], print_y11_20_typ: [10, 20], print_y21_40_typ: [20, 40] };
function yours(m, key) {
  const g = state.inflation / 100;
  if (key === "left_typical") return m[key] * (1 + g) ** -40;
  const span = PERIODS[key];
  if (!span || !g) return m[key];
  let f = 0;
  for (let t = span[0]; t < span[1]; t++) f += (1 + g) ** -(t + 0.5);
  return m[key] * f / (span[1] - span[0]);
}
const RISK = { deep_dip: "Chance of dipping below 70%", lose_value: "Chance of ending below the start", run_dry: "Chance of running dry" };

function render() {
  const visible = DATA.strategies.filter((s) => state.group === "All" || s.group === state.group).filter((s) => s.scenarios[state.scenario]);
  drawMap(visible);
  const rows = DATA.strategies
    .filter((s) => state.group === "All" || s.group === state.group)
    .filter((s) => s.scenarios[state.scenario])
    .sort((a, b) => {
      const x = a.scenarios[state.scenario][state.sort], y = b.scenarios[state.scenario][state.sort];
      return state.sort.startsWith("print") ? y - x : x - y;
    });
  const top = Math.max(...rows.map((s) => yours(s.scenarios[state.scenario], "print_typical")));
  $("rows").replaceChildren(...rows.map((s) => {
    const m = s.scenarios[state.scenario];
    const tr = document.createElement("tr");
    tr.tabIndex = 0;
    tr.className = (s.reference ? "reference " : "") + (state.selected === s.id ? "selected" : "");
    tr.setAttribute("aria-selected", String(state.selected === s.id));
    const cells = [
      [s.name, "name", s.group],
      [money(monthly(yours(m, "print_typical"))), "num strong"],
      [money(monthly(yours(m, "print_bad"))), "num"],
      [null, "bar-col"],
      [pct(m.lose_value), "num " + risk(m.lose_value, 0.1, 0.25)],
      [pct(m.deep_dip), "num " + risk(m.deep_dip, 0.15, 0.35)],
      [pct(m.run_dry, 1), "num " + risk(m.run_dry, 0.01, 0.05)],
    ];
    for (const [text, cls, sub] of cells) {
      const td = document.createElement(cls === "name" ? "th" : "td");
      if (cls === "name") td.scope = "row";
      td.className = cls;
      if (text !== null) td.append(text);
      if (cls === "name" && map?.frontier?.has(s.id)) { const b = document.createElement("span"); b.className = "badge"; b.textContent = "frontier"; td.append(b); }
      if (sub) { const span = document.createElement("span"); span.textContent = sub; td.append(span); }
      if (cls === "bar-col") {
        const track = document.createElement("div"); track.className = "track";
        const bad = document.createElement("div"); bad.className = "bad"; bad.style.width = (yours(m, "print_bad") / top) * 100 + "%";
        const typ = document.createElement("div"); typ.className = "typ"; typ.style.width = (yours(m, "print_typical") / top) * 100 + "%";
        track.append(typ, bad); td.append(track);
      }
      tr.append(td);
    }
    const choose = () => { select(s.id); $("detail").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "nearest" }); };
    tr.addEventListener("click", choose);
    tr.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(); } });
    return tr;
  }));
  $("caption").textContent = `Spendable income per month after tax, in ${state.inflation ? "your dollars (your inflation " +
    (state.inflation > 0 ? "+" : "") + state.inflation.toFixed(1) + " points vs CPI-U)" : "today's dollars"}, and break risk over 40 years ` +
    `(measured against CPI-U). Select a row for details.`;
  detail();
}

function drawMap(rows) {
  const points = rows.map((s) => {
    const m = s.scenarios[state.scenario];
    const y = monthly(yours(m, "print_typical"));
    return { id: s.id, name: s.name, slot: s.reference ? 2 : 1, x: m[state.mapRisk], y,
             ghost: state.inflation ? { x: m[state.mapRisk], y: monthly(m.print_typical) } : null,
             detail: [["in a bad history (1 in 10)", money(monthly(yours(m, "print_bad")))], ["family", s.group]] };
  });
  map.opts.xLabel = RISK[state.mapRisk];
  map.update(points, { selected: state.selected });
}

function select(id) { state.selected = id; render(); }

function risk(x, ok, bad) { return x <= ok ? "low" : x >= bad ? "high" : "mid"; }

function detail() {
  const s = DATA.strategies.find((x) => x.id === state.selected) || DATA.strategies[0];
  const m = s.scenarios[state.scenario], r = s.rules, h = s.history;
  const box = $("detail");
  box.replaceChildren();
  const h2 = document.createElement("h2"); h2.textContent = s.name; box.append(h2);
  const lead = document.createElement("p"); lead.className = "detail-lead";
  lead.textContent = `On ${money(state.amount)}, typical histories paid ${money(monthly(yours(m, "print_typical")))} a month; the worst 1 in 10 histories paid ${money(monthly(yours(m, "print_bad")))}. ` +
    `In a lean month (1 in 10) the payout was ${money(monthly(yours(m, "print_lean_month")))}. Typical money left after 40 years: ${pct(yours(m, "left_typical"))} of the start, after ${state.inflation ? "your" : ""} inflation.`;
  box.append(lead);

  const grid = document.createElement("div"); grid.className = "detail-grid";
  const funds = document.createElement("div");
  const fh = document.createElement("h3"); fh.textContent = "Funds"; funds.append(fh);
  const stack = document.createElement("div"); stack.className = "stack"; stack.setAttribute("aria-hidden", "true");
  const list = document.createElement("ul"); list.className = "fund-list";
  Object.entries(s.alloc).forEach(([ticker, weight], i) => {
    const seg = document.createElement("span"); seg.style.width = weight + "%"; seg.className = "c" + (i % 8); stack.append(seg);
    const li = document.createElement("li");
    const sw = document.createElement("span"); sw.className = "swatch c" + (i % 8);
    const name = document.createElement("strong"); name.textContent = `${ticker} ${weight}%`;
    li.append(sw, name, " " + (FUNDS[ticker] || ""));
    if (LEVERAGED.has(ticker)) { const tag = document.createElement("em"); tag.textContent = "leveraged"; li.append(" ", tag); }
    list.append(li);
  });
  funds.append(stack, list);

  const rules = document.createElement("div");
  const rh = document.createElement("h3"); rh.textContent = "Rules"; rules.append(rh);
  const rl = document.createElement("ul"); rl.className = "plain";
  for (const text of [
    `Base pay ${r.base}% of the starting value a year, raised with inflation.`,
    `Bonus: gains above ${pct(1 + r.skim)} of the inflation-adjusted start move to cash, paid out over ${r.bucket_months} months.`,
    `Guardrail: below ${pct(r.cut_below)} of the start, base pay drops to ${pct(r.cut_to)} of normal until it recovers.`,
    `Base pay never cut in ${pct(m.base_never_cut)} of histories; ${pct(m.steady)} of years stayed within 25% of the year before.`,
  ]) { const li = document.createElement("li"); li.textContent = text; rl.append(li); }
  rules.append(rl);

  const decades = document.createElement("div");
  const dh = document.createElement("h3"); dh.textContent = "Typical monthly income by period"; decades.append(dh);
  const dl = document.createElement("dl"); dl.className = "decades";
  for (const [label, key] of [["Years 1–10", "print_y1_10_typ"], ["Years 11–20", "print_y11_20_typ"], ["Years 21–40", "print_y21_40_typ"]]) {
    const d = document.createElement("div"); const dt = document.createElement("dt"); dt.textContent = label;
    const dd = document.createElement("dd"); dd.textContent = money(monthly(yours(m, key))); d.append(dt, dd); dl.append(d);
  }
  decades.append(dl);
  if (h.cagr !== undefined) {
    const p = document.createElement("p"); p.className = "small";
    p.textContent = `Backtest without withdrawals from ${h.start.slice(0, 4)} (testfol.io): ${h.cagr.toFixed(1)}% a year, worst drop ${Math.abs(h.mdd).toFixed(0)}%.`;
    decades.append(p);
  }
  grid.append(funds, rules, decades);
  box.append(grid);
}

async function main() {
  DATA = await (await fetch("data.json")).json();
  for (const [key, label] of Object.entries(DATA.scenarios)) $("scenario").append(new Option(label, key));
  for (const group of ["All", ...new Set(DATA.strategies.map((s) => s.group))]) {
    const b = document.createElement("button"); b.type = "button"; b.textContent = group;
    b.setAttribute("aria-pressed", String(group === state.group));
    b.addEventListener("click", () => {
      state.group = group;
      document.querySelectorAll("#filters button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      render();
    });
    $("filters").append(b);
  }
  state.selected = DATA.strategies[0].id;
  map = new Scatter($("map"), { label: "Strategies by typical monthly income and risk, with the frontier", xLabel: RISK.deep_dip,
    yLabel: "Typical monthly income", xFormat: (v) => pct(v, 1), xTicksFormat: (v) => pct(v), yFormat: money, onSelect: select, height: 360 });
  for (const [key, label] of [["deep_dip", "Dips below 70%"], ["lose_value", "Ends below start"], ["run_dry", "Runs dry"]]) {
    const b = document.createElement("button"); b.type = "button"; b.className = "chip"; b.textContent = label;
    b.setAttribute("aria-pressed", String(key === state.mapRisk));
    b.addEventListener("click", () => { state.mapRisk = key; $("map-risk").querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); render(); });
    $("map-risk").append(b);
  }
  const setInflation = (v) => {
    state.inflation = Math.max(-3, Math.min(3, Math.round((Number(v) || 0) * 10) / 10));
    $("inflation").value = state.inflation;
    $("inflation-out").value = state.inflation ? (state.inflation > 0 ? "+" : "−") + Math.abs(state.inflation).toFixed(1) + " points a year" : "same as CPI-U";
  };
  setInflation(new URLSearchParams(location.search).get("inflation"));
  $("inflation").addEventListener("input", (e) => { setInflation(e.target.value); render(); });
  const setAmount = (v) => {
    state.amount = Math.min(5000000, Math.max(10000, Number(v) || 10000));
    $("amount").value = state.amount; $("amount-range").value = Math.min(state.amount, 2000000); render();
  };
  $("amount").addEventListener("change", (e) => setAmount(e.target.value));
  $("amount-range").addEventListener("input", (e) => setAmount(e.target.value));
  $("scenario").addEventListener("change", (e) => { state.scenario = e.target.value; render(); });
  $("sort").addEventListener("change", (e) => { state.sort = e.target.value; render(); });
  render();
}

main().catch((error) => { $("rows").textContent = "Could not load the research data: " + error; });
