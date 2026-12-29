"""The Splatweave maker in headless Chromium, on the processor only: no graphics card is used.

Serves public/ on 127.0.0.1 with the headers public/_headers gives each path (as Netlify does), and answers the
Bunny host's runtime URL from bunny-only/ with the CORS header the Bunny edge rule adds (tools/splatweave_csp.py).

  python3 tools/test_splatweave_browser.py load
      Opening the maker, and choosing a photo, fetch no large file: no runtime, model, relay or trainer. Needs no
      network beyond 127.0.0.1.
  python3 tools/test_splatweave_browser.py flow --engine cpu|gpu --width 1280|390 --profile DIR [--shots DIR]
      The whole flow from tools/fixtures/splatweave/mug.png to a .ply: Make it, every download agreed to, the .ply
      downloaded and read back, the viewer opening it. Fails on any console error. Then the disclosures: the picture
      and the .ply's .c2pa.json are checked on the page (signed, unchanged, watermark), the watermark again after the
      picture's metadata is stripped and it is saved as JPEG and as WebP, and, when c2pa-python is importable (it
      is not a dependency; C2PA_PYTHON_PATH can point at an unpacked wheel), by the official C2PA reader. --engine cpu runs the models in
      WebAssembly; gpu in WebGPU on SwiftShader, Chrome's software graphics card (also the processor). The first run
      with a new --profile downloads the models from Hugging Face into it (677 MB); later runs reuse them.
  python3 tools/test_splatweave_browser.py stamps
      The disclosures alone, in a few seconds and with no model: the page stamps the test photo as if a model had made
      it, and a small .ply, and the same checks as at the end of flow run on them. Then crafted files (CBOR and JUMBF
      lengths past their ends, deep nesting, a PNG claiming 10 gigapixels) must be reported as unreadable without
      hanging or crashing the page, and a #remote= link with a wrong code must say so and leave the address bar.
  python3 tools/test_splatweave_browser.py pair --profile DIR [--shots DIR]
      A phone (390 px, a separate browser) opens the computer's #remote= link, pairs through the public Nostr relays,
      sends the photo, and gets the views and the .ply back; the computer runs the models on its processor.
"""
import argparse
import functools
import io
import http.server
import json
import os
import re
import struct
import sys
import zlib
import tempfile
import threading
import time
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright
from header_parity import declared, parse_headers

ROOT = Path(__file__).resolve().parents[1]
PUBLIC, BUNNY_ONLY = ROOT / "public", ROOT / "bunny-only"
BLOCKS = parse_headers((PUBLIC / "_headers").read_text())
PHOTO = ROOT / "tools/fixtures/splatweave/mug.png"
BUNNY = "https://evolvetech-dev.b-cdn.net/"
MAKER = "/play/splatweave/make/"
# Software graphics only: SwiftShader for WebGPU and WebGL, and Mesa's CPU Vulkan driver as the only Vulkan device.
FLAGS = ["--enable-unsafe-webgpu", "--use-webgpu-adapter=swiftshader", "--enable-unsafe-swiftshader", "--use-angle=swiftshader",
         "--disk-cache-size=8000000", "--no-first-run", "--disable-sync", "--disable-component-update"]
ENV = {"VK_ICD_FILENAMES": "/usr/share/vulkan/icd.d/lvp_icd.json", "VK_DRIVER_FILES": "/usr/share/vulkan/icd.d/lvp_icd.json",
       "__EGL_VENDOR_LIBRARY_FILENAMES": "/usr/share/glvnd/egl_vendor.d/50_mesa.json", "CUDA_VISIBLE_DEVICES": ""}
# Files a visit must not fetch before Make it: the runtime, models, the trainer, pairing and its relays.
HEAVY = ("b-cdn.net", "huggingface.co", "hf.co", ".onnx", ".wasm", "/ort/", "wss:", "pair.js", "qr.js", "/vendor/",
         "splatweave.js", "cutout-worker.js", "shape-worker.js", "stage-worker.js", "engine.js", "picture.js")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

    def end_headers(self):
        headers = declared(BLOCKS, self.path.split("?", 1)[0])
        for name, value in headers.items():
            self.send_header(name, value)
        if "Cache-Control" not in headers:  # the profile is kept between runs; always read the files as they are now
            self.send_header("Cache-Control", "no-store")
        super().end_headers()


def serve(port):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Quiet, directory=str(PUBLIC)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"


def bunny(route):
    """The Bunny host: bunny-only/ files, with the runtime CORS rule's header."""
    path = BUNNY_ONLY / route.request.url[len(BUNNY):].split("?")[0]
    if not path.is_file():
        return route.fulfill(status=404, body="not on Bunny")
    route.fulfill(status=200, body=path.read_bytes(), headers={"content-type": "application/wasm", "access-control-allow-origin": "*"})


def check_load(width):
    base = serve(0)
    seen, errors = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=FLAGS, env={**os.environ, **ENV})
        page = browser.new_context(viewport={"width": width, "height": 900}, is_mobile=width < 600, has_touch=width < 600).new_page()
        page.on("request", lambda r: seen.append(r.url))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        response = page.goto(base + MAKER, wait_until="networkidle")
        assert response.headers["content-security-policy"] == declared(BLOCKS, MAKER)["Content-Security-Policy"]
        page.wait_for_selector("body[data-ready]")
        page.wait_for_timeout(2000)
        before = list(seen)
        page.set_input_files("#photo", str(PHOTO))
        page.wait_for_selector("#go:not([disabled])")
        page.wait_for_timeout(2000)
        heavy = [u for u in seen if any(h in u for h in HEAVY)]
        sizes = {}
        for u in seen:
            if u.startswith(base):
                f = PUBLIC / u[len(base) + 1:].split("?")[0]
                sizes[u] = (f / "index.html" if f.is_dir() else f).stat().st_size if (f.is_file() or (f / "index.html").is_file()) else 0
        browser.close()
    total = sum(sizes.values())
    assert not heavy, f"fetched before Make it: {heavy}"
    assert not errors, errors
    assert total < 400_000, f"the page and what it loads are {total} bytes"
    print(json.dumps({"width": width, "requests": len(seen), "before_photo": len(before), "bytes": total,
                      "largest": sorted(sizes.items(), key=lambda kv: -kv[1])[:3]}))


def read_ply(data):
    end = data.index(b"end_header\n") + len(b"end_header\n")
    head = data[:end].decode("ascii")
    count = int(next(l.split()[2] for l in head.splitlines() if l.startswith("element vertex")))
    props = [l.split()[2] for l in head.splitlines() if l.startswith("property float")]
    values = struct.unpack(f"<{count * len(props)}f", data[end:end + 4 * count * len(props)])
    finite = all(v == v and abs(v) != float("inf") for v in values)
    return {"bytes": len(data), "gaussians": count, "properties": len(props), "finite": finite,
            "ai_comment": next((l for l in head.splitlines() if l.startswith("comment AI-generated")), None)}


def check_credentials(page, picture, ply, sidecar, folder):
    """The disclosures in what the maker saved: read by the page's own checker, and by the C2PA reader if present."""
    pixels = Image.open(io.BytesIO(picture)).convert("RGBA")
    flat = Image.new("RGB", pixels.size, (255, 255, 255))
    flat.paste(pixels, mask=pixels.getchannel("A"))
    files = {"made.png": picture, "made.ply": ply["bytes"], "made.c2pa.json": sidecar, "control.png": PHOTO.read_bytes()}
    for name, fmt, img, kw in (("stripped.png", "PNG", pixels, {}), ("stripped-q75.jpg", "JPEG", flat, {"quality": 75}),
                               ("stripped-q80.webp", "WEBP", flat, {"quality": 80})):
        b = io.BytesIO(); Image.frombytes(img.mode, img.size, img.tobytes()).save(b, fmt, **kw); files[name] = b.getvalue()
    for name, data in files.items():
        (folder / name).write_bytes(data)
    page.evaluate("delete document.body.dataset.checked")
    page.set_input_files("#check-file", [str(folder / n) for n in files])
    page.wait_for_selector("body[data-checked]", timeout=60000)
    got = {r["name"]: r for r in json.loads(page.get_attribute("body", "data-checked"))}
    made = got["made.png"]
    assert made["signed"] and made["bound"] and made["watermark"] and made["made"] == "created", made
    for n in ("stripped.png", "stripped-q75.jpg", "stripped-q80.webp"):
        assert got[n]["signed"] is None and got[n]["watermark"] == made["watermark"], got[n]
    assert got["control.png"]["watermark"] is None and got["control.png"]["signed"] is None, got["control.png"]
    assert got["made.ply"]["pair"] is True and got["made.ply"]["comments"] >= 8, got["made.ply"]
    assert got["made.c2pa.json"]["signed"], got["made.c2pa.json"]
    official = "skipped: c2pa-python is not importable"
    if os.environ.get("C2PA_PYTHON_PATH"):
        sys.path.insert(0, os.environ["C2PA_PYTHON_PATH"])
    try:
        import c2pa
    except ImportError:
        c2pa = None
    if c2pa:
        side = json.loads(sidecar)
        import base64
        reads = {}
        with c2pa.Reader("image/png", io.BytesIO(picture)) as r:
            reads["picture"] = json.loads(r.json())
        with c2pa.Reader("application/x-ply", io.BytesIO(ply["bytes"]), base64.b64decode(side["c2pa"]["manifest_store_base64"])) as r:
            reads["ply"] = json.loads(r.json())
        for what, j in reads.items():
            failures = {s["code"] for s in j.get("validation_results", {}).get("activeManifest", {}).get("failure", [])}
            assert failures <= {"signingCredential.untrusted"}, (what, failures)
            assert j.get("validation_state") == "Valid", (what, j.get("validation_state"))
        official = f"c2pa {c2pa.sdk_version()}: picture and .ply Valid, signer untrusted (a key made in the browser)"
    return {"page": {n: {k: v for k, v in r.items() if k != "name"} for n, r in got.items()}, "official": official}


STAMP = """async (photo) => {
  const c = await import('./credentials.js');
  const raw = Uint8Array.from(atob(photo), (ch) => ch.charCodeAt(0));
  const bitmap = await createImageBitmap(new Blob([raw], { type: 'image/png' }));
  const canvas = new OffscreenCanvas(bitmap.width, bitmap.height), ctx = canvas.getContext('2d');
  ctx.drawImage(bitmap, 0, 0);
  const pic = await c.stampPng(ctx.getImageData(0, 0, bitmap.width, bitmap.height), c.disclosure({ made: 'created', what: 'a test', models: ['none'], title: 'test-ai-generated.png' }));
  const ply = await c.stampPly(new TextEncoder().encode('ply\\nformat binary_little_endian 1.0\\nelement vertex 0\\nproperty float x\\nend_header\\n'),
    c.disclosure({ made: 'created', what: 'a test', models: ['none'], title: 'test-ai-generated.ply' }));
  const b64 = (bytes) => { let s = ''; for (const b of bytes) s += String.fromCharCode(b); return btoa(s); };
  return { png: b64(new Uint8Array(await pic.blob.arrayBuffer())), ply: b64(ply.ply), sidecar: ply.sidecar };
}"""


def crafted_files():
    """Small PNGs built to break a careless reader: {name: bytes}."""
    tail = bytes([0x00, 0x11, 0x00, 0x10, 0x80, 0x00, 0x00, 0xAA, 0x00, 0x38, 0x9B, 0x71])
    box = lambda t, payload: struct.pack(">I", 8 + len(payload)) + t + payload
    sup = lambda four, label, *kids: box(b"jumb", box(b"jumd", four + tail + b"\x03" + label + b"\x00") + b"".join(kids))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))

    def png(store, width=1, height=1):
        idat = zlib.compress(b"\x00\x00\x00\x00\xff") if width * height == 1 else b""
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
                + chunk(b"caBX", store) + chunk(b"IDAT", idat) + chunk(b"IEND", b""))

    def store(claim):
        return sup(b"c2pa", b"c2pa", sup(b"c2ma", b"urn:c2pa:x", sup(b"c2as", b"c2pa.assertions"),
                                         sup(b"c2cl", b"c2pa.claim.v2", box(b"cbor", claim)),
                                         sup(b"c2cs", b"c2pa.signature", box(b"cbor", b"\xa0"))))
    return {
        "crafted-array-length.png": png(store(b"\x9a\xff\xff\xff\xff")),            # an array of 4 billion items in 5 bytes
        "crafted-map-length.png": png(store(b"\xbb" + b"\xff" * 8)),
        "crafted-nesting.png": png(store(b"\x81" * 5000 + b"\x00")),
        "crafted-text-length.png": png(store(b"\x7a\x7f\xff\xff\xff")),
        "crafted-box-length.png": png(b"\x7f\xff\xff\xffjumb" + b"\x00" * 40),
        "crafted-size.png": png(store(b"\xa0"), 100000, 100000),
    }


def check_stamps():
    import base64
    base = serve(0)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base + MAKER, wait_until="load")
        page.wait_for_selector("body[data-ready]")
        r = page.evaluate(STAMP, base64.b64encode(PHOTO.read_bytes()).decode())
        with tempfile.TemporaryDirectory() as folder:
            result = check_credentials(page, base64.b64decode(r["png"]), {"bytes": base64.b64decode(r["ply"])}, r["sidecar"].encode(), Path(folder))
            crafted = crafted_files()
            for name, data in crafted.items():
                (Path(folder) / name).write_bytes(data)
            page.evaluate("delete document.body.dataset.checked")
            t0 = time.time()
            page.set_input_files("#check-file", [str(Path(folder) / n) for n in crafted])
            page.wait_for_selector("body[data-checked]", timeout=20000)
            got = {x["name"]: x for x in json.loads(page.get_attribute("body", "data-checked"))}
            assert set(got) == set(crafted), got
            assert all(not x["signed"] and not x["watermark"] for x in got.values()), got
            assert page.evaluate("1 + 1") == 2
            result["crafted"] = {"files": len(crafted), "largest_bytes": max(map(len, crafted.values())), "seconds": round(time.time() - t0, 2)}
        wrong = browser.new_page()
        wrong.on("pageerror", lambda e: errors.append(str(e)))
        wrong.goto(base + MAKER + "#remote=ABCD-EFGH", wait_until="load")
        wrong.wait_for_selector("body[data-paired=bad-code]", timeout=10000)
        assert wrong.evaluate("location.hash") == "", "the code stayed in the address bar"
        result["wrong_code"] = wrong.inner_text("#remote-status")
        browser.close()
    assert not errors, errors
    print(json.dumps(result, indent=1))


def shot(page, path, selector=None):
    if selector:
        page.locator(selector).scroll_into_view_if_needed()
        page.wait_for_timeout(300)
    page.screenshot(path=str(path), type="jpeg", quality=82)


def check_flow(engine, width, profile, shots, port, timeout):
    base = serve(port)  # a fixed port: the browser keeps downloaded models per origin
    errors, adapter = [], None
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(profile), headless=True, args=FLAGS, env={**os.environ, **ENV},
                                                   viewport={"width": width, "height": 900 if width > 600 else 844},
                                                   is_mobile=width < 600, has_touch=width < 600, accept_downloads=True)
        ctx.route(BUNNY + "**", bunny)
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base + MAKER, wait_until="load")
        page.wait_for_selector("body[data-ready]")
        adapter = page.evaluate("async () => { const a = navigator.gpu && await navigator.gpu.requestAdapter(); return a ? [a.info.vendor, a.info.architecture, a.info.description].join(' ') : null; }")
        if adapter and "nvidia" in adapter.lower():
            raise SystemExit(f"a hardware graphics card was offered ({adapter}); stopping")
        if engine == "cpu":
            page.select_option("#backend", "cpu")
        elif page.get_attribute("body", "data-backend") != "gpu":
            raise SystemExit("no WebGPU here, so --engine gpu cannot run")
        tag = f"{engine}-{width}"
        if shots: shot(page, shots / f"maker-{tag}-1-start.jpg")
        page.set_input_files("#photo", str(PHOTO))
        page.click("#go")
        t0 = time.time()
        while time.time() - t0 < timeout:
            state = page.get_attribute("body", "data-run") or ""
            if state and state != "running":
                break
            if page.is_visible("#agree"):
                page.click("#agree")
            page.wait_for_timeout(1000)
        elapsed = time.time() - t0
        state = page.get_attribute("body", "data-run")
        times = json.loads(page.get_attribute("body", "data-times") or "{}")
        statuses = {k: page.inner_text(f"#status-{k}") for k in ("picture", "cutout", "views", "cameras", "fit")}
        if state != "done":
            if shots: shot(page, shots / f"maker-{tag}-failed.jpg")
            raise SystemExit(json.dumps({"state": state, "statuses": statuses, "errors": errors}, indent=1))
        page.wait_for_function("document.querySelectorAll('#out-views img').length === 32 && document.querySelectorAll('#out-fit img').length === 8"
                               " && document.querySelectorAll('#out-cutout img').length === 1", timeout=60000)
        if shots:
            shot(page, shots / f"maker-{tag}-2-views.jpg", "#st-views")
            shot(page, shots / f"maker-{tag}-3-result.jpg", "#fit-actions")
        saved = {}
        for button in ("#save-ply", "#save-credentials", "#save-fit-png"):
            with page.expect_download() as dl:
                page.click(button)
            saved[button] = (Path(dl.value.path()).read_bytes(), dl.value.suggested_filename)
        data, name = saved["#save-ply"]
        ply = read_ply(data)
        assert ply["gaussians"] == 4000 and ply["finite"] and ply["ai_comment"], ply
        assert name.endswith("-ai-generated.ply"), name
        assert saved["#save-credentials"][1] == name.replace(".ply", ".c2pa.json"), saved["#save-credentials"][1]
        assert saved["#save-fit-png"][1].endswith("-ai-generated.png"), saved["#save-fit-png"][1]
        with tempfile.TemporaryDirectory() as folder:
            credentials = check_credentials(page, saved["#save-fit-png"][0], {**ply, "bytes": data}, saved["#save-credentials"][0], Path(folder))
        if shots: shot(page, shots / f"maker-{tag}-5-check.jpg", "#check")
        page.goto(base + "/play/splatweave/viewer/#made", wait_until="load")
        page.wait_for_selector("html[data-sw-count]", timeout=60000)
        page.wait_for_timeout(1500)
        count = page.get_attribute("html", "data-sw-count")
        if shots: shot(page, shots / f"maker-{tag}-4-viewer.jpg", "#stage")
        ctx.close()
    assert count == "4000", count
    assert not errors, errors
    print(json.dumps({"engine": engine, "width": width, "adapter": adapter, "seconds": round(elapsed, 1), "times": times,
                      "ply": {**ply, "name": name}, "statuses": statuses, "credentials": credentials}, indent=1))


def check_pair(profile, shots, port, timeout):
    """A phone (390 px, its own browser) uses the computer (the profile with the models) over the public relays."""
    base = serve(port)
    errors = []
    with sync_playwright() as p:
        host = p.chromium.launch_persistent_context(str(profile), headless=True, args=FLAGS, env={**os.environ, **ENV},
                                                    viewport={"width": 1280, "height": 900}, accept_downloads=True)
        host.route(BUNNY + "**", bunny)
        phone_browser = p.chromium.launch(args=["--no-first-run"])
        phone = phone_browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, accept_downloads=True)
        hp, pp = host.new_page(), phone.new_page()
        for who, page in (("computer", hp), ("phone", pp)):
            page.on("console", lambda m, who=who: errors.append(f"{who}: {m.text}") if m.type == "error" else None)
            page.on("pageerror", lambda e, who=who: errors.append(f"{who}: {e}"))
        hp.goto(base + MAKER, wait_until="load")
        hp.wait_for_selector("body[data-ready]")
        hp.select_option("#backend", "cpu")
        hp.click("#pair-start")
        hp.wait_for_selector("#pair-info:not([hidden])")
        first = hp.input_value("#pair-link")
        hp.click("#pair-stop")
        hp.click("#pair-start")
        hp.wait_for_selector("#pair-info:not([hidden])")
        link = hp.input_value("#pair-link")
        assert link != first, "the same code was shown twice"
        assert hp.evaluate("Object.keys(localStorage).filter((k) => k.includes('code'))") == []
        assert link.startswith(base + MAKER + "#remote="), link
        pp.goto(link, wait_until="load")
        assert pp.evaluate("location.hash") == "", "the code stayed in the phone's address bar"
        pp.wait_for_selector("body[data-paired=remote]", timeout=90000)
        hp.wait_for_selector("body[data-paired=host]", timeout=30000)
        if shots:
            shot(hp, shots / "pair-computer-1280.jpg", "#pair")
            shot(pp, shots / "pair-phone-390-1-connected.jpg")
        pp.set_input_files("#photo", str(PHOTO))
        pp.click("#go")
        t0 = time.time()
        while time.time() - t0 < timeout:
            state = pp.get_attribute("body", "data-run") or ""
            if state and state not in ("running",):
                break
            for page in (pp, hp):
                if page.is_visible("#agree"):
                    page.click("#agree")
            pp.wait_for_timeout(1000)
        elapsed = time.time() - t0
        state = pp.get_attribute("body", "data-run")
        statuses = {k: pp.inner_text(f"#status-{k}") for k in ("picture", "cutout", "views", "cameras", "fit")}
        if state != "done":
            if shots: shot(pp, shots / "pair-phone-390-failed.jpg")
            raise SystemExit(json.dumps({"state": state, "statuses": statuses, "errors": errors}, indent=1))
        pp.wait_for_selector("#save-ply", timeout=60000)
        if shots:
            shot(pp, shots / "pair-phone-390-2-views.jpg", "#st-views")
            shot(pp, shots / "pair-phone-390-3-result.jpg", "#fit-actions")
        with pp.expect_download() as dl:
            pp.click("#save-ply")
        ply = read_ply(Path(dl.value.path()).read_bytes())
        assert ply["gaussians"] == 4000 and ply["finite"] and ply["ai_comment"], ply
        pp.wait_for_function("document.querySelectorAll('#out-views img').length === 32", timeout=60000)
        assert pp.is_visible("#save-credentials") and pp.is_visible("#save-fit-png")
        host.close(); phone_browser.close()
    # A public relay that is down shows up as Chrome's own console error; the pairing uses the others. Count, not fail.
    relay_down = [e for e in errors if re.search(r"WebSocket connection to 'wss://[a-z0-9.]+/' failed", e)]
    errors = [e for e in errors if e not in relay_down]
    assert not errors, errors
    print(json.dumps({"pair": "done", "seconds": round(elapsed, 1), "ply": ply, "statuses": statuses,
                      "relay_connection_errors": len(relay_down)}, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("check", choices=["load", "stamps", "flow", "pair"])
    ap.add_argument("--engine", choices=["cpu", "gpu"], default="cpu")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--profile", type=Path, help="browser profile to keep the downloaded models in (flow)")
    ap.add_argument("--shots", type=Path, help="folder for JPEG screenshots (flow)")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--timeout", type=float, default=1800)
    a = ap.parse_args()
    if a.check == "load":
        for width in (1280, 390):
            check_load(width)
        return
    if a.check == "stamps":
        return check_stamps()
    if not a.profile:
        ap.error(f"{a.check} needs --profile")
    if a.shots: a.shots.mkdir(parents=True, exist_ok=True)
    if a.check == "pair":
        check_pair(a.profile, a.shots, a.port, a.timeout)
    else:
        check_flow(a.engine, a.width, a.profile, a.shots, a.port, a.timeout)


if __name__ == "__main__":
    main()
