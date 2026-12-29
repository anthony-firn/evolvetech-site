"""Every public/_headers line has a Bunny counterpart: a deploy-managed edge rule or a listed base rule."""
import copy
from pathlib import Path
import unittest
import unittest.mock
from deploy import BUNNY_RULES
from header_parity import (MANUAL, MIRRORED, bunny_headers, declared, groups, header_problems, matches, parity_rules,
                           parse_headers)
from hosting import BUNNY_MAX_PATTERNS
from jobs_csp import make_rule

HEADERS = (Path(__file__).resolve().parents[1] / 'public/_headers').read_text()
TEMPLATE = {'Guid': 'fairground', 'ActionType': 5, 'ActionParameter1': 'Content-Security-Policy',
            'ActionParameter2': 'fairground-policy', 'OrderIndex': 4, 'TriggerMatchingType': 0,
            'Triggers': [{'Type': 0, 'PatternMatches': ['*/play/fairground/*'], 'PatternMatchingType': 0}]}


def deployed_rules():
    zone = {'EdgeRules': [copy.deepcopy(TEMPLATE)]}
    for build, _ in BUNNY_RULES:
        for rule in build(copy.deepcopy(zone), HEADERS):
            zone['EdgeRules'].append({**rule, 'Guid': rule.get('Guid') or f"rule-{len(zone['EdgeRules'])}"})
    return zone['EdgeRules'][1:]


def patterns(rule):
    return [pattern for trigger in rule['Triggers'] for pattern in trigger['PatternMatches']]


class HeaderParity(unittest.TestCase):
    def test_every_headers_line_reaches_bunny(self):
        rules = deployed_rules()
        for path, values in parse_headers(HEADERS):
            wanted = {'*' + path, '*' + path + '*'}
            for header, value in values.items():
                if (path, header) in MANUAL:
                    continue
                with self.subTest(path=path, header=header):
                    self.assertTrue(any(rule['ActionParameter1'] == header and rule['ActionParameter2'] == value
                                        and set(patterns(rule)) & wanted for rule in rules),
                                    'add a Bunny rule builder to tools/deploy.py or header_parity.MIRRORED')

    def test_manual_list_matches_headers(self):
        lines = {(path, header) for path, values in parse_headers(HEADERS) for header in values}
        self.assertLessEqual(MANUAL, lines)
        self.assertFalse(MANUAL & set(MIRRORED))

    def test_mirrored_rules_follow_base_rules_and_keep_identity(self):
        zone = {'EdgeRules': [copy.deepcopy(TEMPLATE)]}
        rules = list(parity_rules(zone, HEADERS))
        self.assertEqual(zone['EdgeRules'], [TEMPLATE])
        self.assertEqual([r['OrderIndex'] for r in rules], list(range(5, 5 + len(groups(dict(parse_headers(HEADERS)))))))
        hsts, *_ = rules
        self.assertEqual(hsts['Triggers'][0]['PatternMatches'], ['*/*'])
        self.assertEqual(hsts['ActionParameter1'], 'Strict-Transport-Security')
        self.assertEqual(hsts['ActionParameter2'], 'max-age=63072000; includeSubDomains; preload')
        by_pattern = {(pattern, r['ActionParameter1']): r['ActionParameter2'] for r in rules for pattern in patterns(r)}
        self.assertEqual(by_pattern[('*/health.json*', 'Cache-Control')], 'no-store')
        self.assertEqual(by_pattern[('*/play/take-home-check/*', 'Referrer-Policy')], 'no-referrer')
        self.assertEqual(by_pattern[('*/play/offer-compare/*', 'X-Robots-Tag')], 'noindex')
        self.assertEqual(by_pattern[('*/*', 'Cross-Origin-Opener-Policy')], 'same-origin-allow-popups')
        self.assertIn('microphone=()', by_pattern[('*/*', 'Permissions-Policy')])
        self.assertIn('microphone=(self)', by_pattern[('*/play/evolve-health/*', 'Permissions-Policy')])
        # Bunny lets the later rule win, so every app exception must come after the site-wide policy.
        order = {pattern: r['OrderIndex'] for r in rules if r['ActionParameter1'] == 'Permissions-Policy' for pattern in patterns(r)}
        self.assertEqual(len(order), 5)
        self.assertTrue(all(index > order['*/*'] for pattern, index in order.items() if pattern != '*/*'))
        existing = [{**rule, 'Guid': f'kept-{i}'} for i, rule in enumerate(rules)]
        again = list(parity_rules({'EdgeRules': [TEMPLATE, *existing]}, HEADERS))
        self.assertEqual([r['Guid'] for r in again], [r['Guid'] for r in existing])
        self.assertEqual([r['OrderIndex'] for r in again], [r['OrderIndex'] for r in existing])

    def test_app_exception_at_or_below_the_site_wide_index_fails(self):
        live = [{**rule, 'Guid': f'live-{i}'} for i, rule in enumerate(parity_rules({'EdgeRules': [TEMPLATE]}, HEADERS))]
        built = groups(dict(parse_headers(HEADERS)))
        site_wide = next(i for i, (header, _, paths) in enumerate(built) if (header, paths) == ('Permissions-Policy', ['/*']))
        drive = next(i for i, (header, _, paths) in enumerate(built)
                     if header == 'Permissions-Policy' and '/play/evolve-drive/*' in paths)
        recreated = live[:site_wide] + live[site_wide + 1:]  # deleted in the dashboard: the deploy would add it last
        tie = [{**rule, 'OrderIndex': live[site_wide]['OrderIndex']} if i == drive else rule for i, rule in enumerate(live)]
        for name, rules in (('recreated', recreated), ('tie', tie)):
            with self.subTest(name), self.assertRaisesRegex(RuntimeError, 'evolve-drive'):
                parity_rules({'EdgeRules': [TEMPLATE, *rules]}, HEADERS)

    def test_template_without_the_fairground_path_cannot_leak_its_trigger(self):
        template = copy.deepcopy(TEMPLATE)
        template['Triggers'][0]['PatternMatches'] = ['*/play/fairground*']
        with self.assertRaises(RuntimeError):  # "/" is in every pattern, so only the new guard catches this one.
            make_rule({'EdgeRules': [template]}, 'max-age=1', scope='/', header='Strict-Transport-Security',
                      description='Mirror _headers Strict-Transport-Security for /*')
        with self.assertRaises(RuntimeError):
            parity_rules({'EdgeRules': [template]}, HEADERS)
        rules = parity_rules({'EdgeRules': [copy.deepcopy(TEMPLATE)]}, HEADERS)
        fairground = [p for r in rules for t in r['Triggers'] for p in t['PatternMatches'] if 'fairground' in p]
        self.assertEqual(fairground, ['*/play/fairground/*'])  # only the rule scoped to Fairground itself
        with self.assertRaises(RuntimeError):  # and only with the exact Fairground path in its trigger
            make_rule({'EdgeRules': [template]}, 'camera=()', scope='/play/fairground/', header='Permissions-Policy',
                      description='Mirror _headers Permissions-Policy for /play/fairground/*')

    def test_paths_with_the_same_value_share_a_rule_within_bunny_s_limits(self):
        rules = parity_rules({'EdgeRules': [copy.deepcopy(TEMPLATE)]}, HEADERS)
        self.assertLess(len(rules), len(MIRRORED))
        keys = [(r['ActionParameter1'], r['ActionParameter2'], patterns(r) == ['*/*']) for r in rules]
        self.assertEqual(len(keys), len(set(keys)))  # one rule per header and value (site-wide ones apart)
        self.assertEqual(len({r['Description'] for r in rules}), len(rules))
        licence = next(r for r in rules if r['ActionParameter1'] == 'Content-Type')
        self.assertEqual(len(patterns(licence)), 5)
        self.assertTrue(all(len(t['PatternMatches']) <= BUNNY_MAX_PATTERNS for r in rules for t in r['Triggers']))
        # Every _headers path still has its own pattern, exactly once.
        mirrored = sorted(('*/*' if path == '/*' else '*' + path.rstrip('*') + '*', header) for path, header in MIRRORED)
        self.assertEqual(sorted((p, r['ActionParameter1']) for r in rules for p in patterns(r)), mirrored)

    def test_a_shared_rule_keeps_its_identity_and_follows_its_paths(self):
        rules = [{**rule, 'Guid': f'g{i}'} for i, rule in enumerate(parity_rules({'EdgeRules': [TEMPLATE]}, HEADERS))]
        referrer = next(r for r in rules if r['Description'] == 'Mirror _headers Referrer-Policy: no-referrer')
        stale = {**referrer, 'Triggers': [{**referrer['Triggers'][0], 'PatternMatches': ['*/old/*']}]}
        again = parity_rules({'EdgeRules': [TEMPLATE, *[stale if r is referrer else r for r in rules]]}, HEADERS)
        updated = next(r for r in again if r['Guid'] == referrer['Guid'])
        self.assertEqual((updated['OrderIndex'], patterns(updated)), (referrer['OrderIndex'], patterns(referrer)))
        self.assertIn('*/move/*', patterns(updated))
        # Seven paths with one value: two triggers, either of which matches.
        extra = [(f'/play/app{i}/*', 'Referrer-Policy') for i in range(3)]
        text = HEADERS + ''.join(f'\n{path}\n  Referrer-Policy: no-referrer\n' for path, _ in extra)
        with unittest.mock.patch('header_parity.MIRRORED', MIRRORED + extra):
            shared = next(r for r in parity_rules({'EdgeRules': [TEMPLATE]}, text)
                          if r['ActionParameter1'] == 'Referrer-Policy')
        self.assertEqual([len(t['PatternMatches']) for t in shared['Triggers']], [5, 2])
        self.assertEqual(shared['TriggerMatchingType'], 0)
        self.assertTrue(matches(shared, 'https://www.evolvetech.dev/play/app2/x') and matches(shared, 'https://www.evolvetech.dev/move/'))
        self.assertFalse(matches(shared, 'https://www.evolvetech.dev/play/app3/x'))

    def test_a_shared_rule_needs_a_template_that_matches_any_pattern(self):
        template = copy.deepcopy(TEMPLATE)
        template['Triggers'][0]['PatternMatchingType'] = 1
        with self.assertRaisesRegex(RuntimeError, 'shared rule'):
            parity_rules({'EdgeRules': [template]}, HEADERS)

    def test_bunny_serves_what_netlify_serves_for_every_headers_block(self):
        # Bunny applies matching rules in order index order and the later one wins; Netlify takes each header from the
        # last matching _headers block. Sharing rules must not change what any page gets.
        rules = deployed_rules()
        blocks = parse_headers(HEADERS)
        paths = {'/', '/privacy/', '/play/', '/play/unknown/'} | {
            block.replace('*', end) for block, _ in blocks for end in ('', 'x/index.html', 'index.html')}
        for path in sorted(paths):
            with self.subTest(path):
                self.assertEqual(bunny_headers(rules, path, blocks), declared(blocks, path))
        self.assertEqual(header_problems(rules, HEADERS), [])  # the check tools/deploy.py runs before any write
        shared = [{**r, 'OrderIndex': 1} if 'sha256' in r['Description'] else r for r in rules]  # before the site-wide one
        self.assertEqual([p.split(':')[0] for p in header_problems(shared, HEADERS)],
                         [f'/play/{app}/{end}' for app in ('emberwake', 'evolve-drive') for end in ('', 'index.html', 'x/index.html')])
        self.assertIn('Permissions-Policy', header_problems(shared, HEADERS)[0])

    def test_most_specific_block_wins_like_netlify(self):
        blocks = parse_headers(HEADERS)
        preview = declared(blocks, '/play/evolve-llm/preview/')
        self.assertEqual(preview['X-Frame-Options'], 'SAMEORIGIN')
        self.assertIn('sandbox allow-scripts', preview['Content-Security-Policy'])
        self.assertEqual(preview['Strict-Transport-Security'], 'max-age=63072000; includeSubDomains; preload')
        self.assertNotIn('Cache-Control', declared(blocks, '/resume/'))


if __name__ == '__main__':
    unittest.main()
