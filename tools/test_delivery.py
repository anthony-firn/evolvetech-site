"""Regressions for two observed delivery failures, without contacting providers."""
import unittest
from fnmatch import fnmatchcase
import check_delivery
from check_delivery import HEADER_PATHS, ROOT, check_local, check_response, header_problems, https_location
from header_parity import declared, parse_headers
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
        noindex = header_problems('/y/', {'X-Robots-Tag': 'noindex'}, {
            'netlify': (200, {'x-robots-tag': 'noindex'}), 'bunny': (200, {})})
        self.assertEqual(noindex, ["bunny /y/: x-robots-tag is None; _headers sets 'noindex'"])
        text = {'Content-Type': 'text/plain; charset=utf-8'}
        self.assertEqual(header_problems('/LICENSE', text, {
            'netlify': (200, {'content-type': 'text/plain; charset=utf-8'}), 'bunny': (200, {'content-type': 'text/plain; charset=UTF-8'})}), [])
        self.assertEqual(header_problems('/LICENSE', text, {
            'netlify': (200, {'content-type': 'text/plain; charset=utf-8'}), 'bunny': (200, {'content-type': 'application/octet-stream'})}),
            ["bunny /LICENSE: content-type is 'application/octet-stream'; _headers sets 'text/plain; charset=utf-8'"])
        self.assertEqual(header_problems('/', {}, {'netlify': (200, {'content-type': 'text/html'}), 'bunny': (200, {'content-type': 'text/html; charset=utf-8'})}), [])

    def test_header_declared_but_missing_on_both_providers_fails(self):
        hsts = 'max-age=63072000; includeSubDomains; preload'
        problems = header_problems('/', {'Strict-Transport-Security': hsts}, {'netlify': (200, {}), 'bunny': (404, {})})
        self.assertEqual(len(problems), 3, problems)

    def test_transient_network_error_is_retried_not_raised(self):
        blocks = parse_headers((ROOT / 'public/_headers').read_text())
        calls = []

        def fetch(target, path, include_headers):
            calls.append(path)
            if len(calls) == 1:
                raise ConnectionResetError('reset by peer')
            return 200, '', {k.lower(): v for k, v in declared(blocks, path).items()}

        final = lambda target, host, path: f'https://www.evolvetech.dev{path}'
        with patch('check_delivery.fetch', fetch), patch('check_delivery.https_location', final), \
                patch('check_delivery.time.sleep') as sleep:
            self.assertEqual(check_delivery.checked_headers(), [])
        sleep.assert_called_once()

    def test_https_location_follows_plain_http_hops_only(self):
        def connection(script):
            class Fake:
                def __init__(self, target, port, timeout):
                    self.port = port
                def request(self, method, path, headers):
                    self.status, self.location = script[(headers['Host'], path)]
                def getresponse(self):
                    return self
                def getheader(self, name, default=''):
                    return self.location or default
                def close(self):
                    pass
            return Fake
        apex = {('evolvetech.dev', '/a?b=1'): (301, 'http://www.evolvetech.dev/a?b=1'),
                ('www.evolvetech.dev', '/a?b=1'): (301, 'https://www.evolvetech.dev/a?b=1')}
        cases = [(apex, 'https://www.evolvetech.dev/a?b=1'),
                 ({('evolvetech.dev', '/a?b=1'): (200, None)}, 'answered HTTP 200'),
                 ({('evolvetech.dev', '/a?b=1'): (302, 'https://www.evolvetech.dev/a?b=1')}, 'answered HTTP 302'),
                 ({('evolvetech.dev', '/a?b=1'): (301, 'ftp://elsewhere/')}, "redirected to 'ftp://elsewhere/'"),
                 ({('evolvetech.dev', '/a?b=1'): (301, 'http://evolvetech.dev/a?b=1')}, 'too many plain-HTTP redirects')]
        for script, expected in cases:
            with patch('check_delivery.http.client.HTTPConnection', connection(script)):
                self.assertIn(expected, https_location('cdn.invalid', 'evolvetech.dev', '/a?b=1'))


if __name__ == '__main__':
    unittest.main()
