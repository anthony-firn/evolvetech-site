"""App hosts (tools/app_hosts.py): generated files current, nothing switched on, and each stage routes as intended."""
import copy
import itertools
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import app_hosts
from app_hosts import SITE, bunny_hostnames, bunny_rules, certificate_names, hosts, live_problems, redirect_lines
from header_parity import declared, matches, parse_headers
from hosting import BUNNY_MAX_PATTERNS, BUNNY_MAX_TRIGGERS

ROOT = Path(__file__).resolve().parents[1]
HEADERS = parse_headers((ROOT / 'public/_headers').read_text())


def staged(**stages):
    entries = copy.deepcopy(hosts())
    for entry in entries:
        entry['stage'] = stages.get(entry['app'].replace('-', '_'), 'off')
    return entries


def route(lines, url):
    """Netlify's first matching rule for a URL, as (target, status) with :splat filled in; None if none matches.
    Rules with a host in "from" match only that scheme and host; a trailing * matches the rest of the path."""
    for line in lines:
        if not line or line.startswith('#'):
            continue
        source, target, status = line.split()
        prefix = source[:-1] if source.endswith('*') else None
        if (prefix is not None and url.startswith(prefix)) or url == source:
            return target.replace(':splat', url[len(prefix):] if prefix is not None else ''), status
    return None


def bunny_route(rules, url):
    """What the Bunny copy does with a URL, as (absolute target, status), or None to serve the file. At most one app-host
    rule may match, so their order cannot matter."""
    found = [rule for rule in rules if matches(rule, url)]
    assert len(found) <= 1, (url, [rule['Description'] for rule in found])
    path = '/' + url.split('/', 3)[3]
    return (found[0]['ActionParameter1'].replace('{{path}}', path), found[0]['ActionParameter2']) if found else None


def netlify_route(lines, url):
    """route() in the same form: a relative target made absolute on the URL's origin, 200! (served there) as None."""
    found = route(lines, url)
    if not found or found[1] == '200!':
        return None
    target, status = found
    return (target if target.startswith('https://') else '/'.join(url.split('/')[:3]) + target), status.rstrip('!')


def sample_urls(entries):
    """URLs on each static host past off and on www's old addresses that routing must agree on."""
    apps = [e['path'] for e in entries] + ['/play/fairground/']
    paths = ['/', '/index.html', '/privacy/', '/sitemap.xml', '/assets/v2/legal.css', '/assets/v2/main.js',
             '/move/lib/move.mjs', '/move/', '/play/', *apps, *(p + 'app.js' for p in apps), *(p + 'share/x' for p in apps),
             *(p.replace('/play/', '/move/', 1) + end for p in apps for end in ('', 'receive/'))]
    hosts = [f"https://{e['host']}" for e in entries if e['stage'] != 'off' and e['kind'] == 'static']
    return [origin + path for origin in hosts + [SITE] for path in paths]


class Committed(unittest.TestCase):
    def test_generated_files_are_current(self):
        self.assertEqual(app_hosts.stale(), [], 'run python3 tools/app_hosts.py --write')

    def test_drive_and_health_are_ready_and_nothing_is_live(self):
        # ready: the hosts answer, www is unchanged; mail stays off until its own step.
        self.assertEqual({e['host']: e['stage'] for e in hosts()},
                         {'drive.evolvetech.dev': 'ready', 'health.evolvetech.dev': 'ready', 'mail.evolvetech.dev': 'off'})
        self.assertFalse([line for line in redirect_lines(hosts()) if line.startswith('https://www.')])
        self.assertEqual(certificate_names(), ['drive.evolvetech.dev', 'health.evolvetech.dev'])
        self.assertEqual(bunny_hostnames(), ['drive.evolvetech.dev', 'health.evolvetech.dev'])
        self.assertEqual(live_problems(), [])
        block = (ROOT / 'public/_redirects').read_text().split(app_hosts.BEGIN, 1)[1].split(app_hosts.END, 1)[0]
        rules = [line.split()[0] for line in block.splitlines() if line and not line.startswith('#')]
        self.assertTrue(rules and all(r.split('/')[2] in ('drive.evolvetech.dev', 'health.evolvetech.dev') for r in rules), rules)

    def test_committed_hosts_serve_only_their_own_app(self):
        # Origin isolation: a host past "off" answers 200 only for its own app; every other app and page goes to www.
        lines, entries = redirect_lines(hosts()), hosts()
        for entry in entries:
            base, app = 'https://' + entry['host'], entry['path']
            if entry['stage'] == 'off':
                self.assertIsNone(route(lines, base + '/'), entry['host'])
                continue
            self.assertEqual(route(lines, base + '/'), (app, '302!'))
            self.assertEqual(route(lines, base + app), (app, '200!'))
            others = [e['path'] for e in entries if e is not entry]
            others += [p.replace('/play/', '/move/', 1) for p in others if p.startswith('/play/')]
            for path in others + ['/play/fairground/', '/index.html', '/privacy/', '/assets/v2/main.js']:
                self.assertEqual(route(lines, base + path), (SITE + path, '301!'), (entry['host'], path))
        rules = bunny_rules({'EdgeRules': []})
        ready = [e['host'] for e in entries if e['stage'] != 'off' and e['kind'] == 'static']
        self.assertEqual(sorted(r['Description'] for r in rules),
                         sorted(f'App host {h}: {what}' for h in ready for what in ('open the app', 'only its own app')))
        patterns = [p for r in rules for t in r.get('Triggers', []) for p in t['PatternMatches']]
        self.assertTrue(patterns and all(p.startswith(tuple(f'https://{h}/' for h in ready)) for p in patterns), patterns)
        # The Bunny copy routes every one of these URLs as Netlify does.
        for url in sample_urls(entries):
            self.assertEqual(bunny_route(rules, url), netlify_route(lines, url), url)

    def test_the_list_names_the_three_apps(self):
        self.assertEqual({(e['host'], e['app'], e['kind']) for e in hosts()}, {
            ('drive.evolvetech.dev', 'evolve-drive', 'static'), ('health.evolvetech.dev', 'evolve-health', 'static'),
            ('mail.evolvetech.dev', 'mail', 'function')})

    def test_bad_entries_are_refused(self):
        good = {'host': 'x.evolvetech.dev', 'app': 'x', 'kind': 'static', 'path': '/play/x/', 'stage': 'off'}
        self.assertEqual(app_hosts.entry_problems(good), [])
        for change in ({'host': 'www.evolvetech.dev'}, {'host': 'x.example.org'}, {'stage': 'on'}, {'kind': 'proxy'},
                       {'path': '/play/y/'}, {'path': '/'}, {'direct': ['../']}, {'extra': 1}):
            with self.subTest(change=change):
                self.assertNotEqual(app_hosts.entry_problems({**good, **change}), [])
        with self.assertRaises(ValueError):
            hosts({'app_hosts': [good, {**good, 'app': 'y', 'path': '/play/y/'}]})  # the same host twice


class Routing(unittest.TestCase):
    """Netlify rules, read with the first-match rule above."""
    def test_ready_host_serves_only_its_app_and_www_is_untouched(self):
        lines = redirect_lines(staged(evolve_drive='ready', mail='ready'))
        drive = 'https://drive.evolvetech.dev'
        self.assertEqual(route(lines, drive + '/'), ('/play/evolve-drive/', '302!'))
        for path in ('/play/evolve-drive/', '/play/evolve-drive/app.js', '/play/evolve-drive/pkg/evolve_drive_wasm_bg.wasm',
                     '/move/evolve-drive/receive/', '/move/lib/move.mjs', '/assets/v2/legal.css'):
            self.assertEqual(route(lines, drive + path), (path, '200!'), path)
        for path in ('/play/evolve-health/', '/play/fairground/', '/move/evolve-health/receive/', '/privacy/',
                     '/assets/v2/main.js', '/index.html', '/sitemap.xml', '/robots.txt'):
            self.assertEqual(route(lines, drive + path), (SITE + path, '301!'), path)
        self.assertEqual(route(lines, 'http://drive.evolvetech.dev/x'), ('https://drive.evolvetech.dev/x', '301!'))
        self.assertEqual(route(lines, 'https://mail.evolvetech.dev/'), ('/mail/', '302!'))
        self.assertEqual(route(lines, 'https://mail.evolvetech.dev/play/evolve-drive/'), (SITE + '/play/evolve-drive/', '301!'))
        self.assertIsNone(route(lines, 'https://health.evolvetech.dev/'))  # still off
        for path in ('/', '/play/evolve-drive/', '/play/evolve-drive/index.html', '/mail/', '/move/evolve-drive/'):
            self.assertIsNone(route(lines, SITE + path), path)
        self.assertTrue(all(re.match(r'(# |https?://(drive|mail)\.evolvetech\.dev/)', line) for line in lines), lines)

    def test_live_host_sends_only_the_entry_page_and_direct_paths_from_www(self):
        lines = redirect_lines(staged(evolve_drive='live', evolve_health='live'))
        for app in ('evolve-drive', 'evolve-health'):
            for page in ('', 'index.html'):
                self.assertEqual(route(lines, f'{SITE}/play/{app}/{page}'), (f'/move/{app}/', '302!'))
            self.assertIsNone(route(lines, f'{SITE}/play/{app}/sw.js'))
            self.assertIsNone(route(lines, f'{SITE}/move/{app}/'))  # the move page stays on www
        self.assertEqual(route(lines, f'{SITE}/play/evolve-health/share/x'),
                         ('https://health.evolvetech.dev/play/evolve-health/share/x', '301!'))
        self.assertIsNone(route(lines, f'{SITE}/play/evolve-drive/share/x'))

    def test_an_app_keeps_its_own_headers_on_its_host(self):
        # The host serves the app at the same path, so _headers gives it the same block as on www.
        for app, csp in (('evolve-drive', 'trusted-types evolve-script-worker'), ('evolve-health', 'trusted-types evolve-health')):
            self.assertIn(csp, declared(HEADERS, f'/play/{app}/')['Content-Security-Policy'])

    def test_the_move_pages_are_locked_down(self):
        for page in ('/move/evolve-drive/', '/move/evolve-health/receive/'):
            headers = declared(HEADERS, page)
            policy = headers['Content-Security-Policy']
            for directive in ("default-src 'none'", "script-src 'self'", "frame-ancestors 'none'", "base-uri 'none'",
                              "require-trusted-types-for 'script'", "trusted-types 'none'"):
                self.assertIn(directive, policy, page)
            self.assertNotIn('unsafe', policy)
            self.assertEqual(headers['X-Robots-Tag'], 'noindex')
            self.assertEqual(headers['Referrer-Policy'], 'no-referrer')
        # Only the receiving page keeps window.opener, so it can answer the page at the old address that opened it.
        self.assertEqual(declared(HEADERS, '/move/evolve-drive/')['Cross-Origin-Opener-Policy'], 'same-origin-allow-popups')
        for app in ('evolve-drive', 'evolve-health'):
            self.assertEqual(declared(HEADERS, f'/move/{app}/receive/')['Cross-Origin-Opener-Policy'], 'unsafe-none')


class Bunny(unittest.TestCase):
    def test_ready_rules_keep_the_host_to_its_app(self):
        rules = bunny_rules({'EdgeRules': [{'Description': 'base', 'OrderIndex': 7, 'Guid': 'b'}]}, None, staged(evolve_drive='ready', mail='ready'))
        self.assertEqual([r['Description'] for r in rules], ['App host drive.evolvetech.dev: open the app',
                                                             'App host drive.evolvetech.dev: only its own app'])
        self.assertEqual([r['OrderIndex'] for r in rules], [8, 9])
        opener, only = rules
        self.assertEqual((opener['ActionType'], opener['ActionParameter1'], opener['ActionParameter2']),
                         (1, 'https://drive.evolvetech.dev/play/evolve-drive/', '302'))
        self.assertEqual(only['ActionParameter1'], SITE + '{{path}}')
        self.assertEqual(only['TriggerMatchingType'], 1)
        everything, *allowed = only['Triggers']
        self.assertEqual((everything['PatternMatches'], everything['PatternMatchingType']), (['https://drive.evolvetech.dev/*'], 0))
        self.assertEqual([t['PatternMatchingType'] for t in allowed], [2, 2])  # six allowed patterns: 5 + 1
        listed = [p for t in allowed for p in t['PatternMatches']]
        self.assertEqual(listed, ['https://drive.evolvetech.dev/', 'https://drive.evolvetech.dev/?*',
                                  *(f'https://drive.evolvetech.dev{p}' for p in app_hosts.served(staged()[0]))])
        self.assertNotIn('https://drive.evolvetech.dev/move/evolve-health/*', listed)
        self.assertTrue(all(r['Enabled'] for r in rules))

    def test_split_none_of_triggers_match_exactly_what_one_none_of_trigger_would(self):
        # Bunny takes 5 patterns per trigger. "All of: the host, none of A, none of B" is "the host, none of A or B".
        for stages in itertools.product(app_hosts.STAGES, repeat=3):
            entries = staged(**dict(zip(('evolve_drive', 'evolve_health', 'mail'), stages)))
            for rule in bunny_rules({'EdgeRules': []}, None, entries):
                self.assertLessEqual(len(rule['Triggers']), BUNNY_MAX_TRIGGERS)
                self.assertTrue(all(len(t['PatternMatches']) <= BUNNY_MAX_PATTERNS for t in rule['Triggers']), rule)
                if not rule['Description'].endswith('only its own app'):
                    continue
                everything, *parts = rule['Triggers']
                joined = {**rule, 'Triggers': [everything, {**parts[0], 'PatternMatches': [p for t in parts for p in t['PatternMatches']]}]}
                for url in sample_urls(entries) + [u + '?q=1' for u in sample_urls(entries)]:
                    self.assertEqual(matches(rule, url), matches(joined, url), url)

    def test_bunny_routes_as_netlify_does_at_every_stage(self):
        for stages in itertools.product(app_hosts.STAGES, repeat=3):
            entries = staged(**dict(zip(('evolve_drive', 'evolve_health', 'mail'), stages)))
            rules, lines = bunny_rules({'EdgeRules': []}, None, entries), redirect_lines(entries)
            for url in sample_urls(entries):
                with self.subTest(stages=stages, url=url):
                    self.assertEqual(bunny_route(rules, url), netlify_route(lines, url))

    def test_going_back_leaves_only_the_wanted_rules_with_their_identity(self):
        live = bunny_rules({'EdgeRules': []}, None, staged(evolve_health='live'))
        self.assertEqual(len(live), 4)  # open, only its own app, old address, old share/
        zone = {'EdgeRules': [{**rule, 'Guid': f'g{i}'} for i, rule in enumerate(live)]}
        again = bunny_rules(zone, None, staged(evolve_health='live'))
        self.assertEqual([(r['Guid'], r['OrderIndex'], r['Enabled']) for r in again], [(f'g{i}', i + 1, True) for i in range(4)])
        back = bunny_rules(zone, None, staged(evolve_health='ready'))
        self.assertEqual([(r['Guid'], r['Enabled']) for r in back], [('g0', True), ('g1', True)])  # deploy.py deletes g2, g3
        self.assertEqual(bunny_rules(zone, None, staged()), [])
        self.assertTrue(all(r['Description'].startswith(app_hosts.RULE_PREFIX) for r in live))

    def test_certificate_names_follow_the_stage(self):
        entries = staged(evolve_drive='ready', mail='live')
        self.assertEqual(certificate_names(entries), ['drive.evolvetech.dev', 'mail.evolvetech.dev'])
        self.assertEqual(bunny_hostnames(entries), ['drive.evolvetech.dev'])  # mail is on Netlify only


class Live(unittest.TestCase):
    def test_live_needs_the_sitemap_and_canonical_on_the_host(self):
        with tempfile.TemporaryDirectory() as folder:
            public = Path(folder)
            (public / 'play/evolve-drive').mkdir(parents=True)
            page = public / 'play/evolve-drive/index.html'
            sitemap = public / 'sitemap.xml'
            urlset = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{}</urlset>'
            sitemap.write_text(urlset.format(f'<url><loc>{SITE}/play/evolve-drive/</loc></url>'))
            page.write_text(f'<link rel="canonical" href="{SITE}/play/evolve-drive/">')
            self.assertEqual(len(live_problems(staged(evolve_drive='live'), public)), 3)
            sitemap.write_text(urlset.format('<url><loc>https://drive.evolvetech.dev/play/evolve-drive/</loc></url>'))
            page.write_text('<link rel="canonical" href="https://drive.evolvetech.dev/play/evolve-drive/">')
            self.assertEqual(live_problems(staged(evolve_drive='live'), public), [])

    def test_redirects_block_is_replaced_in_place(self):
        before = 'a\n' + app_hosts.BEGIN + '\nold\n' + app_hosts.END + '\nb\n'
        with patch.object(app_hosts, 'redirect_lines', return_value=['new']):
            self.assertEqual(app_hosts.redirects_text(before, []), f'a\n{app_hosts.BEGIN}\nnew\n{app_hosts.END}\nb\n')
            self.assertEqual(app_hosts.redirects_text('a\n', []), f'a\n{app_hosts.BEGIN}\nnew\n{app_hosts.END}\n')


class Checks(unittest.TestCase):
    """check_delivery.py --app-hosts against a CDN stand-in that routes as intended, then one that leaks."""
    def test_the_live_check_passes_intended_routing_and_catches_a_function_on_another_host(self):
        import check_delivery
        entries = staged(evolve_drive='live', evolve_health='live', mail='live')

        def cdn(target, path, *, include_headers=False, host=None, leak=False):
            entry = next((e for e in entries if e['host'] == host), None)
            if host == 'www.evolvetech.dev':
                entry = next(e for e in entries if e['path'] == path)
                to = f"/move/{entry['app']}/" if entry['kind'] == 'static' else f"https://{entry['host']}{path}"
                return (302 if entry['kind'] == 'static' else 308), '', {'location': to}
            if path == '/':
                return 302, '', {'location': entry['path']}
            if entry['kind'] == 'function' and path == entry['path']:
                return 200, '', {'content-security-policy': "script-src 'sha256-x'", 'strict-transport-security': 'x'}
            if path == '/mail/' and target == 'evolvetech-dev.netlify.app':
                return (200 if leak else 404), '', {}
            if path.startswith((entry['path'], f"/move/{entry['app']}/")):
                return 200, '', {k.lower(): v for k, v in declared(HEADERS, path).items()}
            return 301, '', {'location': SITE + path}

        with patch.object(check_delivery, 'https_location', lambda target, host, path: f'https://{host}{path}'):
            with patch.object(check_delivery, 'fetch', cdn):
                self.assertEqual(check_delivery.app_host_problems(entries), [])
            with patch.object(check_delivery, 'fetch', lambda *a, **k: cdn(*a, **k, leak=True)):
                problems = check_delivery.app_host_problems(entries)
        self.assertEqual(len(problems), 2, problems)
        self.assertTrue(all('/mail/: HTTP 200' in p for p in problems), problems)


if __name__ == '__main__':
    unittest.main()
