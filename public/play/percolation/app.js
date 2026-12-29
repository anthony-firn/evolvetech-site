// "When does a network connect?": percolation on a grid and a random network.
// The measured values come from the emergence repository (crate statmech,
// analysis/percolation.md); everything drawn here is computed in the browser.
"use strict";
// ---------- seeded generator (SplitMix32-style, enough for a picture) ----------
function rng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x9e3779b9) >>> 0;
    let z = s;
    z = Math.imul(z ^ (z >>> 16), 0x85ebca6b) >>> 0;
    z = Math.imul(z ^ (z >>> 13), 0xc2b2ae35) >>> 0;
    return ((z ^ (z >>> 16)) >>> 0) / 4294967296;
  };
}
// ---------- union-find ----------
function components(n, edges, on) {
  const parent = new Int32Array(n), size = new Int32Array(n).fill(1);
  for (let i = 0; i < n; i++) parent[i] = i;
  const find = (i) => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; } return i; };
  for (let e = 0; e < edges.length; e++) {
    if (!on[e]) continue;
    let a = find(edges[e][0]), b = find(edges[e][1]);
    if (a === b) continue;
    if (size[a] < size[b]) [a, b] = [b, a];
    parent[b] = a; size[a] += size[b];
  }
  let best = 0, root = 0;
  for (let i = 0; i < n; i++) { const r = find(i); if (size[r] > best) { best = size[r]; root = r; } }
  const inBig = new Uint8Array(n);
  for (let i = 0; i < n; i++) inBig[i] = find(i) === root ? 1 : 0;
  return { best, inBig };
}
const css = (name) => getComputedStyle(document.querySelector(".perc")).getPropertyValue(name).trim();

// ---------- the two systems ----------
const L = 40, NN = 400, MMAX = 600;
let grid, net;
function build(seed) {
  const r = rng(seed);
  // Grid: open boundaries, bonds right and up; each bond gets a fixed random number,
  // so raising p only ever adds links (the same picture as a Newman-Ziff sweep).
  const gEdges = [];
  for (let y = 0; y < L; y++) for (let x = 0; x < L; x++) {
    if (x + 1 < L) gEdges.push([y * L + x, y * L + x + 1]);
    if (y + 1 < L) gEdges.push([y * L + x, (y + 1) * L + x]);
  }
  grid = { n: L * L, edges: gEdges, u: gEdges.map(() => r()) };
  // Network: 600 candidate links between random pairs; mean degree = 3p.
  const nEdges = [];
  while (nEdges.length < MMAX) {
    const a = Math.floor(r() * NN), b = Math.floor(r() * NN);
    if (a !== b) nEdges.push([a, b]);
  }
  net = { n: NN, edges: nEdges, u: nEdges.map(() => r()), pos: layout(NN, nEdges, r) };
  for (const sys of [grid, net]) { sys.best = sweep(sys); sys.curve = sys.best.map((b) => b / sys.n); }
}
// Force layout of the full candidate network, computed once per draw.
function layout(n, edges, r) {
  const x = new Float64Array(n), y = new Float64Array(n), fx = new Float64Array(n), fy = new Float64Array(n);
  for (let i = 0; i < n; i++) { const a = 2 * Math.PI * r(), d = Math.sqrt(r()); x[i] = d * Math.cos(a); y[i] = d * Math.sin(a); }
  const k = 1.6 / Math.sqrt(n);
  for (let it = 0; it < 220; it++) {
    fx.fill(0); fy.fill(0);
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
      const dx = x[i] - x[j], dy = y[i] - y[j], d2 = dx * dx + dy * dy + 1e-6, f = k * k / d2;
      fx[i] += dx * f; fy[i] += dy * f; fx[j] -= dx * f; fy[j] -= dy * f;
    }
    for (const [a, b] of edges) {
      const dx = x[a] - x[b], dy = y[a] - y[b], d = Math.sqrt(dx * dx + dy * dy) + 1e-9, f = d / k;
      fx[a] -= dx * f * 0.05; fy[a] -= dy * f * 0.05; fx[b] += dx * f * 0.05; fy[b] += dy * f * 0.05;
    }
    const step = 0.02 * (1 - it / 220) + 0.002;
    for (let i = 0; i < n; i++) {
      fx[i] -= x[i] * 0.6; fy[i] -= y[i] * 0.6;
      const m = Math.hypot(fx[i], fy[i]) + 1e-12, s = Math.min(step, m) / m;
      x[i] += fx[i] * s; y[i] += fy[i] * s;
    }
  }
  let ext = 0;
  for (let i = 0; i < n; i++) ext = Math.max(ext, Math.abs(x[i]), Math.abs(y[i]));
  return Array.from({ length: n }, (_, i) => [x[i] / ext, y[i] / ext]);
}
// Biggest-group size, in points, on a grid of p values for this draw.
const PS = Array.from({ length: 201 }, (_, i) => i / 200);
function sweep(sys) {
  return PS.map((p) => components(sys.n, sys.edges, sys.u.map((u) => u < p)).best);
}
// Exact giant fraction of an unlimited random network with mean degree c: S = 1 - exp(-c S).
function giant(c) {
  if (c <= 1) return 0;
  let s = 1;
  for (let i = 0; i < 100; i++) s = s - (s - 1 + Math.exp(-c * s)) / (1 - c * Math.exp(-c * s));
  return s;
}

// ---------- words for screen readers: slider value, image descriptions, the spoken summary ----------
// The slider's share of links, which moves in steps of 0.5%: 0.405 -> "40.5%", 0.4 -> "40%".
const pct = (v) => (100 * v).toFixed(1).replace(/\.0$/, "") + "%";
// Every group share on the page, shown or spoken, is written by this one function, so the readouts, the table view
// and what a screen reader hears always agree: 116 of 1600 points -> "7.3%" (rounding 116 / 1600 first gives 7.2%).
const share = (count, n) => (100 * count / n).toFixed(1) + "%";
// Every link joins two different points, so a biggest group of one point means no link is on.
const ALONE = "No links are on; every point is alone.";
// The share of links on where a curve first reaches half of all points, or null if it never does.
const halfway = (values) => { const j = values.findIndex((v) => v >= 0.5); return j < 0 ? null : PS[j]; };

// ---------- drawing ----------
function drawGrid(p) {
  const cv = document.getElementById("grid"), g = cv.getContext("2d"), W = cv.width, pad = 14, h = (W - 2 * pad) / (L - 1);
  const on = grid.u.map((u) => u < p), c = components(grid.n, grid.edges, on);
  g.fillStyle = css("--surface-1"); g.fillRect(0, 0, W, W);
  const xy = (i) => [pad + (i % L) * h, pad + (L - 1 - Math.floor(i / L)) * h];
  g.lineCap = "round";
  for (const pass of [0, 1]) {
    g.strokeStyle = pass ? css("--series-1") : css("--idle"); g.lineWidth = pass ? 4 : 2.5;
    g.beginPath();
    grid.edges.forEach(([a, b], e) => {
      if (!on[e] || (c.inBig[a] === 1) !== (pass === 1)) return;
      const [x1, y1] = xy(a), [x2, y2] = xy(b); g.moveTo(x1, y1); g.lineTo(x2, y2);
    });
    g.stroke();
  }
  // Does the biggest group touch both the left and right sides?
  let left = false, right = false;
  for (let y = 0; y < L; y++) { if (c.inBig[y * L]) left = true; if (c.inBig[y * L + L - 1]) right = true; }
  const spans = c.best > 1 && left && right;
  const el = document.getElementById("grid-read");
  el.textContent = "";
  const s = document.createElement("strong"); s.textContent = share(c.best, grid.n);
  el.append(s, " of points in the biggest group. " + (spans ? "It spans left to right." : "Nothing spans yet."));
  const linksOn = on.filter(Boolean).length;
  cv.setAttribute("aria-label", "Square grid of " + L + " by " + L + " points" + (c.best === 1 ? ". " + ALONE : " with " + linksOn + " of " +
    grid.edges.length + " links on. The biggest group, drawn in blue with thicker lines, has " + c.best + " points, " + share(c.best, grid.n) +
    " of all points. " + (spans ? "It reaches from the left side to the right side." : "Nothing reaches from the left side to the right side yet.")));
  return { percent: share(c.best, grid.n), spans };
}
function drawNet(p) {
  const cv = document.getElementById("net"), g = cv.getContext("2d"), W = cv.width, R = W / 2 - 16;
  const on = net.u.map((u) => u < p), c = components(net.n, net.edges, on);
  g.fillStyle = css("--surface-1"); g.fillRect(0, 0, W, W);
  const xy = (i) => [W / 2 + R * net.pos[i][0], W / 2 + R * net.pos[i][1]];
  for (const pass of [0, 1]) {
    g.strokeStyle = pass ? css("--series-2") : css("--idle"); g.lineWidth = pass ? 2.5 : 1.5;
    g.beginPath();
    net.edges.forEach(([a, b], e) => {
      if (!on[e] || (c.inBig[a] === 1) !== (pass === 1)) return;
      const [x1, y1] = xy(a), [x2, y2] = xy(b); g.moveTo(x1, y1); g.lineTo(x2, y2);
    });
    g.stroke();
  }
  for (let i = 0; i < net.n; i++) {
    const [x, y] = xy(i);
    g.beginPath(); g.arc(x, y, c.inBig[i] && c.best > 1 ? 5 : 3.5, 0, 2 * Math.PI);
    g.fillStyle = c.inBig[i] && c.best > 1 ? css("--series-2") : css("--idle"); g.fill();
    g.lineWidth = 1.5; g.strokeStyle = css("--surface-1"); g.stroke();
  }
  const el = document.getElementById("net-read");
  el.textContent = "";
  const s = document.createElement("strong"); s.textContent = share(c.best, net.n);
  el.append(s, " of points in the biggest group. Average links per point: " + (2 * p * MMAX / NN).toFixed(2) + ".");
  cv.setAttribute("aria-label", "Random network of " + net.n + " points" + (c.best === 1 ? ". " + ALONE : " with on average " +
    (2 * p * MMAX / NN).toFixed(2) + " links per point. The biggest group, drawn in orange with larger dots, has " + c.best + " points, " +
    share(c.best, net.n) + " of all points."));
  return { percent: share(c.best, net.n) };
}

// ---------- tables: a caption for screen readers, column and row headers, and keyboard scrolling when too wide ----------
function table(caption, heads) {
  const tb = document.createElement("table"), cap = tb.createCaption(), hr = tb.createTHead().insertRow();
  cap.className = "sr-only"; cap.textContent = caption;
  for (const h of heads) { const th = document.createElement("th"); th.scope = "col"; th.textContent = h; hr.appendChild(th); }
  // Data rows go through tBodies[0]: table.insertRow() would add them to the last row group, the thead.
  tb.createTBody();
  return tb;
}
// The first cell of each row says what the row is, so it is that row's header.
function rowHead(tr, text) { const th = document.createElement("th"); th.scope = "row"; th.textContent = text; tr.appendChild(th); }
// A table wider than the screen scrolls inside its wrapper; make that wrapper a named, focusable region so the
// arrow keys can scroll it. Re-checked whenever a table is redrawn, the window resizes or the table view opens.
function scrollers() {
  for (const w of document.querySelectorAll("#curve-table,#ladder-table,#results-table")) {
    const cap = w.querySelector("caption");
    if (cap && w.scrollWidth > w.clientWidth + 1) {
      w.tabIndex = 0; w.setAttribute("role", "region"); w.setAttribute("aria-label", cap.textContent + " (scrolls sideways)");
    } else { w.removeAttribute("tabindex"); w.removeAttribute("role"); w.removeAttribute("aria-label"); }
  }
}

// ---------- the curve chart (SVG, crosshair tooltip) ----------
const SVGNS = "http://www.w3.org/2000/svg";
const el = (name, attrs, parent) => { const e = document.createElementNS(SVGNS, name); for (const k in attrs) e.setAttribute(k, attrs[k]); if (parent) parent.appendChild(e); return e; };
const CH = { w: 960, h: 340, l: 56, r: 150, t: 14, b: 40, narrow: false };
let hideTip = () => {};
// Chart widths follow the element, so text keeps its size on a phone.
const widthOf = (svg) => Math.max(320, Math.round(svg.getBoundingClientRect().width) || 960);
const X = (p) => CH.l + p * (CH.w - CH.l - CH.r), Y = (v) => CH.t + (1 - v) * (CH.h - CH.t - CH.b);
// values are drawn; text(j) is how the value at PS[j] is written in the tooltip, the table view and the description.
const series = () => {
  const exact = PS.map((p) => giant(3 * p));
  return [
    { name: "Grid, this draw", color: css("--series-1"), values: grid.curve, dash: "", text: (j) => share(grid.best[j], grid.n) },
    { name: "Network, this draw", color: css("--series-2"), values: net.curve, dash: "", text: (j) => share(net.best[j], net.n) },
    { name: "Network, exact (unlimited size)", color: css("--series-2"), values: exact, dash: "6 5", text: (j) => share(exact[j], 1) },
  ];
};
function drawCurve(p) {
  const svg = document.getElementById("curve");
  svg.textContent = "";
  CH.w = widthOf(svg); CH.narrow = CH.w < 600;
  CH.l = CH.narrow ? 44 : 56; CH.r = CH.narrow ? 62 : 150; CH.h = CH.narrow ? 300 : 340;
  svg.setAttribute("viewBox", "0 0 " + CH.w + " " + CH.h);
  for (const v of [0, 0.25, 0.5, 0.75, 1]) {
    el("line", { x1: CH.l, x2: CH.w - CH.r, y1: Y(v), y2: Y(v), stroke: css("--rule"), "stroke-width": 1 }, svg);
    el("text", { x: CH.l - 8, y: Y(v) + 4, "text-anchor": "end" }, svg).textContent = Math.round(100 * v) + "%";
  }
  for (const v of CH.narrow ? [0, 1 / 3, 0.5, 1] : [0, 0.25, 1 / 3, 0.5, 0.75, 1]) {
    el("text", { x: X(v), y: CH.h - CH.b + 18, "text-anchor": "middle" }, svg).textContent = v === 1 / 3 ? "1/3" : v === 0.5 ? "1/2" : String(v);
  }
  el("text", { x: (CH.l + CH.w - CH.r) / 2, y: CH.h - 4, "text-anchor": "middle" }, svg).textContent = "share of links switched on";
  // Thresholds, labelled at the top.
  for (const [k, v, label] of [[0, 1 / 3, "network tips (exact)"], [1, 0.5, "grid tips (exact)"]]) {
    el("line", { x1: X(v), x2: X(v), y1: CH.t, y2: CH.h - CH.b, stroke: css("--text-secondary"), "stroke-width": 1, "stroke-dasharray": "2 4" }, svg);
    el("text", { x: X(v) + 5, y: CH.t + 12 + (CH.narrow ? 16 * k : 0) }, svg).textContent = CH.narrow ? label.replace(" (exact)", "") : label;
  }
  const ss = series();
  for (const s of ss) {
    const d = s.values.map((v, i) => (i ? "L" : "M") + X(PS[i]).toFixed(1) + " " + Y(v).toFixed(1)).join(" ");
    el("path", { d, fill: "none", stroke: s.color, "stroke-width": 2, "stroke-dasharray": s.dash, "stroke-linejoin": "round" }, svg);
  }
  // Direct labels at the right end, nudged apart.
  const ends = ss.map((s, i) => ({ i, y: Y(s.values[s.values.length - 1]) }));
  ends.sort((a, b) => a.y - b.y);
  for (let k = 1; k < ends.length; k++) if (ends[k].y - ends[k - 1].y < 16) ends[k].y = ends[k - 1].y + 16;
  // Direct labels, so the two solid lines are told apart by more than colour. Narrow charts keep a short margin.
  for (const e of ends) el("text", { x: CH.w - CH.r + 6, y: e.y + 4 }, svg).textContent = CH.narrow ? ["Grid", "Network", "Exact"][e.i] : ss[e.i].name.replace(", this draw", "").replace(" (unlimited size)", "");
  // Current slider position.
  el("line", { x1: X(p), x2: X(p), y1: CH.t, y2: CH.h - CH.b, stroke: css("--text-primary"), "stroke-width": 1.5 }, svg);
  const i = Math.round(p * 200);
  for (const s of ss.slice(0, 2)) el("circle", { cx: X(PS[i]), cy: Y(s.values[i]), r: 5, fill: s.color, stroke: css("--surface-1"), "stroke-width": 2 }, svg);
  // Crosshair layer.
  const hair = el("line", { y1: CH.t, y2: CH.h - CH.b, stroke: css("--text-secondary"), "stroke-width": 1, visibility: "hidden" }, svg);
  const hit = el("rect", { x: CH.l, y: CH.t, width: CH.w - CH.l - CH.r, height: CH.h - CH.t - CH.b, fill: "transparent" }, svg);
  const tip = document.getElementById("tip"), wrap = document.getElementById("curve-wrap");
  hideTip = () => { tip.style.display = "none"; hair.setAttribute("visibility", "hidden"); };
  const show = (clientX) => {
    const box = svg.getBoundingClientRect(), sx = (clientX - box.left) * CH.w / box.width;
    const j = Math.max(0, Math.min(200, Math.round((sx - CH.l) / (CH.w - CH.l - CH.r) * 200)));
    hair.setAttribute("x1", X(PS[j])); hair.setAttribute("x2", X(PS[j])); hair.setAttribute("visibility", "visible");
    tip.textContent = "";
    const head = document.createElement("div"); head.textContent = "links on: " + PS[j].toFixed(3); tip.appendChild(head);
    for (const s of ss) {
      const row = document.createElement("div"), key = document.createElement("span"), v = document.createElement("strong");
      key.className = "key"; key.style.background = s.color; v.textContent = s.text(j) + " ";
      row.append(key, v, s.name); tip.appendChild(row);
    }
    tip.style.display = "block";
    const left = (X(PS[j]) / CH.w) * box.width + 14;
    tip.style.left = Math.min(left, wrap.clientWidth - tip.offsetWidth - 8) + "px"; tip.style.top = "40px";
  };
  hit.addEventListener("pointermove", (ev) => show(ev.clientX));
  hit.addEventListener("pointerleave", () => hideTip());
  // Legend and table view.
  const lg = document.getElementById("curve-legend"); lg.textContent = "";
  for (const s of ss) {
    const it = document.createElement("span"), key = document.createElement("span");
    key.className = "key"; key.style.background = s.dash ? "repeating-linear-gradient(90deg," + s.color + " 0 5px,transparent 5px 8px)" : s.color;
    it.append(key, s.name); lg.appendChild(it);
  }
  const gh = halfway(grid.curve), nh = halfway(net.curve);
  svg.setAttribute("aria-label", "Line chart of the biggest group's share of all points against the share of links on, for this draw. At " +
    pct(p) + " of links on: grid " + ss[0].text(i) + ", network " + ss[1].text(i) + ", and " + ss[2].text(i) +
    " for a network of unlimited size. The grid's biggest group first holds half of all points at " + (gh === null ? "no share" : pct(gh)) +
    " of links on, the network's at " + (nh === null ? "no share" : pct(nh)) + ". The table view below lists the values.");
  const tb = table("Biggest group's share of all points, by share of links on, for this draw", ["links on", ...ss.map((s) => s.name)]);
  for (let j = 0; j <= 200; j += 10) {
    const row = tb.tBodies[0].insertRow(); rowHead(row, PS[j].toFixed(2));
    for (const s of ss) row.insertCell().textContent = s.text(j);
  }
  const t = document.getElementById("curve-table"); t.textContent = ""; t.appendChild(tb);
  scrollers();
}

// ---------- measured values (emergence analysis/percolation.md, runs of 2026-12-09) ----------
const MEAS = { bond: [0.500013, 0.000023], site: [0.592781, 0.000025] };
// [quantity, measured, known value, kind, source of the known value, difference]
// Network rows: replicate A of two (seeds 0 and 500), N up to 10^6 points.
const RESULTS = [
  ["Square grid, links: tipping point", "0.500013 +- 0.000023", "1/2", "exact", "Kesten 1980", "+0.6 sigma"],
  ["Square grid, points: tipping point", "0.592781 +- 0.000025", "0.5927460508", "published", "Jacobsen 2015, +-2e-14", "+1.4 sigma"],
  ["Triangle grid, points: tipping point", "0.50003 +- 0.00037", "1/2", "exact", "Sykes and Essam 1964; Kesten 1982", "+0.1 sigma"],
  ["Triangle grid, links: tipping point", "0.34746 +- 0.00010", "0.347296", "exact", "2 sin(pi/18); Sykes and Essam 1964, Wierman 1981", "+1.6 sigma"],
  ["Honeycomb grid, links: tipping point", "0.65279 +- 0.00010", "0.652704", "exact", "1 - 2 sin(pi/18); Sykes and Essam 1964, Wierman 1981", "+0.8 sigma"],
  ["Random network: tipping point, in average links per point", "0.9990 +- 0.0015", "1", "exact", "Erdos and Renyi 1960", "-0.7 sigma"],
  ["Random network, exactly 3 links per point: tipping point, in share of links on", "0.50012 +- 0.00036", "1/2", "exact", "1/(k-1); Callaway et al. 2000, Cohen et al. 2000", "+0.3 sigma"],
  ["Random network, average 2 links per point: share in the biggest group", "0.796819 +- 0.000029", "0.796812", "exact", "S = 1 - exp(-2S); Erdos and Renyi 1960", "+0.2 sigma"],
  ["Random network, average 1.5 links per point: share in the biggest group", "0.58268 +- 0.00004", "0.582812", "exact", "S = 1 - exp(-1.5S); Erdos and Renyi 1960", "-3.1 sigma (miss)"],
];

// ---------- ladder: estimates of the square-grid thresholds on one axis ----------
const LADDER = [
  { what: "Links (bond)", rows: [
    { label: "tree guess", v: 1 / 3, kind: "bound", note: "1/(4-1); a proven lower bound (Hamilton and Pryadko 2014)" },
    { label: "measured", v: MEAS.bond[0], se: MEAS.bond[1], kind: "measured", note: "grids 32 to 512, extrapolated" },
    { label: "exact", v: 0.5, kind: "exact", note: "Kesten 1980" } ] },
  { what: "Points (site)", rows: [
    { label: "tree guess", v: 1 / 3, kind: "bound", note: "1/(4-1); a proven lower bound (Hamilton and Pryadko 2014)" },
    { label: "measured", v: MEAS.site[0], se: MEAS.site[1], kind: "measured", note: "grids 32 to 512, extrapolated" },
    { label: "published", v: 0.59274605079210, kind: "published", note: "Jacobsen 2015, +-2e-14" } ] },
];
function drawLadder() {
  const svg = document.getElementById("ladder"); svg.textContent = "";
  const W = widthOf(svg), narrow = W < 600, lo = 0.3, hi = 0.62, l = narrow ? 96 : 150, r = narrow ? 18 : 40;
  svg.setAttribute("viewBox", "0 0 " + W + " 220");
  const x = (v) => l + (v - lo) / (hi - lo) * (W - l - r);
  for (let v = 0.3; v <= 0.6001; v += 0.05) {
    el("line", { x1: x(v), x2: x(v), y1: 20, y2: 190, stroke: css("--rule") }, svg);
    if (!narrow || Math.round(v * 100) % 10 === 0) el("text", { x: x(v), y: 210, "text-anchor": "middle" }, svg).textContent = v.toFixed(2);
  }
  LADDER.forEach((grp, gi) => {
    const y = 60 + gi * 80;
    el("text", { x: l - 12, y: y + 4, "text-anchor": "end" }, svg).textContent = grp.what;
    el("line", { x1: x(lo), x2: x(hi), y1: y, y2: y, stroke: css("--rule"), "stroke-width": 1 }, svg);
    for (const row of grp.rows) {
      const cx = x(row.v), color = row.kind === "measured" ? css("--series-1") : css("--text-primary");
      if (row.kind === "bound") {
        el("path", { d: `M${cx} ${y - 9} L${cx} ${y + 9} M${cx} ${y} L${cx + 10} ${y}`, stroke: color, "stroke-width": 2, fill: "none" }, svg);
      } else if (row.kind === "measured") {
        el("circle", { cx, cy: y, r: 6, fill: color, stroke: css("--surface-1"), "stroke-width": 2 }, svg);
      } else {
        el("path", { d: `M${cx} ${y - 8} L${cx + 7} ${y} L${cx} ${y + 8} L${cx - 7} ${y} Z`, fill: "none", stroke: color, "stroke-width": 2 }, svg);
      }
      const up = row.kind !== "measured";
      el("text", { x: cx, y: up ? y - 16 : y + 24, "text-anchor": "middle" }, svg).textContent = row.label;
    }
  });
  svg.setAttribute("aria-label", "Number line from 0.30 to 0.62 with estimates of where the square grid tips. " + LADDER.map((grp) => grp.what + ": " +
    grp.rows.map((row) => row.label + " " + (row.v === 1 / 3 ? "1/3, a proven lower bound" : row.se ? row.v.toFixed(6) : String(row.v).slice(0, 8))).join("; ")).join(". ") +
    ". A bound is drawn as a tick, a measurement as a filled dot, an exact or published value as a diamond. The table below lists each value and its source.");
  const tb = table("Estimates of where the square grid tips, and how far each can be trusted", ["threshold", "estimate", "value", "trust", "source"]);
  for (const grp of LADDER) for (const row of grp.rows) {
    const tr = tb.tBodies[0].insertRow();
    rowHead(tr, grp.what); tr.insertCell().textContent = row.label;
    tr.insertCell().textContent = row.se ? row.v.toFixed(6) + " +- " + row.se.toExponential(1) : row.v.toFixed(row.kind === "published" ? 14 : 6);
    const tag = document.createElement("span"); tag.className = "tag"; tag.textContent = row.kind; tr.insertCell().appendChild(tag);
    tr.insertCell().textContent = row.note;
  }
  const t = document.getElementById("ladder-table"); t.textContent = ""; t.appendChild(tb);
  scrollers();
}

// ---------- results table ----------
function drawResults() {
  const heads = ["quantity", "measured", "known", "source", "difference"];
  const tb = table("Measured values against exact or published values", heads);
  for (const r of RESULTS) {
    const tr = tb.tBodies[0].insertRow();
    rowHead(tr, r[0]); tr.insertCell().textContent = r[1];
    const c = tr.insertCell(); c.textContent = r[2] + " ";
    const tag = document.createElement("span"); tag.className = "tag"; tag.textContent = r[3]; c.appendChild(tag);
    tr.insertCell().textContent = r[4]; tr.insertCell().textContent = r[5];
    // Column names for the stacked layout on narrow screens (percolation.css).
    [...tr.cells].forEach((td, i) => { td.dataset.label = heads[i]; });
  }
  const t = document.getElementById("results-table"); t.textContent = ""; t.appendChild(tb);
  scrollers();
}

// ---------- wiring ----------
const slider = document.getElementById("p"), out = document.getElementById("pout"), said = document.getElementById("announce");
let seed = 7, now = null;
function render() {
  const p = Number(slider.value);
  out.textContent = p.toFixed(3);
  slider.setAttribute("aria-valuetext", pct(p) + " of links on");
  now = { p, grid: drawGrid(p), net: drawNet(p) };
  drawCurve(p);
}
// Screen readers hear the slider's own value on every step. What that step did is said once, politely, after the
// slider has been still for a moment, so holding an arrow key does not queue up a sentence per step.
// A new draw is said as one even if the slider moves again before the message goes out.
let sayTimer = 0, newDraw = false;
function sayResult(wait) {
  clearTimeout(sayTimer);
  sayTimer = setTimeout(() => {
    const text = (newDraw ? "New random draw. " : "") + pct(now.p) + " of links on. Grid: biggest group " + now.grid.percent + " of points, " +
      (now.grid.spans ? "spans left to right." : "does not span yet.") + " Network: biggest group " + now.net.percent + " of points.";
    newDraw = false;
    if (text !== said.textContent) said.textContent = text;
  }, wait);
}
slider.addEventListener("input", () => { render(); sayResult(700); });
document.getElementById("redraw").addEventListener("click", () => {
  seed += 1; build(seed); render();
  // Cleared first, so a second draw is announced even if its numbers match the first.
  said.textContent = ""; newDraw = true; sayResult(150);
});
document.addEventListener("themechange", () => { render(); drawLadder(); });
document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") hideTip(); });
document.querySelector(".perc details").addEventListener("toggle", scrollers);
// While the controls stick to the top, keep keyboard focus from scrolling in underneath them.
const controls = document.querySelector(".perc .controls");
function padForControls() {
  const sticky = getComputedStyle(controls).position === "sticky";
  document.documentElement.style.scrollPaddingTop = sticky ? Math.ceil(controls.getBoundingClientRect().height) + 24 + "px" : "";
}
new ResizeObserver(padForControls).observe(controls);
let lastWidth = 0;
addEventListener("resize", () => requestAnimationFrame(() => {
  padForControls();
  scrollers();
  const w = document.getElementById("curve").getBoundingClientRect().width;
  if (Math.abs(w - lastWidth) > 1) { lastWidth = w; drawCurve(Number(slider.value)); drawLadder(); }
}));
build(seed); render(); drawLadder(); drawResults();
