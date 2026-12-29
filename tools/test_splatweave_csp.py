import hashlib
import json
from pathlib import Path
import re
import unittest
from splatweave_csp import RUNTIME_SCOPE, maker_rule, runtime_cors_rule, splatweave_rule

HEADERS = (Path(__file__).resolve().parents[1] / 'public/_headers').read_text()


class SplatweavePolicy(unittest.TestCase):
    def test_policy_is_scoped_and_strict(self):
        zone = {'EdgeRules': [{'Guid': 'original', 'ActionType': 5, 'ActionParameter1': 'Content-Security-Policy',
                 'ActionParameter2': 'old', 'OrderIndex': 4, 'TriggerMatchingType': 0,
                 'Triggers': [{'PatternMatches': ['*/play/fairground/*']}]}]}
        rule = splatweave_rule(zone, HEADERS)
        self.assertEqual(rule['Triggers'][0]['PatternMatches'], ['*/play/splatweave/*'])
        self.assertNotIn('Guid', rule)
        self.assertEqual(rule['OrderIndex'], 5)
        policy = rule['ActionParameter2']
        directives = {d.split()[0]: d.split()[1:] for d in (x.strip() for x in policy.split(';')) if d}
        self.assertEqual(directives['default-src'], ["'self'"])
        self.assertEqual(directives['script-src'], ["'self'", "'wasm-unsafe-eval'"])
        self.assertEqual(directives['worker-src'], ["'self'"])
        self.assertEqual(directives['connect-src'], ["'self'"])
        self.assertEqual(directives['frame-ancestors'], ["'none'"])
        self.assertNotIn("'unsafe-inline'", policy)
        self.assertNotIn("'unsafe-eval'", policy.replace("'wasm-unsafe-eval'", ''))

    def test_existing_rule_keeps_its_identity(self):
        existing = {'Guid': 'kept', 'Description': 'Splatweave tools policy', 'ActionType': 5,
                    'ActionParameter1': 'Content-Security-Policy', 'ActionParameter2': 'old', 'OrderIndex': 9,
                    'TriggerMatchingType': 0, 'Triggers': [{'PatternMatches': ['*/play/splatweave/*']}]}
        rule = splatweave_rule({'EdgeRules': [existing]}, HEADERS)
        self.assertEqual(rule['Guid'], 'kept')
        self.assertEqual(rule['OrderIndex'], 9)

    def test_maker_rule_is_its_own_and_only_adds_downloads(self):
        zone = {'EdgeRules': [{'Guid': 'original', 'ActionType': 5, 'ActionParameter1': 'Content-Security-Policy',
                 'ActionParameter2': 'old', 'OrderIndex': 4, 'TriggerMatchingType': 0,
                 'Triggers': [{'PatternMatches': ['*/play/fairground/*']}]},
                {'Guid': 'tools', 'Description': 'Splatweave tools policy', 'ActionType': 5,
                 'ActionParameter1': 'Content-Security-Policy', 'ActionParameter2': 'old', 'OrderIndex': 7,
                 'TriggerMatchingType': 0, 'Triggers': [{'PatternMatches': ['*/play/splatweave/*']}]}]}
        rule = maker_rule(zone, HEADERS)
        self.assertEqual(rule['Triggers'][0]['PatternMatches'], ['*/play/splatweave/make/*'])
        self.assertNotIn('Guid', rule)
        self.assertEqual(rule['OrderIndex'], 8)  # after the tools' rule, so it wins on the maker's folder
        directives = {d.split()[0]: d.split()[1:] for d in (x.strip() for x in rule['ActionParameter2'].split(';')) if d}
        tools = {d.split()[0]: d.split()[1:] for d in (x.strip() for x in splatweave_rule(zone, HEADERS)['ActionParameter2'].split(';')) if d}
        self.assertEqual(directives['connect-src'], ["'self'", 'https://evolvetech-dev.b-cdn.net', 'https://huggingface.co', 'https://*.huggingface.co',
                                                     'https://*.hf.co', 'wss://relay.damus.io', 'wss://nos.lol', 'wss://relay.primal.net', 'wss://offchain.pub'])
        self.assertEqual(directives['img-src'], ["'self'", 'blob:'])  # its own stamped PNGs
        self.assertEqual({k: v for k, v in directives.items() if k not in ('connect-src', 'img-src')},
                         {k: v for k, v in tools.items() if k not in ('connect-src', 'img-src')})

    def test_runtime_cors_only_on_the_runtime_folder(self):
        zone = {'EdgeRules': [{'Guid': 'original', 'ActionType': 5, 'ActionParameter1': 'Content-Security-Policy',
                 'ActionParameter2': 'old', 'OrderIndex': 4, 'TriggerMatchingType': 0,
                 'Triggers': [{'PatternMatches': ['*/play/fairground/*']}]}]}
        rule = runtime_cors_rule(zone, HEADERS)
        self.assertEqual(rule['Triggers'][0]['PatternMatches'], ['*' + RUNTIME_SCOPE + '*'])
        self.assertEqual((rule['ActionParameter1'], rule['ActionParameter2']), ('Access-Control-Allow-Origin', '*'))

    def test_runtime_url_is_the_bunny_only_file(self):
        root = Path(__file__).resolve().parents[1]
        models = (root / 'public/play/splatweave/make/models.js').read_text()
        url = re.search(r"url: '(https://evolvetech-dev\.b-cdn\.net/[^']+)'", models).group(1)
        name, size, sha = re.search(r"files: \[\['([^']+)', (\d+), '([0-9a-f]{64})'\]\]", models.split('export const RUNTIME', 1)[1]).groups()
        local = root / 'bunny-only' / url.split('b-cdn.net/', 1)[1]
        self.assertTrue(url.startswith('https://' + json.loads((root / 'hosting.json').read_text())['bunny_target'] + RUNTIME_SCOPE))
        self.assertEqual(local.name, name)
        self.assertEqual(local.stat().st_size, int(size))
        self.assertEqual(hashlib.sha256(local.read_bytes()).hexdigest(), sha)
        self.assertFalse((root / 'public' / local.relative_to(root / 'bunny-only')).exists(), 'Netlify must not get it')


if __name__ == '__main__':
    unittest.main()
