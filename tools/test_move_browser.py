"""Browser check of the one-time data move (public/move/) between two real origins, under the headers in public/_headers.

Two local HTTPS servers stand in for www (the old address) and the app host; a third plays a stranger. A real Evolve
Drive created in the browser at the old address is moved, then unlocked with its passphrase at the new one. Opening
the move page reads no stored value; moving the same data again is confirmed, not refused; data changed after a move
is reported and never forwarded past, and a second, different copy is refused with the way on; data changed during a
move removes the new copy so a retry works; Evolve Health's database layout moves with its indexes; other apps' data
stays behind; a stranger cannot feed the receiving page; and once live, the old address forwards only a browser with
nothing to move or with data unchanged since its move.
Needs Playwright's Chromium and openssl. Run: python3 tools/test_move_browser.py
"""
import functools
import http.server
import json
import re
import ssl
import subprocess
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright
from header_parity import declared, parse_headers

ROOT = Path(__file__).resolve().parents[1] / "public"
BLOCKS = parse_headers((ROOT / "_headers").read_text())
TYPES = {".mjs": "text/javascript", ".js": "text/javascript", ".wasm": "application/wasm", ".json": "application/json"}
PASS = "correct horse battery staple 1221"


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, **TYPES}

    def log_message(self, *args):
        pass

    def end_headers(self):
        for name, value in declared(BLOCKS, urlsplit(self.path).path).items():
            if name != "Strict-Transport-Security":  # Not on a test origin the browser would then remember.
                self.send_header(name, value)
        super().end_headers()

    def do_GET(self):
        if urlsplit(self.path).path == "/move/lib/config.mjs":
            body = self.server.config().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()


def serve(context, config):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(ROOT)))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    server.config = config
    server.handle_error = lambda request, address: None  # the browser drops connections when it closes
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


SEED_DRIVE_LIKE = """async () => {
  const open = (name, upgrade) => new Promise((ok, no) => { const r = indexedDB.open(name, 1); r.onupgradeneeded = () => upgrade(r.result); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
  const put = (db, store, value, key) => new Promise((ok, no) => { const tx = db.transaction(store, 'readwrite'); tx.objectStore(store).put(value, key); tx.oncomplete = ok; tx.onerror = () => no(tx.error); });
  const other = await open('other-tool', (db) => db.createObjectStore('kv'));
  await put(other, 'kv', 'not Drive', 'x'); other.close();
  localStorage.setItem('fairground.session', 'stays');
  localStorage.setItem('evolve-grid.formula-bar', JSON.stringify({ open: true, h: 3 }));
}"""

SEED_HEALTH = """async () => {
  const open = (name, upgrade) => new Promise((ok, no) => { const r = indexedDB.open(name, 1); r.onupgradeneeded = () => upgrade(r.result); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
  const db = await open('evolve-health', (d) => {
    d.createObjectStore('accounts', { keyPath: 'acct' });
    d.createObjectStore('ops', { keyPath: ['space', 'id'] }).createIndex('space', 'space');
    d.createObjectStore('blobs', { keyPath: ['space', 'hash'] }).createIndex('space', 'space');
    d.createObjectStore('meta', { keyPath: 'k' });
  });
  const tx = db.transaction(['accounts', 'ops', 'blobs', 'meta'], 'readwrite');
  tx.objectStore('accounts').put({ acct: 'a1', sealed: new Uint8Array([9, 8, 7]), created: new Date(1700000000000) });
  for (let i = 0; i < 50; i++) tx.objectStore('ops').put({ space: i % 2 ? 's1' : 's2', id: `op${i}`, body: new Uint8Array(64).fill(i) });
  tx.objectStore('blobs').put({ space: 's1', hash: 'h1', data: new Uint8Array(300000).fill(5) });
  tx.objectStore('meta').put({ k: 'nodes', v: ['https://node.example'] });
  await new Promise((ok) => { tx.oncomplete = ok; });
  db.close();
  const relay = await open('evolve-health-relay', (d) => d.createObjectStore('kv'));
  const t2 = relay.transaction('kv', 'readwrite');
  t2.objectStore('kv').put(JSON.stringify({ hello: 1 }), 'acct/a1'); t2.objectStore('kv').put(new Uint8Array([1, 2]), 'blob/x');
  await new Promise((ok) => { t2.oncomplete = ok; });
  relay.close();
}"""

# Counts reads of stored values on each page, so a test can show the move page opens without reading any.
COUNT_READS = """(() => { let n = 0;
  for (const m of ['get', 'getAll', 'getAllKeys', 'openCursor', 'openKeyCursor']) {
    const f = IDBObjectStore.prototype[m];
    IDBObjectStore.prototype[m] = function (...args) { n++; return f.apply(this, args); };
  }
  Object.defineProperty(window, '__reads', { get: () => n });
})()"""

DIGEST = """async (app) => { const m = await import('/move/lib/move.mjs'); const s = await m.snapshot(app); return { ...(await m.digest(s)), counts: m.counts(s) }; }"""
DATABASES = "async () => (await indexedDB.databases()).map((d) => d.name).sort()"
ADD_HEALTH_RECORD = """() => new Promise((ok, no) => { const r = indexedDB.open('evolve-health');
  r.onsuccess = () => { const tx = r.result.transaction('meta', 'readwrite'); tx.objectStore('meta').put({ k: 'later', v: 1 });
    tx.oncomplete = () => { r.result.close(); ok(); }; tx.onerror = () => no(tx.error); }; })"""


def health_counts(page):
    return page.evaluate("async () => (await import('/move/lib/move.mjs')).present('evolve-health')")


def move(page, app, accept=True):
    """Press Move on the old address, then Receive in the window it opens; returns the window."""
    with page.expect_popup() as opened:
        page.get_by_role("button", name=re.compile("^(Move my data|Move again|Try again)$")).click()
    popup = opened.value
    if accept:
        popup.get_by_role("button", name="Receive").click()
    return popup


def main():
    folder = Path(tempfile.mkdtemp())
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost",
                    "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1", "-keyout", str(folder / "key.pem"),
                    "-out", str(folder / "cert.pem")], check=True, capture_output=True)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(folder / "cert.pem", folder / "key.pem")
    state = {"stage": "ready"}
    servers = {}

    def config():
        hosts = [{"host": f"localhost:{servers['new'].server_port}", "app": app, "kind": "static", "path": f"/play/{app}/",
                  "stage": state["stage"]} for app in ("evolve-drive", "evolve-health")]
        site = "https://127.0.0.1:%d" % servers["old"].server_port
        return f"export const SITE = {json.dumps(site)};\nexport const APP_HOSTS = {json.dumps(hosts)};\n"

    for name in ("old", "new", "stranger"):
        servers[name] = serve(tls, config)
    old, new = f"https://127.0.0.1:{servers['old'].server_port}", f"https://localhost:{servers['new'].server_port}"
    stranger = f"https://127.0.0.1:{servers['stranger'].server_port}"
    problems = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        # Service workers cannot load over the self-signed test certificate, and the move does not use them.
        context = browser.new_context(ignore_https_errors=True, service_workers="block")
        context.add_init_script(COUNT_READS)
        context.on("page", lambda page: page.on("console", lambda m: problems.append(f"{page.url}: {m.text}") if m.type == "error" else None))
        page = context.new_page()

        # 1. A real Evolve Drive, kept in this browser at the old address.
        page.goto(old + "/play/evolve-drive/")
        page.click("#btn-start-local")
        page.fill("#pass", PASS)
        page.click("#btn-create-local")
        page.check("#kit-saved")
        page.click("#btn-kit-continue")
        expect(page.locator("#btn-new")).to_be_visible(timeout=30000)
        page.evaluate(SEED_DRIVE_LIKE)
        before = page.evaluate(DIGEST, "evolve-drive")
        assert before["counts"]["databases"] == 1 and before["counts"]["settings"] >= 5, before

        # 2. Move it. The old address shows what it holds, the new one asks before receiving, both check the copy.
        page.goto(old + "/move/evolve-drive/")
        expect(page.locator("[data-status]")).to_contain_text("This browser has Evolve Drive data at the old address")
        assert page.evaluate("window.__reads") == 0  # counted, not read, until the person presses Move
        popup = move(page, "evolve-drive")
        expect(page.locator("[data-status]")).to_contain_text("Moved and checked", timeout=30000)
        expect(popup.locator("[data-status]")).to_contain_text("Done.")
        after = popup.evaluate(DIGEST, "evolve-drive")
        assert after["hex"] == before["hex"] and after["counts"] == before["counts"], (before, after)
        assert popup.evaluate("localStorage.getItem('fairground.session')") is None
        assert "other-tool" not in popup.evaluate(DATABASES), popup.evaluate(DATABASES)
        assert page.evaluate(DIGEST, "evolve-drive")["hex"] == before["hex"]  # the old copy is untouched
        marker = json.loads(page.evaluate("localStorage.getItem('evolve-move:evolve-drive')"))
        assert marker["to"] == new and marker["digest"] == before["hex"], marker

        # 2b. Moving the same data again (as when the first answer was lost) is confirmed, and changes nothing.
        popup.close()
        page.reload()
        expect(page.locator("[data-status]")).to_contain_text("unchanged since")
        popup = move(page, "evolve-drive")
        expect(page.locator("[data-status]")).to_contain_text("Moved and checked", timeout=30000)
        expect(popup.locator("[data-status]")).to_contain_text("Done.")
        assert popup.evaluate(DIGEST, "evolve-drive")["hex"] == before["hex"]

        # 3. The real app opens the moved drive at the new address with the same passphrase.
        popup.goto(new + "/play/evolve-drive/")
        expect(popup.locator("#btn-unlock")).to_be_visible(timeout=30000)
        popup.fill("#pass", PASS)
        popup.click("#btn-unlock")
        expect(popup.locator("#btn-new")).to_be_visible(timeout=30000)
        popup.close()

        # 4. Data saved at the old address after the move is reported. Moving it again is refused, with the way on,
        #    because the new address already holds a different copy; nothing changes at either address.
        page.evaluate("localStorage.setItem('evd.zoom', '1.37')")
        changed = page.evaluate(DIGEST, "evolve-drive")
        page.reload()
        expect(page.locator("[data-status]")).to_contain_text("has changed since then")
        probe = context.new_page()  # the new address, on a page that does not run the app
        probe.goto(new + "/move/evolve-drive/receive/")
        held = probe.evaluate(DIGEST, "evolve-drive")["hex"]
        popup = move(page, "evolve-drive")
        expect(page.locator("[data-status]")).to_contain_text("already has different Evolve Drive data", timeout=30000)
        expect(page.locator("[data-status]")).to_contain_text("site settings")
        assert probe.evaluate(DIGEST, "evolve-drive")["hex"] == held
        assert page.evaluate(DIGEST, "evolve-drive")["hex"] == changed["hex"]
        probe.close()
        assert json.loads(page.evaluate("localStorage.getItem('evolve-move:evolve-drive')"))["digest"] == before["hex"]
        popup.close()

        # 5. Evolve Health's layout (array key paths, indexes, out-of-line keys, a 300 kB record) moves exactly.
        page.goto(old + "/move/evolve-health/")
        page.evaluate(SEED_HEALTH)
        page.reload()
        assert health_counts(page) == {"settings": 0, "databases": 2, "records": 55}
        # If the old address changes while the copy is made, the new copy is removed again and a retry starts clean.
        popup = move(page, "evolve-health", accept=False)
        expect(popup.get_by_role("button", name="Receive")).to_be_visible(timeout=30000)
        page.evaluate(ADD_HEALTH_RECORD)
        popup.get_by_role("button", name="Receive").click()
        expect(page.locator("[data-status]")).to_contain_text("changed while it was being moved", timeout=30000)
        expect(popup.locator("[data-status]")).to_contain_text("removed again")
        assert not [n for n in popup.evaluate(DATABASES) if n.startswith("evolve-health")], popup.evaluate(DATABASES)
        assert page.evaluate("localStorage.getItem('evolve-move:evolve-health')") is None
        popup.close()
        health = page.evaluate(DIGEST, "evolve-health")
        assert health["counts"] == {"settings": 0, "databases": 2, "records": 56}, health
        popup = move(page, "evolve-health")
        expect(page.locator("[data-status]")).to_contain_text("Moved and checked", timeout=30000)
        assert popup.evaluate(DIGEST, "evolve-health")["hex"] == health["hex"]
        indexes = popup.evaluate("""() => new Promise((ok) => { const r = indexedDB.open('evolve-health');
          r.onsuccess = () => { const s = r.result.transaction('ops').objectStore('ops'); ok([s.keyPath, [...s.indexNames]]); r.result.close(); }; })""")
        assert indexes == [["space", "id"], ["space"]], indexes
        popup.close()

        # 6. A stranger that opens the receiving page cannot make it accept anything.
        bad = context.new_page()
        bad.goto(stranger + "/move/evolve-health/")
        with bad.expect_popup() as opened:
            bad.evaluate(f"window.__w = window.open({json.dumps(new + '/move/evolve-health/receive/')})")
        victim = opened.value
        expect(victim.locator("[data-status]")).to_contain_text("Connecting")
        bad.evaluate("""() => window.__w.postMessage({ protocol: 'evolve-move/1', step: 'data', app: 'evolve-health',
          snapshot: { localStorage: [], databases: [] }, digest: 'x' }, '*')""")
        victim.wait_for_timeout(500)
        expect(victim.get_by_role("button", name="Receive")).to_have_count(0)
        victim.close()
        bad.close()

        # 7. Opened directly, the receiving page only explains; the old address explains when nothing has moved yet.
        lone = context.new_page()
        lone.goto(new + "/move/evolve-drive/receive/")
        expect(lone.locator("[data-status]")).to_contain_text("Open this page with the Move my data button")
        state["stage"] = "off"
        lone.goto(old + "/move/evolve-drive/")
        expect(lone.locator("[data-status]")).to_contain_text("has not moved yet")
        unmoved_context = browser.new_context(ignore_https_errors=True)
        unmoved_context.add_init_script(COUNT_READS)
        unmoved = unmoved_context.new_page()
        unmoved.goto(old + "/move/evolve-drive/")
        unmoved.evaluate("localStorage.setItem('evd.mode', 'local')")

        # 8. Once live, a browser with nothing to move goes straight on, keeping the link's fragment.
        state["stage"] = "live"
        fresh = browser.new_context(ignore_https_errors=True).new_page()
        fresh.goto(old + "/move/evolve-drive/#file=abc")
        fresh.wait_for_url(new + "/play/evolve-drive/#file=abc")
        # ...and so does one whose data is unchanged since its move (Health here)...
        lone.goto(old + "/move/evolve-health/#x")
        lone.wait_for_url(new + "/play/evolve-health/#x")
        # ...but not one whose data changed after its move (Drive here), nor one that has never moved, which is shown
        # the move page without any stored value being read.
        lone.goto(old + "/move/evolve-drive/#x")
        expect(lone.locator("[data-status]")).to_contain_text("has changed since then")
        assert lone.url == old + "/move/evolve-drive/#x"
        unmoved.reload()
        expect(unmoved.locator("[data-status]")).to_contain_text("This browser has Evolve Drive data at the old address")
        assert unmoved.evaluate("window.__reads") == 0
        browser.close()

    noise = [p for p in problems if "favicon" not in p]
    assert not noise, noise  # CSP or Trusted Types violations show up here
    print("Data move: real Drive moved and unlocked at the new origin; no reads before Move; same data confirmed again; "
          "changed data reported and refused with the way on; change during a move undone and retried; Health layout "
          "exact; other data stays; stranger ignored; live forwarding only when nothing would be left behind.")


if __name__ == "__main__":
    main()
