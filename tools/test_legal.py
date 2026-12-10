"""Check publication coverage and claims without touching real data or payment flows."""
import hashlib
import json
from pathlib import Path
import re
import unittest
from build_legal import APP_PAGES, PORTFOLIO, builds

ROOT = Path(__file__).resolve().parents[1]/'public'
NAV_RE = re.compile(r'<nav class="evolve-legal-nav"[^>]*>(.*?)</nav>')
APP_LINKS = ['/privacy/', '/terms/', '/report/', '/security/']
SITE_LINKS = ['/site-privacy/']
EXCLUDED = ('play/evolve-hosting/example/', 'play/evolve-llm/preview/')

def is_portfolio(rel):
    return rel.startswith(PORTFOLIO) and not rel.startswith(APP_PAGES)

def footer_links(page):
    navs = NAV_RE.findall(page)
    return [re.findall(r'href="([^"]+)"', nav) for nav in navs]

class Notices(unittest.TestCase):
    def test_notice_routes_and_no_false_security_claims(self):
        for route in ('legal','privacy','terms','report','security','site-privacy'):
            page = (ROOT/route/'index.html').read_text()
            self.assertIn('<h1>', page)
            self.assertIn('anthony@evolvetech.dev' if route in ('privacy','terms','report','site-privacy') else 'EvolveTech', page)
        for path in ('projects/evolve-health/index.html','projects/fairground/index.html'):
            page=(ROOT/path).read_text()
            self.assertNotIn("the creator's account are",page)
            self.assertNotIn('nothing for them to buy, subpoena or mine',page)

    def test_site_privacy_note_matches_the_portfolio(self):
        note = (ROOT/'site-privacy/index.html').read_text()
        main = note.split('<main', 1)[1].split('</main>', 1)[0]
        for word in ('wallet', 'USDC', 'Algorand', 'adult', 'DMCA', 'donation'):
            self.assertNotIn(word, main)
        self.assertIn('href="/legal/"', main)  # the full app notices stay one click away
        for required in ('Anthony Firn in California', 'Do Not Track', "don't sell or share",
                         'copies on my own computer', 'legal or security reason'):
            self.assertIn(required, main)
        self.assertRegex(main, r'<p>Updated [A-Z][a-z]+ \d{1,2}, \d{4}\.</p>$')  # "the date below"
        self.assertIn('href="/site-privacy/"', (ROOT/'legal/index.html').read_text())
        # "No cookies, nothing loaded from elsewhere": the site-wide CSP allows only this origin...
        headers = (ROOT/'_headers').read_text()
        site_csp = re.search(r'^/\*\n(?:[ \t]+.*\n)*?[ \t]+Content-Security-Policy: ([^\n]+)', headers, re.M).group(1)
        self.assertIn("default-src 'self'", site_csp)
        self.assertNotRegex(site_csp, r'https?:|\*')
        # ...and any outside host a portfolio page's own policy allows is named in the note.
        scoped = 0
        for block in headers.strip().split('\n\n'):
            path, _, rules = block.partition('\n')
            csp = re.search(r'Content-Security-Policy: ([^\n]+)', rules)
            if csp and is_portfolio(path.strip().lstrip('/')):
                scoped += 1
                self.assertNotRegex(csp.group(1), r"(?:^|[ ;])(?:\*|https?:|wss?:)(?:[ ;]|$)", path)
                for host in re.findall(r'https://([^\s;]+)', csp.group(1)):
                    self.assertIn(host, main, path)
        self.assertEqual(scoped, 1)  # the Take-home check's GitHub connections
        scripts = [*(ROOT/'assets/v2').glob('*.js'), *(ROOT/'play/take-home-check').glob('*.*js')]
        for script in scripts:
            self.assertNotIn('document.cookie', script.read_text(), script.name)

    def test_status_builds_match_the_apps(self):
        self.assertEqual(json.loads((ROOT/'status/builds.json').read_text()), builds())  # rerun build_legal.py after a demo sync

    def test_footer_kinds(self):
        """Portfolio pages link one short site note; Fairground and the apps keep every notice."""
        for page in ROOT.rglob('*.html'):
            rel=page.relative_to(ROOT).as_posix()
            text=page.read_text()
            if rel.startswith(EXCLUDED):
                self.assertNotIn('class="evolve-legal-nav"',text)
                continue
            if '</body>' not in text or '</head>' not in text:
                continue
            links=footer_links(text)
            self.assertEqual(len(links),1,rel)
            self.assertEqual(links[0],SITE_LINKS if is_portfolio(rel) else APP_LINKS,rel)
        for rel in ('index.html','resume/index.html','projects/index.html','projects/campaign-data/index.html',
                    'projects/site-delivery/index.html','developers/index.html','play/take-home-check/index.html'):
            self.assertEqual(footer_links((ROOT/rel).read_text()),[SITE_LINKS],rel)
        for rel in ('play/fairground/index.html','projects/fairground/index.html','wallet-setup/index.html',
                    'play/evolve-health/index.html','privacy/index.html','terms/index.html','report/index.html'):
            self.assertEqual(footer_links((ROOT/rel).read_text()),[APP_LINKS],rel)

    def test_navigation_on_public_entrypoints_preserves_signed_examples_and_sandbox(self):
        for page in ROOT.rglob('index.html'):
            rel=page.relative_to(ROOT).as_posix()
            if rel.startswith(EXCLUDED):
                self.assertNotIn('class="evolve-legal-nav"',page.read_text())
                continue
            self.assertIn('class="evolve-legal-nav"',page.read_text(),rel)
        build=json.loads((ROOT/'play/fairground/BUILD.json').read_text())
        self.assertEqual(build['files_sha256']['index.html'],hashlib.sha256((ROOT/'play/fairground/index.html').read_bytes()).hexdigest())

if __name__=='__main__': unittest.main()
