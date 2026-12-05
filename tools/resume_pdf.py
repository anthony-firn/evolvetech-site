"""Print the résumé PDF from /resume/, then check that text extractors read it like the page.

  python3 tools/resume_pdf.py           # print public/resume/anthony-firn-resume.pdf, then check it
  python3 tools/resume_pdf.py --check   # check the PDF without printing

Printing needs Python Playwright with Chromium (see tools/test_home.py); checking needs poppler-utils, and also uses
MuPDF (mutool) and pdfminer.six when installed. The check fails unless the PDF is one page, has no Type 3 fonts, and
every extractor returns each piece of résumé text whole and in page order: bullets after their own job, headings as
words, no joined words or line-end hyphens.
"""
import argparse
import functools
import http.server
import importlib.util
import re
import shutil
import subprocess
import sys
import threading
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "public/resume/index.html"
PDF = ROOT / "public/resume/anthony-firn-resume.pdf"


class Texts(HTMLParser):
    """Each text node inside <main>, in document order, apart from the screen-only Download PDF link."""
    def __init__(self):
        super().__init__(); self.inside = False; self.skip = False; self.texts = []
    def handle_starttag(self, tag, attrs):
        self.inside |= tag == "main"
        self.skip |= "cv-pdf" in (dict(attrs).get("class") or "").split()
    def handle_endtag(self, tag):
        self.inside &= tag != "main"
        self.skip &= tag != "a"
    def handle_data(self, data):
        if self.inside and not self.skip and data.split(): self.texts.append(" ".join(data.split()))


def print_pdf():
    from playwright.sync_api import sync_playwright
    handler = functools.partial(type("Quiet", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *_: None}),
                                directory=str(ROOT / "public"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(color_scheme="light")  # the site's light palette, as published
            page.emulate_media(media="print")
            page.goto(f"http://127.0.0.1:{server.server_port}/resume/", wait_until="networkidle")
            page.evaluate("Promise.all([...document.fonts].map(f => f.load())).then(() => document.fonts.ready)")
            page.pdf(path=str(PDF), prefer_css_page_size=True, print_background=True, tagged=True)
            browser.close()
    finally:
        server.shutdown(); server.server_close()


def run(*command):
    return subprocess.run([str(part) for part in command], check=True, capture_output=True, text=True).stdout


def check():
    errors = []
    if not re.search(r"^Pages:\s+1$", run("pdfinfo", PDF), re.M): errors.append("not one page")
    type3 = [line.split()[0] for line in run("pdffonts", PDF).splitlines()[2:] if "Type 3" in line]
    if type3: errors.append(f"Type 3 fonts: {', '.join(type3)}")
    extractors = {"pdftotext": ["pdftotext", PDF, "-"], "pdftotext -raw": ["pdftotext", "-raw", PDF, "-"],
                  "pdftotext -layout": ["pdftotext", "-layout", PDF, "-"]}
    if shutil.which("mutool"): extractors["mutool"] = ["mutool", "draw", "-q", "-F", "txt", "-o", "-", PDF]
    if importlib.util.find_spec("pdfminer"):
        extractors["pdfminer"] = [sys.executable, "-I", "-c", "import sys; from pdfminer.high_level import extract_text; "
                                  "print(extract_text(sys.argv[1]))", PDF]
    parser = Texts(); parser.feed(PAGE.read_text())
    for name, command in extractors.items():
        # Headings print in capitals, so compare without case; line breaks and runs of spaces count as one space.
        text, at = " ".join(run(*command).split()).casefold(), 0
        for piece in parser.texts:
            found = text.find(piece.casefold(), at)
            if found < 0:
                errors.append(f"{name}: missing or out of order: {piece[:70]!r}"); break
            at = found + len(piece)
    print(f"Checked with {', '.join(extractors)}.")
    if errors: raise SystemExit("\n".join(errors))
    print(f"{PDF.relative_to(ROOT)}: one page, no Type 3 fonts, all {len(parser.texts)} pieces of text in order.")


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--check", action="store_true", help="check the PDF without printing it")
    if not args.parse_args().check:
        print_pdf()
    check()
