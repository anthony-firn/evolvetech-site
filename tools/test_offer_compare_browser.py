"""Browser check for the offer comparator under the CSP from public/_headers (the /play/* policy and the page's own both apply).
Serves public/ locally. Run: python3 tools/test_offer_compare_browser.py"""
import functools, http.server, re, threading
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1] / "public"
HEADERS = (ROOT / "_headers").read_text()
CSPS = [re.search(rf"^{re.escape(p)}\n\s+Content-Security-Policy: ([^\n]+)", HEADERS, re.M).group(1) for p in ("/play/*", "/play/offer-compare/*")]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def end_headers(self):
        for c in CSPS: self.send_header("Content-Security-Policy", c)
        super().end_headers()


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    errors, outside = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(); page = browser.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type in ("error", "warning") else None)
        page.on("request", lambda r: outside.append(r.url) if not r.url.startswith(origin) else None)
        page.goto(origin + "/play/offer-compare/", wait_until="networkidle")
        assert page.locator(".offer").count() == 3
        expect(page.locator("#cpi-note")).to_contain_text("Last 10 years of US CPI-U")
        cpi = float(page.input_value("#cpi")); assert 2 < cpi < 5, cpi
        assert "ahead of" in page.locator("#decides").inner_text(), page.locator("#decides").inner_text()
        assert page.locator("#res-body tr").count() >= 6 and page.locator("#res-be li").count() == 2
        # Plain Texas offer: $100,000 base, nothing else, 0% inflation -> year one is $79,180 (hand-checked in test_offer_compare.mjs).
        page.click("#presets button >> nth=1")
        page.fill("#cpi", "0")
        for k, v in {"base": "100000", "bonusPct": "0", "premium": "0", "contribPct": "0", "matchRate": "0", "commute": "0", "stipend": "0"}.items():
            page.fill(f"#o0-{k}", v)
        page.select_option("#o0-live", "TX"); page.select_option("#o0-work", "TX")
        page.fill("#o0-raise", "0")
        expect(page.locator("#res-body tr").nth(1).locator("td").first).to_have_text("$79,180")
        # Equity fields appear only when there is equity; stage sets the chance.
        page.select_option("#o0-kind", "options"); assert page.locator("#o0-strike").is_visible()
        page.select_option("#o0-stage", "seed"); assert page.input_value("#o0-chance") == "20"
        page.select_option("#o0-kind", "none"); assert not page.locator("#o0-strike").is_visible()
        # Names are text, never markup.
        page.fill("#offer-0 input.name", "<img src=x onerror=window.__pwned=1>")
        assert page.evaluate("window.__pwned") is None and page.locator("#res-head img").count() == 0
        # Add and remove offers.
        page.click("#add"); assert page.locator(".offer").count() == 3
        page.click("#add"); assert page.locator(".offer").count() == 4 and page.locator("#add").is_hidden()
        page.click("#offer-3 button.chip"); assert page.locator(".offer").count() == 3
        # Remember on this device, then reload.
        page.check("#remember"); page.fill("#o1-base", "123456")
        page.reload(wait_until="networkidle")
        assert page.input_value("#o1-base") == "123456" and page.is_checked("#remember")
        page.click("#forget"); assert page.evaluate("localStorage.length") == 0
        # Bad saved data falls back to the example.
        page.evaluate("localStorage.setItem('evolvetech.offercompare.v1','{\"offers\":[1,{\"base\":\"x\",\"kind\":\"zzz\"}]}')")
        page.reload(wait_until="networkidle")
        assert page.locator(".offer").count() == 2 and page.input_value("#o1-base") == "150000"
        # Storage blocked: still works.
        ctx = browser.new_context(); pg = ctx.new_page()
        pg.add_init_script("Object.defineProperty(window,'localStorage',{get(){throw new Error('blocked')}})")
        pg.goto(origin + "/play/offer-compare/", wait_until="networkidle")
        assert pg.locator(".offer").count() == 3 and "ahead of" in pg.locator("#decides").inner_text()
        # Narrow screens with every year-by-year table open: no clipped columns, each table scrolls inside its own wrapper.
        for width in (360, 375):
            pg.set_viewport_size({"width": width, "height": 800})
            for d in pg.locator("#detail details").all(): d.evaluate("e => e.open = true")
            assert pg.evaluate("document.documentElement.scrollWidth") <= width + 2
            for t in pg.locator("#detail table").all():
                info = t.evaluate("t => { const w = t.parentElement; return [w.className, getComputedStyle(w).overflowX, w.clientWidth, t.scrollWidth, t.getBoundingClientRect().right <= w.getBoundingClientRect().right + 1 || w.scrollWidth >= t.scrollWidth] }")
                assert info[0] == "table-wrap" and info[1] in ("auto", "scroll") and info[2] <= width and info[4], info
            wrap = pg.locator("#detail .table-wrap").first
            assert wrap.evaluate("w => { w.scrollLeft = w.scrollWidth; return w.scrollLeft + w.clientWidth >= w.scrollWidth - 1 }")
        # The answer is near the top: the summary starts above the offer inputs.
        assert pg.evaluate("document.getElementById('summary').compareDocumentPosition(document.getElementById('offers')) & Node.DOCUMENT_POSITION_FOLLOWING")
        assert pg.evaluate("document.getElementById('decides').closest('[aria-live]').id") == "decides"
        assert pg.evaluate("document.getElementById('results').closest('[aria-live]')") is None
        # Out-of-range inflation is clamped, never NaN.
        pg.set_viewport_size({"width": 1200, "height": 900})
        pg.fill("#cpi", "-100")
        assert "NaN" not in pg.locator("#results").inner_text() and "Infinity" not in pg.locator("#results").inner_text()
        pg.fill("#cpi", "900")
        assert "NaN" not in pg.locator("#results").inner_text() and "Infinity" not in pg.locator("#results").inner_text()
        # California SDI shows up in the year table; Texas has none.
        pg.select_option("#o0-work", "CA"); pg.select_option("#o0-live", "CA")
        assert "State payroll programs" in pg.locator("#detail").text_content()
        browser.close()
    server.shutdown()
    errors = [e for e in errors if "blocked" not in e]
    assert not errors, errors
    assert not outside, outside
    print("offer-compare browser test passed")


if __name__ == "__main__":
    main()
