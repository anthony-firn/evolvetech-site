from pathlib import Path
import unittest
from take_home_csp import take_home_rule, DESCRIPTION

HEADERS = (Path(__file__).resolve().parents[1] / 'public/_headers').read_text()


class TakeHomePolicy(unittest.TestCase):
    def test_backup_host_serves_the_same_policy_and_only_github_reads(self):
        template = {'Guid': 'original', 'ActionType': 5, 'ActionParameter1': 'Content-Security-Policy',
                    'OrderIndex': 2, 'Triggers': [{'PatternMatches': ['*/play/fairground/*']}]}
        rule = take_home_rule({'EdgeRules': [template]}, HEADERS)
        self.assertEqual(rule['Triggers'][0]['PatternMatches'], ['*/play/take-home-check/*'])
        policy = rule['ActionParameter2']
        block = HEADERS.split('/play/take-home-check/*\n', 1)[1].split('\n\n', 1)[0]
        self.assertIn(f'Content-Security-Policy: {policy}', block)
        self.assertIn("connect-src 'self' https://api.github.com https://raw.githubusercontent.com;", policy)
        self.assertIn("script-src 'self';", policy)
        self.assertNotIn('unsafe-', policy)
        existing = {**rule, 'Guid': 'keep', 'Description': DESCRIPTION}
        updated = take_home_rule({'EdgeRules': [template, existing]}, HEADERS)
        self.assertEqual(updated['Guid'], 'keep')
        self.assertEqual(updated['OrderIndex'], 3)


if __name__ == '__main__':
    unittest.main()
