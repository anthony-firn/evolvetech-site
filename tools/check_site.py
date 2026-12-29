"""Check static-site links, basic search metadata and source-repository links, with only the Python standard library."""
from html.parser import HTMLParser
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

import build_legal
import third_party

ROOT = Path(__file__).resolve().parents[1] / "public"
# Full-screen engine canvases and app shells render their headings at runtime.
GAME_PAGES = {"play/emberwake/index.html", "play/pulse-pop/index.html", "play/fairground/index.html", "play/evolve-inbox/index.html"}
errors = []

class Page(HTMLParser):
    def __init__(self, path):
        super().__init__(); self.path = path; self.title = False; self.description = False; self.canonical = False; self.h1 = 0
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.title |= tag == "title"
        self.description |= tag == "meta" and a.get("name") == "description" and bool(a.get("content"))
        self.canonical |= tag == "link" and a.get("rel") == "canonical" and a.get("href", "").startswith("https://www.evolvetech.dev/")
        self.h1 += tag == "h1"
        for key in ("href", "src"):
            href = a.get(key, ""); url = urlsplit(href)
            if not href or url.scheme or href.startswith("#"): continue
            path = ROOT / url.path.lstrip("/") if url.path.startswith("/") else self.path.parent / url.path
            if not path.is_file() and not (path / "index.html").is_file(): errors.append(f"{self.path}: broken {href}")

for path in ROOT.rglob("*.html"):
    page = Page(path); page.feed(path.read_text())
    if not page.title or (page.h1 != 1 and path.relative_to(ROOT).as_posix() not in GAME_PAGES): errors.append(f"{path}: needs a title and exactly one h1")
    if path.name != "404.html" and not (page.description and page.canonical): errors.append(f"{path}: missing search metadata")
# Source links go to the public mirror (shell.SOURCE); the deploying repository's URL must not come back.
OLD_SOURCE = re.compile(r"github\.com[/:]anthony-firn/evolvetech\.dev(?![\w-])", re.I)
BINARY = {".br", ".ico", ".jpg", ".mp4", ".pck", ".pdf", ".png", ".tgz", ".ttf", ".wasm", ".webm", ".webp", ".woff2", ".zip"}
for path in ROOT.rglob("*"):
    if path.is_file() and path.suffix.lower() not in BINARY and OLD_SOURCE.search(path.read_text(errors="replace")):
        errors.append(f"{path}: links the deploying repository; use https://github.com/anthony-firn/evolvetech-site")
for loc in ET.parse(ROOT / "sitemap.xml").findall(".//{*}loc"):
    path = ROOT / urlsplit(loc.text).path.lstrip("/")
    if not path.is_file() and not (path / "index.html").is_file(): errors.append(f"Sitemap target missing: {loc.text}")
# Splatweave publishes its tools, never what its private research runs made: any file in public/ whose SHA-256 is in
# tools/splatweave_private.sha256 fails, and so does any file under play/splatweave/ or assets/media/splatweave-* that
# is not code, a BUILD.json or a license notice at a path tools/third_party.py writes, and is not listed, with the same
# SHA-256 and its source, in tools/splatweave_media.json. Pages with a "TODO(before deploy)" left in them fail too.
TOOLS = ROOT.parent / "tools"
private = {line.strip() for line in (TOOLS / "splatweave_private.sha256").read_text().splitlines() if line.strip() and not line.startswith("#")}
listed = json.loads((TOOLS / "splatweave_media.json").read_text())
notice_paths = set(third_party.notices())
for path in ROOT.rglob("*"):
    if not path.is_file(): continue
    rel, digest = path.relative_to(ROOT).as_posix(), hashlib.sha256(path.read_bytes()).hexdigest()
    if digest in private: errors.append(f"{path}: an output of a private Splatweave run; it is never deployed")
    elif rel.startswith(("play/splatweave/", "assets/media/splatweave-")) and path.suffix not in {".html", ".css", ".js", ".wasm"} \
            and path.name != "BUILD.json" and rel not in notice_paths \
            and (listed.get(rel) or {}).get("sha256") != digest: errors.append(f"{path}: not code, and not listed with this SHA-256 and its source in tools/splatweave_media.json")
for path in ROOT.rglob("*.html"):
    if "TODO(before deploy)" in path.read_text(errors="replace"): errors.append(f"{path}: has a TODO(before deploy)")
# bunny-only/ holds large page files that only Bunny serves (tools/deploy.py); the same path must not also be in public/.
for path in (ROOT.parent / "bunny-only").rglob("*"):
    if path.is_file() and (ROOT / path.relative_to(ROOT.parent / "bunny-only")).exists(): errors.append(f"{path}: also in public/, so Netlify would serve it")
# A symlink would make a deploy upload whatever it points to on the deploying machine (a key file, /proc/self/environ).
for top in (ROOT, ROOT.parent / "bunny-only"):
    for folder, dirs, files in os.walk(top):
        errors += [f"{Path(folder) / name}: is a symlink; commit the file itself" for name in dirs + files if os.path.islink(os.path.join(folder, name))]
# /projects/ is hand-written: the counts in its lede ("Two write-ups ..., and seven projects") must match the cards
# under its "Production write-ups" and "Projects" headings.
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()
work = (ROOT / "projects/index.html").read_text()
cards = {group: len(re.findall(r'<a class="exp[ "]', body)) for group, body in
         re.findall(r'<h2 id="group-(\w+)">.*?<div class="experiments">(.*?)</div>', work, re.S)}
lede = re.search(r'<p class="lede">(\w+) write-ups[^<]*?, and (\w+) projects\b', work)
said = [NUMBERS.index(w.lower()) if w.lower() in NUMBERS else w for w in lede.groups()] if lede else None
if said != [cards.get("production"), cards.get("projects")]:
    errors.append(f"projects/index.html: the lede says {said} (write-ups, projects); the page lists "
                  f"{[cards.get('production'), cards.get('projects')]}")
# Titles the site writes end " - Anthony Firn" (the home page starts with "Anthony Firn - "; the notice pages from
# build_legal.py end " - EvolveTech"), and og:title and twitter:title repeat the title. A page that a demo's own
# build writes keeps the project's title: one under a /play/ app whose BUILD.json names a GitHub repository, unless
# the site supplies that page from demos/<app>/.
NOTICES = {f"{slug}/index.html" for slug in build_legal.PAGES}
for path in sorted(ROOT.rglob("*.html")):
    rel = path.relative_to(ROOT).as_posix()
    app, _, inside = rel.removeprefix("play/").partition("/") if rel.startswith("play/") else ("", "", "")
    build = ROOT / "play" / app / "BUILD.json"
    if app and build.is_file() and json.loads(build.read_text()).get("source", "").startswith("https://github.com/") \
            and not (ROOT.parent / "demos" / app / inside).is_file():
        continue
    text = path.read_text(errors="replace")
    title = (re.search(r"<title>(.*?)</title>", text, re.S) or [None, ""])[1]
    start, end = ("Anthony Firn - ", "") if rel == "index.html" else ("", " - EvolveTech") if rel in NOTICES else ("", " - Anthony Firn")
    if not (title.startswith(start) and title.endswith(end)) or re.search("[|\u00b7\u2013\u2014]", title):
        errors.append(f"{rel}: title {title!r} should read '{start}...{end}', without a |, middle dot or long dash")
    for tag in re.findall(r'<meta (?:property="og:title"|name="twitter:title") content="([^"]*)"', text):
        if tag != title: errors.append(f"{rel}: og/twitter title {tag!r} differs from the title {title!r}")
if errors: raise SystemExit("\n".join(errors))
print("Static pages, local links, sitemap, search metadata and source links passed.")
