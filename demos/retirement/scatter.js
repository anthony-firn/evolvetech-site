// Risk/return scatter with a Pareto frontier. Points glide to new positions when inputs change.
// Lower x is better (risk, or price), higher y is better. Used by the income explorer, the inflation lab and the rent-or-buy planner.
import { pareto } from "./lab-math.js";

const NS = "http://www.w3.org/2000/svg";
const el = (name, attrs = {}, parent) => {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (parent) parent.append(node);
  return node;
};
const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

function niceTicks(lo, hi, count = 5) {
  const span = hi - lo || 1;
  const step0 = span / count, mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count) || 10 * mag;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(+v.toFixed(10));
  return out;
}

export class Scatter {
  /**
   * opts: {label, xLabel, yLabel, xHint?, yHint?, xFormat, yFormat, xTicksFormat?, yTicksFormat?, onSelect(id), height?}
   * points passed to update(): [{id, name, group, slot (1-3), x, y, ghost?: {x, y}, detail?: [[label, value]]}]
   */
  constructor(container, opts) {
    this.opts = { height: 420, ...opts };
    this.box = container;
    this.box.classList.add("viz-root", "scatter");
    this.svg = el("svg", { role: "img", "aria-label": opts.label, class: "scatter-svg" }, container);
    this.grid = el("g", { class: "grid" }, this.svg);
    this.links = el("g", { class: "links" }, this.svg);
    this.frontierPath = el("path", { class: "frontier", fill: "none" }, this.svg);
    this.ghosts = el("g", { class: "ghosts" }, this.svg);
    this.dots = el("g", { class: "dots" }, this.svg);
    this.labels = el("g", { class: "labels" }, this.svg);
    this.tip = document.createElement("div");
    this.tip.className = "tip"; this.tip.hidden = true; this.tip.setAttribute("role", "status");
    container.append(this.tip);
    this.state = new Map();   // id -> {x, y, gx, gy} currently drawn
    this.domain = null;
    this.points = [];
    this.selected = null;
    new ResizeObserver(() => this.draw(1)).observe(container);
  }

  update(points, { selected = this.selected, animate = true } = {}) {
    this.selected = selected;
    const from = new Map(this.state), fromDomain = this.domain;
    this.points = points;
    const target = this.fitDomain(points);
    const frontier = new Set(pareto(points.map((p) => [p.x, p.y])).map((i) => points[i].id));
    this.frontier = frontier;
    this.build();
    const go = (t) => {
      const e = 1 - (1 - t) ** 3;
      const lerp = (a, b) => (a == null ? b : a + (b - a) * e);
      for (const p of points) {
        const f = from.get(p.id) || {};
        this.state.set(p.id, { x: lerp(f.x, p.x), y: lerp(f.y, p.y), gx: lerp(f.gx, p.ghost?.x), gy: lerp(f.gy, p.ghost?.y) });
      }
      this.domain = fromDomain ? target.map((v, i) => lerp(fromDomain[i], v)) : target;
      this.draw(t);
    };
    cancelAnimationFrame(this.raf);
    if (!animate || reduced() || !fromDomain) return go(1);
    const start = performance.now();
    const tick = (now) => { const t = Math.min(1, (now - start) / 380); go(t); if (t < 1) this.raf = requestAnimationFrame(tick); };
    this.raf = requestAnimationFrame(tick);
  }

  fitDomain(points) {
    const xs = points.flatMap((p) => [p.x, p.ghost?.x].filter((v) => v != null));
    const ys = points.flatMap((p) => [p.y, p.ghost?.y].filter((v) => v != null));
    const pad = (lo, hi, f) => { const s = (hi - lo) || Math.abs(hi) || 1; return [lo - s * f, hi + s * f]; };
    const [x0, x1] = pad(Math.min(...xs), Math.max(...xs), 0.06);
    const [y0, y1] = pad(Math.min(...ys), Math.max(...ys), 0.08);
    return [Math.min(0, x0) < 0 && Math.min(...xs) >= 0 ? 0 : x0, x1, y0, y1];
  }

  build() {
    // (Re)create marks only when the set of points changes; positions are set in draw().
    const ids = this.points.map((p) => p.id).join("|");
    if (ids === this.ids) return this.restyle();
    this.ids = ids;
    this.links.replaceChildren(); this.ghosts.replaceChildren(); this.dots.replaceChildren(); this.labels.replaceChildren();
    this.marks = new Map();
    for (const p of this.points) {
      const link = el("line", { class: "link" }, this.links);
      const ghost = el("circle", { r: 4.5, class: `ghost s${p.slot}` }, this.ghosts);
      const dot = el("circle", { r: 5.5, class: `dot s${p.slot}` }, this.dots);
      const hit = el("circle", { r: 14, class: "hit", tabindex: 0, role: "button", "aria-label": p.name }, this.dots);
      const label = el("text", { class: "point-label" }, this.labels);
      label.textContent = p.name;
      const show = () => this.showTip(p.id);
      hit.addEventListener("pointerenter", show);
      hit.addEventListener("focus", show);
      hit.addEventListener("pointerleave", () => { this.tip.hidden = true; });
      hit.addEventListener("blur", () => { this.tip.hidden = true; });
      const choose = () => this.opts.onSelect?.(p.id);
      hit.addEventListener("click", choose);
      hit.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(); } });
      this.marks.set(p.id, { link, ghost, dot, hit, label });
    }
    this.restyle();
  }

  restyle() {
    for (const p of this.points) {
      const m = this.marks.get(p.id);
      m.dot.classList.toggle("on-frontier", this.frontier.has(p.id));
      m.dot.classList.toggle("selected", p.id === this.selected);
      m.hit.setAttribute("aria-label", `${p.name}: ${this.opts.yLabel} ${this.opts.yFormat(p.y)}, ${this.opts.xLabel} ${this.opts.xFormat(p.x)}` +
        (this.frontier.has(p.id) ? ", on the frontier" : ""));
    }
  }

  draw() {
    if (!this.domain || !this.marks) return;
    const W = Math.max(300, this.box.clientWidth), H = this.opts.height;
    const narrow = W < 560;
    const m = { l: narrow ? 52 : 64, r: narrow ? 12 : 24, t: 14, b: 48 };
    this.svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    this.svg.setAttribute("width", W); this.svg.setAttribute("height", H);
    const [x0, x1, y0, y1] = this.domain;
    const X = (v) => m.l + ((v - x0) / (x1 - x0)) * (W - m.l - m.r);
    const Y = (v) => H - m.b - ((v - y0) / (y1 - y0)) * (H - m.t - m.b);
    this.X = X; this.Y = Y;

    this.grid.replaceChildren();
    for (const v of niceTicks(y0, y1, 5)) {
      el("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v), class: "gridline" }, this.grid);
      const t = el("text", { x: m.l - 8, y: Y(v) + 4, class: "tick", "text-anchor": "end" }, this.grid);
      t.textContent = (this.opts.yTicksFormat || this.opts.yFormat)(v);
    }
    for (const v of niceTicks(x0, x1, narrow ? 4 : 6)) {
      el("line", { x1: X(v), x2: X(v), y1: m.t, y2: H - m.b, class: "gridline" }, this.grid);
      const t = el("text", { x: X(v), y: H - m.b + 18, class: "tick", "text-anchor": "middle" }, this.grid);
      t.textContent = (this.opts.xTicksFormat || this.opts.xFormat)(v);
    }
    const xl = el("text", { x: (m.l + W - m.r) / 2, y: H - 8, class: "axis-label", "text-anchor": "middle" }, this.grid);
    xl.textContent = `${this.opts.xLabel} → ${this.opts.xHint || "riskier"}`;
    const yl = el("text", { x: 14, y: m.t + 2, class: "axis-label", transform: `rotate(-90 14 ${m.t + 2})`, "text-anchor": "end" }, this.grid);
    yl.textContent = `${this.opts.yLabel} → ${this.opts.yHint || "better"}`;

    const front = this.points.filter((p) => this.frontier.has(p.id)).map((p) => this.state.get(p.id)).sort((a, b) => a.x - b.x || b.y - a.y);
    this.frontierPath.setAttribute("d", front.map((s, i) => `${i ? "L" : "M"}${X(s.x).toFixed(1)},${Y(s.y).toFixed(1)}`).join(""));

    const placed = [];
    const toLabel = this.points.filter((p) => this.frontier.has(p.id) || p.id === this.selected)
      .map((p) => ({ p, s: this.state.get(p.id) })).sort((a, b) => Y(a.s.y) - Y(b.s.y));
    for (const p of this.points) {
      const s = this.state.get(p.id), mk = this.marks.get(p.id);
      mk.dot.setAttribute("cx", X(s.x)); mk.dot.setAttribute("cy", Y(s.y));
      mk.hit.setAttribute("cx", X(s.x)); mk.hit.setAttribute("cy", Y(s.y));
      const hasGhost = s.gx != null && Math.hypot(X(s.gx) - X(s.x), Y(s.gy) - Y(s.y)) > 2;
      mk.ghost.style.display = mk.link.style.display = hasGhost ? "" : "none";
      if (hasGhost) {
        mk.ghost.setAttribute("cx", X(s.gx)); mk.ghost.setAttribute("cy", Y(s.gy));
        mk.link.setAttribute("x1", X(s.gx)); mk.link.setAttribute("y1", Y(s.gy));
        mk.link.setAttribute("x2", X(s.x)); mk.link.setAttribute("y2", Y(s.y));
      }
      mk.label.style.display = "none";
    }
    // Direct labels for frontier points and the selected one; nudge apart vertically, flip left near the right edge.
    for (const { p, s } of toLabel) {
      const lab = this.marks.get(p.id).label;
      const px = X(s.x), w = p.name.length * 6.6;
      const left = px + 10 + w > W - m.r;
      let py = Y(s.y) + 4;
      for (const q of placed) if (Math.abs(q.y - py) < 13 && Math.abs(q.x - px) < w + 20) py = q.y + 13;
      placed.push({ x: px, y: py });
      lab.setAttribute("x", left ? px - 10 : px + 10); lab.setAttribute("y", py);
      lab.setAttribute("text-anchor", left ? "end" : "start");
      lab.classList.toggle("selected", p.id === this.selected);
      lab.style.display = "";
    }
  }

  showTip(id) {
    const p = this.points.find((x) => x.id === id), s = this.state.get(id);
    if (!p || !this.X) return;
    this.tip.replaceChildren();
    const title = document.createElement("strong"); title.textContent = p.name; this.tip.append(title);
    const rows = [[this.opts.yLabel, this.opts.yFormat(p.y)], [this.opts.xLabel, this.opts.xFormat(p.x)], ...(p.detail || [])];
    for (const [k, v] of rows) {
      const row = document.createElement("div");
      const b = document.createElement("b"); b.textContent = v;
      row.append(b, " " + k);
      this.tip.append(row);
    }
    if (this.frontier.has(id)) { const f = document.createElement("div"); f.className = "tip-note"; f.textContent = "On the frontier: nothing else here has less risk and more return."; this.tip.append(f); }
    this.tip.hidden = false;
    const x = this.X(s.x), y = this.Y(s.y), W = this.box.clientWidth;
    this.tip.style.left = Math.min(Math.max(8, x + 14), W - this.tip.offsetWidth - 8) + "px";
    this.tip.style.top = Math.max(4, y - this.tip.offsetHeight - 12) + "px";
  }
}
