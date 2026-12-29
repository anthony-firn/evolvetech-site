"""Check publication coverage and claims without touching real data or payment flows."""
import hashlib
import json
from pathlib import Path
import re
import unittest
from build_legal import APP_PAGES, MISSING_NOTICES, NOTICE_NAMES, OWN_NOTICE_LINK, PORTFOLIO, builds, licence_files
import third_party

ROOT = Path(__file__).resolve().parents[1]/'public'
NAV_RE = re.compile(r'<nav class="evolve-legal-nav"[^>]*>(.*?)</nav>')
APP_LINKS = ['/privacy/', '/terms/', '/report/', '/security/']
SITE_LINKS = ['/site-privacy/']
EXCLUDED = ('play/evolve-hosting/example/', 'play/evolve-llm/preview/')


def ships_compiled_code(folder):
    """True if a /play/ folder serves WebAssembly or minified/bundled JavaScript (a *.min.* or *.bundle.* file, or one
    with a line over 10,000 characters, which hand-written code here never has)."""
    for f in folder.rglob('*'):
        if f.suffix == '.wasm':
            return True
        if f.suffix in ('.js', '.mjs') and ('.min.' in f.name or '.bundle.' in f.name
                                            or max(map(len, f.read_text(errors='replace').splitlines()), default=0) > 10_000):
            return True
    return False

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

class ThirdPartyLicenses(unittest.TestCase):
    def test_every_license_file_is_on_the_index_and_its_app_links_there(self):
        index = (ROOT/'legal/third-party/index.html').read_text()
        linked = set(re.findall(r'href="/(play/[^"#]+)"', index))
        listed = licence_files()
        self.assertEqual(linked, {f for _, files in listed for f in files}, 'rerun python3 tools/build_legal.py')
        notices = {f.relative_to(ROOT).as_posix() for f in (ROOT/'play').rglob('*') if f.name in NOTICE_NAMES}
        self.assertLessEqual({f for f in notices if not f.startswith(EXCLUDED)}, linked)
        self.assertLessEqual({'play/evolve-health/NOTICE.txt', 'play/evolve-llm/browser-fonts/LIBERATION-OFL.txt'}, linked)
        self.assertIn("'../symmetry-forge/pyodide/", (ROOT/'play/proof/py-worker.js').read_text())  # build_legal.SHARED_NOTICES
        for p, _ in listed:
            self.assertIn(f'<h2 id="{p["id"]}">', index)
            if p.get('demo'):  # the app bar's Licenses link, unless the app links its own notice
                page = (ROOT/p['demo'].strip('/')/'index.html').read_text()
                bar = f'href="/legal/third-party/#{p["id"]}">Licenses</a>' in page
                self.assertNotEqual(bar, bool(OWN_NOTICE_LINK.search(page)), p['id'])
        self.assertEqual('are still being added.' in index, bool(MISSING_NOTICES))  # until every app has its notice
        for route in ('legal', 'terms'):
            self.assertIn('href="/legal/third-party/"', (ROOT/route/'index.html').read_text(), route)

    def test_apps_shipping_compiled_code_have_notices(self):
        shipping = {d.name for top in (ROOT, ROOT.parent/'bunny-only') for d in (top/'play').iterdir()
                    if d.is_dir() and ships_compiled_code(d)}
        noticed = {d.name for d in (ROOT/'play').iterdir() if d.is_dir() and any(f.name in NOTICE_NAMES for f in d.rglob('*'))}
        self.assertEqual(sorted(shipping - noticed), sorted(MISSING_NOTICES), 'add the notice, or remove a stale MISSING_NOTICES entry')
        self.assertIn('symmetry-forge', shipping & noticed)  # the check itself still sees Pyodide's NOTICE.txt


    def test_notices_are_unchanged_upstream_texts_for_the_build_served(self):
        data, folder = third_party.DATA, third_party.TEXTS
        self.assertEqual({f.relative_to(folder).as_posix() for f in folder.rglob('*') if f.is_file()},
                         {t['file'] for t in data['texts'].values()})
        for key, t in data['texts'].items():
            self.assertEqual(hashlib.sha256((folder/t['file']).read_bytes()).hexdigest(), t['sha256'], key)
            self.assertRegex(t['source'], r'^https://(registry\.npmjs\.org|static\.crates\.io|raw\.githubusercontent\.com|www\.gnu\.org)/', key)
            self.assertTrue(t['title'].isascii(), key)
            if t['source'].startswith('https://static.crates.io/'):  # a crate's file: its archive's SHA-256, as in Cargo.lock
                self.assertRegex(t.get('archive_sha256', ''), r'^[0-9a-f]{64}$', key)
        used = set()
        for name, notice in data['notices'].items():
            used |= {part['text'] for part in notice['parts'] if isinstance(part, dict) and 'text' in part}
            self.assertTrue(all(part.isascii() for part in notice['parts'] if isinstance(part, str)), name)
            self.assertTrue(all(line.isascii() for part in notice['parts'] if isinstance(part, dict)
                                for line in part.get('lines', [])), name)
            for check in notice.get('checks', []):  # the versions a notice names are the ones served
                found = sorted(ROOT.parent.glob(check['file']))
                self.assertEqual(len(found), 1, check)
                if 'contains' in check:
                    self.assertIn(check['contains'].encode(), found[0].read_bytes(), f'{name}: {check}')
                if 'sha256' in check:
                    self.assertEqual(hashlib.sha256(found[0].read_bytes()).hexdigest(), check['sha256'], f'{name}: {check}')
        self.assertEqual(used, set(data['texts']))
        for path, body in third_party.notices().items():
            self.assertEqual((ROOT/path).read_text(encoding='utf-8'), body, f'{path}: run python3 tools/third_party.py')
            app = ROOT/'/'.join(path.split('/')[:2])
            build = json.loads((app/'BUILD.json').read_text()) if (app/'BUILD.json').exists() else {}
            if isinstance(build.get('files_sha256'), dict):  # a build that lists its files' hashes lists its notices
                self.assertEqual(build['files_sha256'].get((ROOT/path).relative_to(app).as_posix()),
                                 hashlib.sha256((ROOT/path).read_bytes()).hexdigest(), path)
        # "an unchanged copy of Godot's COPYRIGHT.txt", as Emberwake's notice says
        self.assertEqual((ROOT/'play/emberwake/GODOT_COPYRIGHT.txt').read_bytes(), (folder/'godot-4.7.2-stable-COPYRIGHT.txt').read_bytes())

    def test_crates_a_served_wasm_names_are_in_its_notice(self):
        """A Rust wasm keeps the source paths of its panic messages, such as registry/src/<index>/<crate>-<version>/src/lib.rs:
        every crate named that way needs a row ("  <crate> <version>  <license>") in a notice of its app."""
        crate = re.compile(rb'registry/src/[^/]+/([A-Za-z0-9_-]+?)-([0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9.+-]*)/')
        scanned = set()
        for top in (ROOT, ROOT.parent/'bunny-only'):
            for wasm in sorted((top/'play').rglob('*.wasm')):
                rel = wasm.relative_to(top).as_posix()
                found = {(m[1].decode(), m[2].decode()) for m in crate.finditer(wasm.read_bytes())}
                if rel.startswith(EXCLUDED) or not found:
                    continue
                app = ROOT/'play'/rel.split('/')[1]
                text = '\n'.join(f.read_text(encoding='utf-8') for f in sorted(app.rglob('*')) if f.name in NOTICE_NAMES)
                missing = sorted(f'{n} {v}' for n, v in found
                                 if not re.search(rf'(?m)^ +{re.escape(n)} +{re.escape(v)}(?: |$)', text))
                self.assertEqual(missing, [], f'{rel}: crates with no row in its notice')
                scanned.add(rel)
        self.assertLessEqual({'play/evolve-llm/browser-pkg/browser_bg.wasm', 'play/evolve-drive/pkg/evolve_drive_wasm_bg.wasm',
                              'play/emergence/emergence_web.wasm', 'play/evolve-health/src/lib/argon2.wasm'}, scanned)


if __name__=='__main__': unittest.main()
