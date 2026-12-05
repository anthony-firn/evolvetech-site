"""Regressions for two observed delivery failures, without contacting providers."""
import unittest
from fnmatch import fnmatchcase
from check_delivery import HEADER_PATHS, ROOT, check_local, check_response, header_problems
from header_parity import parse_headers
from monitor import healthy
from unittest.mock import patch


class DeliveryTests(unittest.TestCase):
    def test_current_artifacts_still_match_monitor(self):
        check_local()

    def test_copy_redesign_without_old_marketing_phrase_is_healthy(self):
        page = (ROOT / 'public/index.html').read_text().replace('Useful projects.', '')
        with patch('monitor.fetch', side_effect=[(200, '{"status":"ok"}'), (200, page)]):
            self.assertTrue(healthy('fixture.invalid'))

    def test_actual_module_response_must_not_be_octet_stream(self):
        with self.assertRaises(ValueError):
            check_response('/engine.mjs', 200, 'export {}', 'application/octet-stream')
        check_response('/engine.mjs', 200, 'export {}', 'text/javascript; charset=utf-8')

    def test_error_status_and_wrong_page_cannot_look_healthy(self):
        with self.assertRaises(ValueError):
            check_response('/', 200, '<title>Unrelated site</title>')
        with self.assertRaises(ValueError):
            check_response('/health.json', 503, '{"status":"ok"}')

    def test_header_check_covers_every_headers_block_with_a_real_page(self):
        for pattern, _ in parse_headers((ROOT / 'public/_headers').read_text()):
            self.assertTrue(any(fnmatchcase(path, pattern) for path in HEADER_PATHS), pattern)
        for path in HEADER_PATHS:
            file = ROOT / 'public' / path.lstrip('/')
            self.assertTrue(file.is_file() or (file / 'index.html').is_file(), path)

    def test_header_drift_between_providers_is_reported(self):
        csp = "default-src 'self'"
        same = {'content-security-policy': csp, 'cache-control': 'public, max-age=300'}
        self.assertEqual(header_problems('/', {'Content-Security-Policy': csp}, {
            'netlify': (200, {**same, 'cache-control': 'public, max-age=0, must-revalidate'}), 'bunny': (200, same)}), [])
        problems = header_problems('/x/', {'Referrer-Policy': 'no-referrer', 'Cache-Control': 'no-store'}, {
            'netlify': (200, {'referrer-policy': 'no-referrer', 'cache-control': 'no-store', 'permissions-policy': 'camera=()'}),
            'bunny': (200, {'referrer-policy': 'strict-origin-when-cross-origin', 'cache-control': 'public, max-age=300'})})
        self.assertEqual(len(problems), 3, problems)
        self.assertEqual(sum(p.startswith('bunny /x/: referrer-policy') or p.startswith('bunny /x/: cache-control')
                             for p in problems), 2, problems)
        self.assertTrue(any('permissions-policy differs' in p for p in problems), problems)

    def test_header_declared_but_missing_on_both_providers_fails(self):
        hsts = 'max-age=63072000; includeSubDomains; preload'
        problems = header_problems('/', {'Strict-Transport-Security': hsts}, {'netlify': (200, {}), 'bunny': (404, {})})
        self.assertEqual(len(problems), 3, problems)


if __name__ == '__main__':
    unittest.main()
