"""Accessibility checks for /play/percolation/: keyboard paths, what screen readers are given, contrast, reflow.

  python3 tools/test_percolation_a11y.py --static   markup, CSS colours and CSP-safe source; standard library only (CI)
  python3 tools/test_percolation_a11y.py            the above, then the page in headless Chromium and Firefox (Playwright)
  AXE_CORE_JS=/path/to/axe.min.js python3 ...       also runs axe-core (WCAG 2.2 A/AA and best-practice rules); axe is not
                                                    vendored here, so point this at any local copy

The browser part serves public/ with both CSP rules from public/_headers that match the page (/* and /play/*), so
the page must work with no inline script and no inline style. Window zoom is approximated the way WCAG's reflow
criterion defines it: 200% of a 1280 x 900 window is a 640 x 450 CSS-pixel viewport, 400% of 1280 x 1024 is 320 x 256.
"""
from html.parser import HTMLParser
from pathlib import Path
from datetime import datetime, timedelta
import functools, http.server, os, re, sys, threading, time

ROOT = Path(__file__).resolve().parents[1] / "public"
PAGE = ROOT / "play/percolation"
HEADERS = (ROOT / "_headers").read_text()
CSPS = [re.search(rf"^{re.escape(p)}\n(?:[ \t]+.+\n)*?[ \t]+Content-Security-Policy: ([^\n]+)", HEADERS, re.M).group(1) for p in ("/*", "/play/*")]
failures = []


def check(ok, what):
    if not ok: failures.append(what)
    return ok


# ---------- static: markup, colours, source ----------
def hex_rgb(h):
    h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def contrast(a, b):
    def lum(c):
        c = [x / 255 for x in c]; c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


class Markup(HTMLParser):
    def __init__(self):
        super().__init__(); self.tags = []; self.headings = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs); self.tags.append((tag, a))
        if re.fullmatch(r"h[1-6]", tag): self.headings.append(int(tag[1]))


def static_checks():
    html = (PAGE / "index.html").read_text()
    m = Markup(); m.feed(html)
    tags = m.tags; ids = {a["id"]: a for t, a in tags if "id" in a}; by_id = lambda i: ids.get(i, {})
    check(any(t == "html" and a.get("lang") == "en" for t, a in tags), "html lang is en")
    check(not [a for t, a in tags if "style" in a], "no style attributes")
    check(not [a for t, a in tags if any(k.startswith("on") for k in a)], "no inline event handlers")
    check(all(a.get("src") for t, a in tags if t == "script"), "no inline scripts")
    check("<style" not in html, "no style elements")
    check(m.headings[:1] == [1] and m.headings.count(1) == 1 and all(b <= a + 1 for a, b in zip(m.headings, m.headings[1:])),
          f"one h1 and no skipped heading levels: {m.headings}")
    check(any(t == "label" and a.get("for") == "p" for t, a in tags), "the slider has a label")
    check(by_id("p").get("aria-valuetext") == "40% of links on", "the slider has value text from the start")
    check(by_id("pout").get("aria-hidden") == "true", "the visible number is not a second live region")
    a = by_id("announce")
    check(a.get("role") == "status" and a.get("aria-live") == "polite" and "sr-only" in a.get("class", ""), "one polite status region")
    # <output> is an implicit status region unless it is hidden from screen readers.
    live = [(t, a.get("id")) for t, a in tags if a.get("aria-live", "off") != "off" or a.get("role") in ("status", "alert", "log", "marquee", "timer")
            or (t == "output" and a.get("aria-hidden") != "true")]
    check(len(live) == 1, f"exactly one live region: {live}")
    for i in ("grid", "net", "curve", "ladder"):
        check(by_id(i).get("role") == "img" and by_id(i).get("aria-label"), f"#{i} is an image with a text alternative")
    # Drawn colours against the panel surface (non-text contrast, 3:1) in both themes; the two light-theme blocks agree.
    css, site = (PAGE / "percolation.css").read_text(), (ROOT / "assets/v2/style.css").read_text()
    dark = dict(re.findall(r"--(idle|series-1|series-2):(#[0-9a-f]{6})", re.search(r"^\.perc\{([^}]*)\}", css, re.M).group(1)))
    light_blocks = re.findall(r"\.perc\{(--idle[^}]*)\}", css)
    check(len(light_blocks) == 2 and light_blocks[0] == light_blocks[1], "both light-theme palette blocks are the same")
    light = dict(re.findall(r"--(idle|series-1|series-2):(#[0-9a-f]{6})", light_blocks[0]))
    surf = {"dark": re.search(r":root\{[^}]*--surface:(#[0-9a-f]{6})", site).group(1),
            "light": re.search(r":root\[data-theme=light\]\{[^}]*--surface:(#[0-9a-f]{6})", site).group(1)}
    for theme, pal in (("dark", dark), ("light", light)):
        check(set(pal) == {"idle", "series-1", "series-2"}, f"{theme} palette parsed: {pal}")
        for name, colour in pal.items():
            cr = contrast(hex_rgb(colour), hex_rgb(surf[theme]))
            check(cr >= 3, f"{theme} --{name} {colour} on surface {surf[theme]}: {cr:.2f} < 3")
    js = (PAGE / "app.js").read_text()
    check(not re.search(r"""setAttribute\(\s*["'`]style["'`]|\.innerHTML\s*=|\beval\(|new Function""", js), "app.js sets no style attribute, no innerHTML, no eval")
    print(f"static: {len(failures)} problem(s)")


# ---------- browser ----------
HELPERS = r"""
window.__t = (() => {
  const rgba = (s) => { const m = /rgba?\(([^)]+)\)/.exec(s || ""); if (!m) return null;
    const v = m[1].split(/[\s,/]+/).filter(Boolean).map(parseFloat); return [v[0], v[1], v[2], v.length > 3 ? v[3] : 1]; };
  const over = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  const lum = (c) => { const f = (x) => { x /= 255; return x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  // Background behind an element: every ancestor's background colour, composited from the page down.
  const bgOf = (el) => { const chain = []; for (let e = el; e && e.nodeType === 1; e = e.parentElement) chain.unshift(e);
    let bg = [255, 255, 255, 1]; for (const e of chain) { const c = rgba(getComputedStyle(e).backgroundColor); if (c && c[3] > 0) bg = over(c, bg); } return bg; };
  const shown = (e) => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && cs.visibility === "visible"; };
  const tabbables = () => [...document.querySelectorAll("a[href],button,input,select,textarea,summary,[tabindex]")]
    .filter((e) => e.tabIndex >= 0 && !e.disabled && shown(e));
  const name = (e) => e === document.body || !e ? "BODY" : e.tagName + (e.id ? "#" + e.id : "") + " " + (e.textContent || "").trim().slice(0, 24);
  return {
    rgba, ratio, bgOf, tabbables, name,
    // i is -1 when focus is on the page itself or has left it for the browser's own controls.
    active: () => { const e = document.activeElement; return { i: document.hasFocus() ? tabbables().indexOf(e) : -1, name: name(e) }; },
    focusStyle: () => { const e = document.activeElement, cs = getComputedStyle(e), c = rgba(cs.outlineColor);
      return { name: name(e), style: cs.outlineStyle, width: parseFloat(cs.outlineWidth), ratio: c ? ratio(c, bgOf(e.parentElement)) : 0 }; },
    textContrast: () => { const bad = []; let n = 0;
      for (const e of document.querySelectorAll("body *")) {
        // .monogram is the site's logotype (exempt from WCAG 1.4.3) on a gradient this walk cannot see.
        if (e.closest(".sr-only,.skip,.monogram,script,style,canvas,#tip") || !shown(e)) continue;
        if (![...e.childNodes].some((c) => c.nodeType === 3 && c.textContent.trim())) continue;
        const cs = getComputedStyle(e), fg = rgba(e instanceof SVGElement ? cs.fill : cs.color), bg = bgOf(e);
        const size = parseFloat(cs.fontSize), need = size >= 24 || (+cs.fontWeight >= 700 && size >= 18.66) ? 3 : 4.5;
        const r = fg ? ratio([0, 1, 2].map((i) => fg[i] * fg[3] + bg[i] * (1 - fg[3])), bg) : 0; n++;
        if (r < need - 0.005) bad.push(name(e) + " " + r.toFixed(2));
      } return { n, bad }; },
    paletteContrast: () => { const perc = document.querySelector(".perc"), out = {};
      const probe = (v) => { const s = document.createElement("span"); s.style.color = "var(" + v + ")"; perc.appendChild(s); const c = rgba(getComputedStyle(s).color); s.remove(); return c; };
      for (const v of ["--idle", "--series-1", "--series-2"]) out[v] = ratio(probe(v), probe("--surface-1"));
      return out; },
    overflow: () => { const W = document.documentElement.clientWidth, out = [];
      for (const e of document.querySelectorAll("body *")) { const r = e.getBoundingClientRect();
        if (!r.width || e.closest("#curve-table,#ladder-table,#results-table,.sr-only,.skip")) continue;
        if (r.right > W + 1 || r.left < -1) out.push(name(e) + " " + Math.round(r.left) + ".." + Math.round(r.right)); }
      return out; },
    covered: () => { const e = document.activeElement, c = document.querySelector(".perc .controls");
      if (!e || e === document.body || c.contains(e) || getComputedStyle(c).position !== "sticky") return null;
      const r = e.getBoundingClientRect(), b = c.getBoundingClientRect();
      return r.top < b.bottom - 1 && r.bottom > b.top + 1 ? name(e) + " top " + Math.round(r.top) + " under controls ending " + Math.round(b.bottom) : null; },
    listen: () => { window.__said = []; new MutationObserver(() => { const t = document.getElementById("announce").textContent; if (t) window.__said.push(t); })
      .observe(document.getElementById("announce"), { childList: true, characterData: true, subtree: true }); },
    csp: [],
  };
})();
document.addEventListener("securitypolicyviolation", (e) => window.__t.csp.push(e.violatedDirective + " " + e.blockedURI));
"""
ALONE = "No links are on; every point is alone."
SUMMARY = re.compile(r"^(?:New random draw\. )?(\d+(?:\.\d)?)% of links on\. Grid: biggest group (\d+\.\d%) of points, "
                     r"(spans left to right|does not span yet)\. Network: biggest group (\d+\.\d%) of points\.$")


def serve():
    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
        def end_headers(self):
            for c in CSPS: self.send_header("Content-Security-Policy", c)
            super().end_headers()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}/play/percolation/"


T0 = datetime(2026, 12, 1, 12, 0)


def open_page(browser, url, errors, clock=False, **ctx):
    """A fresh context and page. With clock=True the page's timers are paused after load and only move when the test
    calls pg.clock.run_for(), so debounce checks do not depend on how fast the machine is."""
    c = browser.new_context(**ctx); c.add_init_script(HELPERS)
    pg = c.new_page()
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    if clock: pg.clock.install(time=T0)
    pg.goto(url, wait_until="networkidle")
    if clock: pg.clock.pause_at(T0 + timedelta(hours=1))
    return c, pg


def settle(pg, js, timeout=3000):
    """Wait until the expression js is true in the page, or give up so the check that follows reports what it sees.
    Polls with page.evaluate: wait_for_function compiles its predicate inside the page, which this page's CSP refuses."""
    end = time.monotonic() + timeout / 1000
    while not pg.evaluate("() => !!(" + js + ")") and time.monotonic() < end: pg.wait_for_timeout(25)


def keyboard_path(pg, engine):
    """The main interactions with the keyboard alone, in any engine."""
    t = lambda js, *a: pg.evaluate("(a) => window.__t." + js, *a) if a else pg.evaluate("() => window.__t." + js)
    # Skip link first, then straight to the slider.
    pg.keyboard.press("Tab"); check(t("active().name").startswith("A Skip to content"), f"{engine}: first Tab reaches the skip link")
    pg.keyboard.press("Enter"); pg.keyboard.press("Tab")
    check(t("active().name").startswith("INPUT#p"), f"{engine}: skip link, then Tab, lands on the slider: {t('active().name')}")
    # Slider keys, and what each step exposes.
    for key, want, text in (("ArrowRight", "0.405", "40.5% of links on"), ("ArrowLeft", "0.4", "40% of links on"),
                            ("PageUp", "0.5", "50% of links on"), ("PageDown", "0.4", "40% of links on"),
                            ("End", "1", "100% of links on"), ("Home", "0", "0% of links on")):
        pg.keyboard.press(key)
        v, vt = pg.input_value("#p"), pg.get_attribute("#p", "aria-valuetext")
        check(abs(float(v) - float(want)) < 1e-6 and vt == text, f"{engine}: {key} gives {v} / {vt!r}, expected {want} / {text!r}")
    check(pg.text_content("#pout") == "0.000" and all(pg.get_attribute(i, "aria-label").endswith(". " + ALONE) for i in ("#grid", "#net")),
          f"{engine}: with no links on, the pictures say every point is alone")
    # A burst of steps is announced once, after the slider settles, and the words match the visible readouts.
    for _ in range(4): pg.keyboard.press("PageUp")
    t("listen()")
    for _ in range(12): pg.keyboard.press("ArrowRight")
    early = pg.evaluate("window.__said.length")
    pg.clock.run_for(1600)
    said = pg.evaluate("window.__said")
    check(early == 0 and len(said) == 1, f"{engine}: 12 arrow steps gave {early} announcement(s) at once and {len(said)} after settling: {said}")
    m = SUMMARY.match(said[-1]) if said else None
    if check(m, f"{engine}: summary wording: {said}"):
        p, g, spans, n = m.groups()
        check(f'"{said[-1]}"' in (PAGE / "index.html").read_text(), f"{engine}: the accessibility note quotes this message as said: {said[-1]!r}")
        check(p == "46", f"{engine}: summary is for the settled value: {p}")
        check(g == pg.text_content("#grid-read strong"), f"{engine}: grid share {g} is the readout's")
        check(n == pg.text_content("#net-read strong"), f"{engine}: network share {n} is the readout's")
        check((spans == "spans left to right") == ("It spans" in pg.text_content("#grid-read")), f"{engine}: spanning matches the readout")
    # New random draw: Tab to it, Enter and Space each announce, even twice in a row.
    before = pg.get_attribute("#net", "aria-label")
    pg.keyboard.press("Tab"); check(t("active().name").startswith("BUTTON#redraw"), f"{engine}: Tab after the slider reaches New random draw")
    pg.keyboard.press("Enter"); pg.clock.run_for(600); pg.keyboard.press(" "); pg.clock.run_for(600)
    said = pg.evaluate("window.__said")[1:]
    check(len(said) == 2 and all(s.startswith("New random draw. 46% of links on.") for s in said), f"{engine}: each new draw is announced: {said}")
    check(pg.get_attribute("#net", "aria-label") != before, f"{engine}: a new draw changes the network's description")
    # A slider move straight after a new draw, before the message goes out, still says it was a new draw.
    pg.keyboard.press("Enter"); pg.keyboard.press("Shift+Tab"); pg.keyboard.press("ArrowRight"); pg.clock.run_for(1000)
    last = pg.evaluate("window.__said")[-1]
    check(last.startswith("New random draw. 46.5% of links on."), f"{engine}: a move right after a new draw keeps 'New random draw.': {last!r}")
    pg.keyboard.press("Tab")
    pg.keyboard.press("Tab"); check(t("active().name").startswith("SUMMARY Table view"), f"{engine}: then the table view")
    pg.keyboard.press("Enter"); check(pg.evaluate("document.querySelector('.perc details').open"), f"{engine}: Enter opens the table view")
    # Whole page: every tab stop once, in document order, and one more Tab leaves the last one (no trap).
    pg.goto(pg.url.split("#")[0], wait_until="networkidle")
    n, seen = len(t("tabbables()")), []
    for _ in range(n):
        pg.keyboard.press("Tab"); seen.append(t("active()")["i"])
    check(seen == list(range(n)), f"{engine}: Tab visits all {n} stops in order: {seen}")
    # Headless Firefox has no browser controls to move to, so it keeps focus on the last stop of any page; check leaving in Chromium.
    if engine == "chromium":
        pg.keyboard.press("Tab"); check(t("active()")["i"] != n - 1, f"{engine}: Tab after the last stop leaves it (no keyboard trap)")


STATE = """() => { const q = (s) => document.querySelector(s), row = q('#curve-table tbody').rows[Math.round(200 * q('#p').value / 10)];
  return { said: q('#announce').textContent, grid: q('#grid-read').textContent, g: q('#grid-read strong').textContent, n: q('#net-read strong').textContent,
    gridLabel: q('#grid').getAttribute('aria-label'), netLabel: q('#net').getAttribute('aria-label'), chart: q('#curve').getAttribute('aria-label'),
    row: Math.round(2000 * q('#p').value) % 100 === 0 && row ? [...row.cells].map((c) => c.textContent) : null }; }"""


def sweep_all(pg):
    """All 201 slider positions: what is spoken, the picture and chart descriptions and the table view use exactly the
    visible readouts' numbers."""
    pg.focus("#p"); pg.keyboard.press("Home"); bad = []
    for i in range(201):
        if i: pg.keyboard.press("ArrowRight")
        pg.clock.run_for(800); s = pg.evaluate(STATE)
        p = f"{100 * i / 200:.1f}".removesuffix(".0")
        want = (f"{p}% of links on. Grid: biggest group {s['g']} of points, " + ("spans left to right." if "It spans" in s["grid"] else "does not span yet.") +
                f" Network: biggest group {s['n']} of points.")
        if s["said"] != want: bad.append(f"{i}: said {s['said']!r}")
        if i == 0 and not (s["gridLabel"] == "Square grid of 40 by 40 points. " + ALONE and s["netLabel"] == "Random network of 400 points. " + ALONE): bad.append(f"0: labels {s['gridLabel']!r} / {s['netLabel']!r}")
        if i and (f" points, {s['g']} of all points." not in s["gridLabel"] or f" points, {s['n']} of all points." not in s["netLabel"]): bad.append(f"{i}: labels {s['gridLabel']!r} / {s['netLabel']!r}")
        if f": grid {s['g']}, network {s['n']}, and " not in s["chart"]: bad.append(f"{i}: chart {s['chart']!r}")
        if i % 10 == 0 and (not s["row"] or s["row"][1:3] != [s["g"], s["n"]]): bad.append(f"{i}: table row {s['row']}")
    check(not bad, f"all 201 positions agree with the readouts: {len(bad)} differ: {bad[:4]}")


def focus_and_contrast(pg, theme):
    t = lambda js: pg.evaluate("() => window.__t." + js)
    n = len(t("tabbables()")); weak = []
    for _ in range(n):
        pg.keyboard.press("Tab"); f = t("focusStyle()")
        if f["style"] == "none" or f["width"] < 2 or f["ratio"] < 3: weak.append(f)
    check(not weak, f"{theme}: visible focus outline (2px or more, 3:1 against what is behind it) on every stop: {weak}")
    tc = t("textContrast()")
    check(tc["n"] > 80 and not tc["bad"], f"{theme}: text contrast 4.5:1 (3:1 large) across {tc['n']} elements: {tc['bad']}")
    for var, r in t("paletteContrast()").items():
        check(r >= 3, f"{theme}: {var} against the panel surface {r:.2f} < 3")


def sticky_focus(browser, url, errors, engine):
    """Keyboard focus never lands underneath the sticky controls, forwards or backwards, on phone-sized screens.
    Chromium centres what it focuses; Firefox scrolls the least it can, which is where the scroll padding matters."""
    for w, h in ((375, 667), (320, 800)):
        ctx, pg = open_page(browser, url, errors, viewport={"width": w, "height": h})
        pg.click("summary"); n = len(pg.evaluate("window.__t.tabbables()")); hidden = []
        pg.focus("#p")
        for key in ["Tab"] * n + ["Shift+Tab"] * n:
            pg.keyboard.press(key); c = pg.evaluate("window.__t.covered()")
            if c: hidden.append(key + ": " + c)
        check(not hidden, f"{engine} {w} x {h}: focus partly or wholly under the sticky controls: {hidden}")
        ctx.close()


def browser_checks():
    from playwright.sync_api import sync_playwright
    server, url = serve(); errors = []
    with sync_playwright() as p:
        chromium = p.chromium.launch()
        # Keyboard paths in Chromium and, if installed, Firefox.
        ctx, pg = open_page(chromium, url, errors, clock=True, viewport={"width": 1280, "height": 900})
        keyboard_path(pg, "chromium")
        # Names and roles, from Chromium's accessibility tree.
        pg.goto(url, wait_until="networkidle")
        tree = ctx.new_cdp_session(pg).send("Accessibility.getFullAXTree")["nodes"]
        unnamed = [n["role"]["value"] for n in tree if not n.get("ignored") and any(q["name"] == "focusable" and q["value"]["value"] for q in n.get("properties", []))
                   and not (n.get("name") or {}).get("value") and n["role"]["value"] != "RootWebArea"]
        check(not unnamed, f"every focusable element has a name: {unnamed}")
        roles = {(n["role"]["value"], (n.get("name") or {}).get("value", "")) for n in tree if not n.get("ignored")}
        for role, start in (("banner", ""), ("main", ""), ("contentinfo", ""), ("navigation", "Primary"), ("slider", "Share of links switched on"),
                            ("button", "New random draw"), ("status", ""), ("image", "Square grid of 40 by 40 points"), ("image", "Random network of 400 points"),
                            ("image", "Line chart of the biggest group"), ("image", "Number line from 0.30 to 0.62"), ("region", "A grid"), ("region", "A random network")):
            check(any(r == role and nm.startswith(start) for r, nm in roles), f"accessibility tree has {role} {start!r}")
        check(pg.evaluate("document.getElementById('announce').textContent") == "", "nothing is announced on load")
        check(f'"{pg.get_attribute("#grid", "aria-label")}"' in (PAGE / "index.html").read_text(), "the accessibility note quotes the grid's description as given")
        heads = pg.evaluate("[...document.querySelectorAll('table')].map(t => [t.caption && t.caption.textContent, [...t.tHead.rows[0].cells].every(c => c.scope === 'col' && c.textContent.trim())])")
        check(len(heads) == 3 and all(c and ok for c, ok in heads), f"tables have captions and named column headers: {heads}")
        check(pg.evaluate("[...document.querySelectorAll('table tbody tr')].every(r => r.cells[0].tagName === 'TH' && r.cells[0].scope === 'row')"),
              "every table row starts with a row header")
        groups = pg.evaluate("[...document.querySelectorAll('table')].map(t => [t.tHead.rows.length, t.tBodies.length && t.tBodies[0].rows.length])")
        check(groups == [[1, 21], [1, 6], [1, 9]], f"one header row per table, data rows in the tbody: {groups}")
        # The chart's hover readout closes with Escape (content on hover, WCAG 1.4.13).
        pg.locator("#curve").scroll_into_view_if_needed(); box = pg.locator("#curve").bounding_box(); pg.mouse.move(box["x"] + box["width"] * 0.4, box["y"] + box["height"] * 0.5)
        shown = pg.evaluate("getComputedStyle(document.getElementById('tip')).display")
        pg.keyboard.press("Escape")
        check(shown == "block" and pg.evaluate("getComputedStyle(document.getElementById('tip')).display") == "none", "Escape closes the chart's hover readout")
        ctx.close()
        ctx, pg = open_page(chromium, url, errors, clock=True, viewport={"width": 1280, "height": 900}); sweep_all(pg); ctx.close()
        sticky_focus(chromium, url, errors, "chromium")
        try:
            firefox = p.firefox.launch()
        except Exception as e:  # noqa: BLE001 - report and carry on; Chromium still ran everything
            print("firefox: not run (" + str(e).splitlines()[0] + ")"); firefox = None
        if firefox:
            ctx, pg = open_page(firefox, url, errors, clock=True, viewport={"width": 1280, "height": 900}); keyboard_path(pg, "firefox"); ctx.close()
            sticky_focus(firefox, url, errors, "firefox"); firefox.close()
        # Focus outlines and contrast, both themes.
        for theme in ("dark", "light"):
            ctx, pg = open_page(chromium, url, errors, viewport={"width": 1280, "height": 900}, color_scheme=theme)
            focus_and_contrast(pg, theme); ctx.close()
        # Narrow screens and zoom: nothing cut off or sideways-scrolling; wide tables scroll by keyboard; sticky bar only when tall.
        for w, h, what in ((320, 800, "320 px phone"), (375, 667, "375 px phone"), (640, 450, "200% zoom"), (320, 256, "400% zoom"), (1280, 900, "desktop")):
            for theme in ("dark", "light"):
                ctx, pg = open_page(chromium, url, errors, viewport={"width": w, "height": h}, color_scheme=theme)
                pg.click("summary")
                settle(pg, """[...document.querySelectorAll('#curve-table,#ladder-table,#results-table')].every(w =>
                    (w.scrollWidth > w.clientWidth + 1) === (w.tabIndex === 0))""")
                check(not pg.evaluate("window.__t.overflow()"), f"{what} {theme}: content past the screen edge: {pg.evaluate('window.__t.overflow()')}")
                regions = pg.evaluate("""[...document.querySelectorAll('#curve-table,#ladder-table,#results-table')].map(w => [w.id, w.scrollWidth > w.clientWidth + 1,
                    w.tabIndex === 0 && w.getAttribute('role') === 'region' && /scrolls sideways/.test(w.getAttribute('aria-label') || '')])""")
                check(all(over == ok for _, over, ok in regions), f"{what} {theme}: exactly the tables too wide to fit are focusable named regions: {regions}")
                shown = pg.evaluate("[...document.querySelectorAll('table tbody tr')].filter(r => r.getBoundingClientRect().height > 0).length")
                check(shown == 36, f"{what} {theme}: all 36 data rows of the three tables are shown (table view open): {shown}")
                sticky = pg.evaluate("getComputedStyle(document.querySelector('.perc .controls')).position")
                check(sticky == ("sticky" if h > 500 else "static"), f"{what}: controls are {sticky}")
                if theme == "dark" and any(o for _, o, _ in regions):
                    wid = next(i for i, o, _ in regions if o)
                    pg.focus("#" + wid); pg.keyboard.press("ArrowRight"); pg.keyboard.press("ArrowRight")
                    settle(pg, f"document.getElementById('{wid}').scrollLeft > 0")
                    check(pg.evaluate(f"document.getElementById('{wid}').scrollLeft") > 0, f"{what}: arrow keys scroll #{wid}")
                ctx.close()
        # Reduced motion: nothing on the page animates, before or after use.
        ctx, pg = open_page(chromium, url, errors, viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
        pg.focus("#p"); pg.keyboard.press("PageUp"); pg.click("#redraw"); pg.keyboard.press("Tab"); pg.keyboard.press("Enter")
        check(pg.evaluate("document.getAnimations().length") == 0 and pg.evaluate("getComputedStyle(document.documentElement).scrollBehavior") == "auto",
              "reduced motion: no animations and no smooth scrolling")
        check(not pg.evaluate("window.__t.csp"), f"no CSP violations: {pg.evaluate('window.__t.csp')}")
        ctx.close()
        axe = os.environ.get("AXE_CORE_JS")
        if axe:
            src = Path(axe).read_text(); version = re.search(r"axe v([\d.]+)", src[:200]); found = []
            for w in (1280, 375, 320):
                for theme in ("dark", "light"):
                    c = chromium.new_context(viewport={"width": w, "height": 900}, color_scheme=theme, bypass_csp=True); pg = c.new_page()
                    pg.goto(url, wait_until="networkidle"); pg.click("summary"); pg.add_script_tag(content=src)
                    v = pg.evaluate("""async () => (await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice']}}))
                        .violations.map(v => v.impact + ' ' + v.id + ' ' + v.nodes.map(n => n.target.join(' ')).join(', '))""")
                    found += [f"{w} {theme}: {x}" for x in v]; c.close()
            check(not found, f"axe-core: {found}")
            print(f"axe-core {version.group(1) if version else '?'}: {len(found)} violation(s) at 1280, 375 and 320 px in both themes")
        else:
            print("axe-core: not run (set AXE_CORE_JS to a local axe.min.js)")
        chromium.close()
    server.shutdown()
    check(not errors, f"no console errors: {errors}")


if __name__ == "__main__":
    static_checks()
    if "--static" not in sys.argv:
        browser_checks()
    for f in failures: print("FAIL", f)
    print(f"percolation accessibility: {'FAILED, ' + str(len(failures)) + ' problem(s)' if failures else 'passed'}")
    sys.exit(1 if failures else 0)
