"""Every public/_headers line has a Bunny counterpart: a deploy-managed edge rule or a listed base rule."""
import copy
from pathlib import Path
import unittest
from deploy import BUNNY_RULES
from header_parity import MANUAL, MIRRORED, declared, parity_rules, parse_headers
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


class HeaderParity(unittest.TestCase):
    def test_every_headers_line_reaches_bunny(self):
        rules = deployed_rules()
        for path, values in parse_headers(HEADERS):
            patterns = {'*' + path, '*' + path + '*'}
            for header, value in values.items():
                if (path, header) in MANUAL:
                    continue
                with self.subTest(path=path, header=header):
                    self.assertTrue(any(rule['ActionParameter1'] == header and rule['ActionParameter2'] == value
                                        and set(rule['Triggers'][0]['PatternMatches']) & patterns for rule in rules),
                                    'add a Bunny rule builder to tools/deploy.py or header_parity.MIRRORED')

    def test_manual_list_matches_headers(self):
        lines = {(path, header) for path, values in parse_headers(HEADERS) for header in values}
        self.assertLessEqual(MANUAL, lines)
        self.assertFalse(MANUAL & set(MIRRORED))

    def test_mirrored_rules_follow_base_rules_and_keep_identity(self):
        zone = {'EdgeRules': [copy.deepcopy(TEMPLATE)]}
        rules = list(parity_rules(zone, HEADERS))
        self.assertEqual(zone['EdgeRules'], [TEMPLATE])
        self.assertEqual([r['OrderIndex'] for r in rules], list(range(5, 5 + len(MIRRORED))))
        hsts, *_ = rules
        self.assertEqual(hsts['Triggers'][0]['PatternMatches'], ['*/*'])
        self.assertEqual(hsts['ActionParameter1'], 'Strict-Transport-Security')
        self.assertEqual(hsts['ActionParameter2'], 'max-age=63072000; includeSubDomains; preload')
        by_pattern = {(r['Triggers'][0]['PatternMatches'][0], r['ActionParameter1']): r['ActionParameter2'] for r in rules}
        self.assertEqual(by_pattern[('*/health.json*', 'Cache-Control')], 'no-store')
        self.assertEqual(by_pattern[('*/play/take-home-check/*', 'Referrer-Policy')], 'no-referrer')
        self.assertEqual(by_pattern[('*/play/offer-compare/*', 'X-Robots-Tag')], 'noindex')
        existing = [{**rule, 'Guid': f'kept-{i}'} for i, rule in enumerate(rules)]
        again = list(parity_rules({'EdgeRules': [TEMPLATE, *existing]}, HEADERS))
        self.assertEqual([r['Guid'] for r in again], [r['Guid'] for r in existing])
        self.assertEqual([r['OrderIndex'] for r in again], [r['OrderIndex'] for r in existing])

    def test_template_without_the_fairground_path_cannot_leak_its_trigger(self):
        template = copy.deepcopy(TEMPLATE)
        template['Triggers'][0]['PatternMatches'] = ['*/play/fairground*']
        with self.assertRaises(RuntimeError):  # "/" is in every pattern, so only the new guard catches this one.
            make_rule({'EdgeRules': [template]}, 'max-age=1', scope='/', header='Strict-Transport-Security',
                      description='Mirror _headers Strict-Transport-Security for /*')
        with self.assertRaises(RuntimeError):
            parity_rules({'EdgeRules': [template]}, HEADERS)
        rules = parity_rules({'EdgeRules': [copy.deepcopy(TEMPLATE)]}, HEADERS)
        self.assertFalse(any('fairground' in p for r in rules for t in r['Triggers'] for p in t['PatternMatches']))

    def test_most_specific_block_wins_like_netlify(self):
        blocks = parse_headers(HEADERS)
        preview = declared(blocks, '/play/evolve-llm/preview/')
        self.assertEqual(preview['X-Frame-Options'], 'SAMEORIGIN')
        self.assertIn('sandbox allow-scripts', preview['Content-Security-Policy'])
        self.assertEqual(preview['Strict-Transport-Security'], 'max-age=63072000; includeSubDomains; preload')
        self.assertNotIn('Cache-Control', declared(blocks, '/resume/'))


if __name__ == '__main__':
    unittest.main()
