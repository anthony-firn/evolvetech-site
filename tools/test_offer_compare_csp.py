from pathlib import Path
import unittest
from offer_compare_csp import offer_compare_rule, DESCRIPTION

HEADERS = (Path(__file__).resolve().parents[1] / 'public/_headers').read_text()


class OfferComparePolicy(unittest.TestCase):
    def test_backup_host_serves_the_same_policy_and_no_outside_connections(self):
        template = {'Guid': 'original', 'ActionType': 5, 'ActionParameter1': 'Content-Security-Policy',
                    'OrderIndex': 2, 'Triggers': [{'PatternMatches': ['*/play/fairground/*']}]}
        rule = offer_compare_rule({'EdgeRules': [template]}, HEADERS)
        self.assertEqual(rule['Triggers'][0]['PatternMatches'], ['*/play/offer-compare/*'])
        policy = rule['ActionParameter2']
        block = HEADERS.split('/play/offer-compare/*\n', 1)[1].split('\n\n', 1)[0]
        self.assertIn(f'Content-Security-Policy: {policy}', block)
        self.assertIn("connect-src 'self';", policy)
        self.assertIn("script-src 'self';", policy)
        self.assertIn("style-src 'self';", policy)
        self.assertNotIn('unsafe-', policy)
        self.assertNotIn('http', policy)
        existing = {**rule, 'Guid': 'keep', 'Description': DESCRIPTION}
        updated = offer_compare_rule({'EdgeRules': [template, existing]}, HEADERS)
        self.assertEqual(updated['Guid'], 'keep')
        self.assertEqual(updated['OrderIndex'], 3)


if __name__ == '__main__':
    unittest.main()
