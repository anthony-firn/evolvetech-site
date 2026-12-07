"""Browser check for the take-home check page: local-folder scan, GitHub path against a mocked API, and no HTML injection.
Serves public/ locally with every header public/_headers gives each path, the way Netlify serves them (for each header,
the last matching block wins: /play/take-home-check/* overrides the /* and /play/* policies; header_parity.declared models
it). So the GitHub path runs under the policy the site really sends. Run: python3 tools/test_take_home_check_browser.py"""
import functools, http.server, json, tempfile, threading
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from header_parity import declared, parse_headers

ROOT = Path(__file__).resolve().parents[1] / "public"
FIX = Path(__file__).resolve().parent / "fixtures" / "take-home"
BLOCKS = parse_headers((ROOT / "_headers").read_text())
CSP = declared(BLOCKS, "/play/take-home-check/")["Content-Security-Policy"]
assert "connect-src 'self' https://api.github.com https://raw.githubusercontent.com;" in CSP, CSP


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def end_headers(self):
        for name, value in declared(BLOCKS, self.path.split("?", 1)[0]).items(): self.send_header(name, value)
        super().end_headers()


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/play/take-home-check/"
    errors, outside = [], []
    with tempfile.TemporaryDirectory() as tmp:
        evil = Path(tmp) / "evil-repo"; (evil / ".vscode").mkdir(parents=True)
        # Inert text that would execute if the page ever rendered repo content as HTML.
        (evil / ".vscode" / "tasks.json").write_text('{"tasks":[{"command":"<img src=x onerror=window.__pwned=1>","runOptions":{"runOn":"folderOpen"}}]}')
        (evil / "package.json").write_text('{"scripts":{"postinstall":"<script>window.__pwned=1</script>"}}')
        with sync_playwright() as p:
            browser = p.chromium.launch(); page = browser.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "status of 403" not in m.text and "status of 422" not in m.text else None)
            page.on("request", lambda r: outside.append(r.url) if not r.url.startswith(base[:base.index("/play")]) and not r.url.startswith("data:") else None)
            response = page.goto(base, wait_until="networkidle")
            assert response.headers["content-security-policy"] == CSP and response.headers["referrer-policy"] == "no-referrer", response.headers
            assert page.locator("#rules li").count() >= 29 and page.locator("#source-list a").count() >= 4
            # Local folder
            page.locator("#folder").set_input_files(str(FIX / "malicious"))
            page.wait_for_selector("#results:not([hidden])")
            text = page.locator("#results").inner_text()
            assert "things to look at" in text and ".vscode/tasks.json:4" in text and "Read 12 of 12 files" in text, text[:400]
            assert page.locator("details.rule").count() >= 10
            assert page.locator("details.rule .sev.high").count() >= 5, "malicious fixture shows high findings"
            for title in ("disguised", "setup.exe"):
                assert title in text.lower(), title
            assert page.locator("#verdict").get_attribute("data-level") == "high"
            page.locator("#folder").set_input_files(str(FIX / "clean"))
            expect(page.locator("#verdict")).to_have_attribute("data-level", "none")
            assert "rules matched in the 5 files read" in page.locator("#verdict").inner_text()
            expect(page.locator("#status")).to_contain_text("Nothing was uploaded")
            # Hostile content stays text
            page.locator("#folder").set_input_files(str(evil))
            expect(page.locator("#verdict")).to_have_attribute("data-level", "high")
            assert page.evaluate("window.__pwned") is None
            assert page.locator("#findings img, #findings script").count() == 0
            assert "<img src=x" in page.locator("#findings").inner_text()
            # GitHub path against a mocked API
            seen, mode = [], {"tree": "bad"}
            SHA = "a" * 40
            def gh(route):
                url = route.request.url; seen.append(url)
                hdr = {"access-control-allow-origin": "*", "content-type": "application/json", "x-ratelimit-remaining": "55"}
                if url.endswith("/repos/o/r"): route.fulfill(headers=hdr, body=json.dumps({"default_branch": "main"}))
                elif "/git/matching-refs/heads/" in url: route.fulfill(headers=hdr, body=json.dumps([{"ref": "refs/heads/assignment"}]))
                elif "/git/matching-refs/tags/" in url: route.fulfill(headers=hdr, body=json.dumps([{"ref": "refs/tags/assignment/v2"}]))
                elif "/commits/" in url:
                    ref = url.rsplit("/commits/", 1)[1]
                    if ref == "nope": route.fulfill(status=422, headers=hdr, body="{}")
                    else: route.fulfill(headers=hdr, body=json.dumps({"sha": SHA}))
                elif "/git/trees/" in url:
                    assert SHA in url, url
                    if mode["tree"] == "bad":
                        tree = [{"path": ".vscode/tasks.json", "type": "blob", "size": 90}, {"path": "package.json", "type": "blob", "size": 60},
                                {"path": "run.exe", "type": "blob", "size": 5}, {"path": "src/a.js", "type": "blob", "size": 5}, {"path": "src/b.js", "type": "blob", "size": 5}]
                    else:
                        tree = [{"path": f"p{i}/tailwind.config.js", "type": "blob", "size": 10} for i in range(45)]
                    route.fulfill(headers=hdr, body=json.dumps({"truncated": False, "tree": tree}))
                elif url.endswith("/.vscode/tasks.json"): route.fulfill(headers={"access-control-allow-origin": "*"}, body='{"tasks":[{"runOptions":{"\\u0072unOn":"folderOpen"}}]}')
                elif url.endswith("/package.json"): route.fulfill(headers={"access-control-allow-origin": "*"}, body='{"name":"x"}')
                elif url.endswith("/tailwind.config.js"): route.fulfill(headers={"access-control-allow-origin": "*"}, body='module.exports = {}')
                else: route.fulfill(status=404, headers={"access-control-allow-origin": "*"}, body="")
            page.route("https://api.github.com/**", gh); page.route("https://raw.githubusercontent.com/**", gh)
            page.fill("#gh-url", "https://github.com/o/r"); page.click("#gh-go")
            expect(page.locator("#status")).to_contain_text("Done.")
            out = page.locator("#results").inner_text()
            assert "VS Code task that runs when you open the folder" in out and "run.exe" in out, out[:300]
            assert "Scanned o/r at main (commit aaaaaaa). Read 2 of 5 files" in out, out[:400]
            assert any(f"/{SHA}/package.json" in u for u in seen), "raw fetches are pinned to the commit"
            # A branch link scans that branch, with ?tab and a slash-free ref
            seen.clear()
            page.fill("#gh-url", "https://github.com/o/r/tree/dev/?tab=readme-ov-file#readme"); page.click("#gh-go")
            expect(page.locator("#status")).to_contain_text("Done.")
            assert "Scanned o/r at dev" in page.locator("#results").inner_text()
            assert any(u.endswith("/commits/dev") for u in seen) and not any(u.endswith("/repos/o/r") for u in seen)
            # A tag whose name starts like a branch: the longer (tag) name wins, the rest is a sub-folder
            seen.clear()
            page.fill("#gh-url", "https://github.com/o/r/tree/assignment/v2/lib"); page.click("#gh-go")
            expect(page.locator("#status")).to_contain_text("Done.")
            assert "Scanned o/r at assignment/v2" in page.locator("#results").inner_text()
            assert any(u.endswith("/commits/assignment/v2") for u in seen)
            # Missing ref: error shown and the previous result is gone
            page.fill("#gh-url", "https://github.com/o/r/tree/nope"); page.click("#gh-go")
            expect(page.locator("#status")).to_contain_text("no branch, tag or commit called nope")
            assert page.locator("#results").is_hidden() and page.locator("#verdict").inner_text() == ""
            # Many files over the budget: never a plain "nothing found"
            mode["tree"] = "clean"
            page.fill("#gh-url", "https://github.com/o/r"); page.click("#gh-go")
            expect(page.locator("#status")).to_contain_text("Done.")
            expect(page.locator("#verdict")).to_have_attribute("data-level", "partial")
            v = page.locator("#verdict").inner_text()
            assert v.startswith("Sample only: read 40 of 45 files; Incomplete. None of the"), v[:200]
            assert "Incomplete: 5 files or scripts were not fully read (listed below)" in v, v
            assert "file budget reached" in page.locator("#skipped").inner_text()
            # Bad hosts are refused before any request
            seen.clear(); page.fill("#gh-url", "https://github.com.evil.example/o/r"); page.click("#gh-go")
            expect(page.locator("#status")).to_contain_text("github.com"); assert not seen
            # Rate limit message
            page.unroute("https://api.github.com/**")
            page.route("https://api.github.com/**", lambda r: r.fulfill(status=403, headers={"access-control-allow-origin": "*", "x-ratelimit-reset": "1900000000"}, body="{}"))
            page.fill("#gh-url", "https://github.com/o/r"); page.click("#gh-go")
            expect(page.locator("#status")).to_contain_text("60 requests")
            assert page.locator("#results").is_hidden()
            browser.close()
    server.shutdown()
    assert not errors, errors
    assert all(u.startswith(("https://api.github.com/", "https://raw.githubusercontent.com/")) for u in outside), outside
    assert len(outside) <= 80
    print("take-home-check browser test passed")


if __name__ == "__main__":
    main()
