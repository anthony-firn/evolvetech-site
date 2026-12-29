// Line chart with a hover and touch crosshair; shared by the inflation lab and the rent-or-buy planner.
const NS = "http://www.w3.org/2000/svg";
const mk = (name, attrs, parent) => {
  const e = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  parent.append(e);
  return e;
};

/**
 * box: container. series: [{label, values (null = no data), cls}], drawn in order so the last is on top.
 * o: {ariaLabel, lo, hi, yTicks: [v], yFormat(v), xTicks: [[i, text]], tipTitle(i), tipRows(i) -> [[value, label]],
 *     endLabel(series, value)?, ref?: {y, label}, marker?: i, height?, left?, right?}
 */
export function lineChart(box, series, o) {
  const W = Math.max(280, box.clientWidth), H = o.height || 200;
  const m = { l: o.left ?? 44, r: o.right ?? 92, t: 10, b: 24 };
  box.replaceChildren();
  const svg = mk("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": o.ariaLabel }, box);
  const n = Math.max(...series.map((s) => s.values.length)) - 1;
  const X = (i) => m.l + (i / (n || 1)) * (W - m.l - m.r);
  const Y = (v) => H - m.b - ((v - o.lo) / (o.hi - o.lo || 1)) * (H - m.t - m.b);
  for (const v of o.yTicks) {
    mk("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v), class: "gridline" }, svg);
    mk("text", { x: m.l - 6, y: Y(v) + 4, "text-anchor": "end", class: "tick" }, svg).textContent = o.yFormat(v);
  }
  for (const [i, text] of o.xTicks) mk("text", { x: X(i), y: H - 6, "text-anchor": "middle", class: "tick" }, svg).textContent = text;
  if (o.ref) {
    mk("line", { x1: m.l, x2: W - m.r, y1: Y(o.ref.y), y2: Y(o.ref.y), class: "ref" }, svg);
    mk("text", { x: W - m.r + 6, y: Y(o.ref.y) + 4, class: "ref-label" }, svg).textContent = o.ref.label;
  }
  if (o.marker != null) mk("line", { x1: X(o.marker), x2: X(o.marker), y1: m.t, y2: H - m.b, class: "marker" }, svg);
  const labels = [];
  for (const s of series) {
    let d = "", pen = false;
    s.values.forEach((v, i) => {
      if (v == null) { pen = false; return; }
      d += `${pen ? "L" : "M"}${X(i).toFixed(1)},${Y(v).toFixed(1)}`;
      pen = true;
    });
    mk("path", { d, class: s.cls }, svg);
    const last = s.values.findLastIndex((v) => v != null);
    if (o.endLabel && last >= 0) labels.push({ s, i: last, y: Y(s.values[last]) });
  }
  labels.sort((a, b) => a.y - b.y);                    // keep end labels at least 13px apart and above the x axis
  labels.forEach((l, j) => { if (j && l.y - labels[j - 1].y < 13) l.y = labels[j - 1].y + 13; });
  for (let j = labels.length - 1; j >= 0; j--) {
    const floor = j === labels.length - 1 ? H - m.b - 4 : labels[j + 1].y - 13;
    if (labels[j].y > floor) labels[j].y = floor;
  }
  for (const l of labels) {
    mk("text", { x: X(l.i) + 6, y: l.y + 4, class: "end-label" }, svg).textContent = o.endLabel(l.s, l.s.values[l.i]);
  }
  const cross = mk("line", { y1: m.t, y2: H - m.b, class: "cross", visibility: "hidden" }, svg);
  const tip = document.createElement("div");
  tip.className = "tip"; tip.hidden = true; box.append(tip);
  svg.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect(), x = ((e.clientX - r.left) / r.width) * W;
    const i = Math.max(0, Math.min(n, Math.round(((x - m.l) / (W - m.l - m.r)) * n)));
    cross.setAttribute("x1", X(i)); cross.setAttribute("x2", X(i)); cross.setAttribute("visibility", "visible");
    tip.replaceChildren();
    const t = document.createElement("strong"); t.textContent = o.tipTitle(i); tip.append(t);
    for (const [value, label] of o.tipRows(i)) {
      const row = document.createElement("div"), b = document.createElement("b");
      b.textContent = value; row.append(b, " " + label); tip.append(row);
    }
    tip.hidden = false;
    tip.style.left = Math.min(Math.max(4, (X(i) / W) * r.width + 12), r.width - tip.offsetWidth - 4) + "px";
    tip.style.top = "4px";
  });
  svg.addEventListener("pointerleave", () => { cross.setAttribute("visibility", "hidden"); tip.hidden = true; });
}
