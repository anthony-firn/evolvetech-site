"""Check the delivery contract without changing routing or uploading files.

Default: local artifacts only. --live also probes each CDN with the real TLS
hostname/SNI, independently of current DNS. --headers compares each CDN's
security headers with public/_headers and with each other, and checks that
plain HTTP redirects to https://www. No provider credentials are needed.
"""
import argparse
import http.client
import json
import time
from pathlib import Path
from urllib.parse import urlsplit
from header_parity import declared, parse_headers
from monitor import C, HOMEPAGE_MARKER, fetch

ROOT = Path(__file__).resolve().parents[1]
MODULE = '/play/symmetry-forge/pyodide/pyodide.mjs'
JS_TYPES = {'text/javascript', 'application/javascript'}
# At least one page for every _headers block (test_delivery.py checks this).
HEADER_PATHS = ['/', '/health.json', '/play/symmetry-forge/', '/play/fairground/', '/play/take-home-check/',
                '/play/offer-compare/', '/play/evolve-jobs/', '/play/evolve-hosting/', '/wallet-setup/',
                '/play/evolve-llm/', '/play/evolve-llm/preview/', '/play/open-case-law/', '/play/evolve-health/']
# frame-ancestors is compared as part of the CSP. Cache-Control and X-Robots-Tag are compared where _headers sets
# them; elsewhere the providers' default caching differs by design.
SECURITY = ['content-security-policy', 'strict-transport-security', 'referrer-policy', 'x-content-type-options',
            'x-frame-options', 'permissions-policy']
PROVIDERS = ['netlify_target', 'bunny_target']
NETWORK_ERRORS = (OSError, http.client.HTTPException)  # OSError includes ssl.SSLError and timeouts.


def check_response(path, status, body, content_type=None):
    if status != 200:
        raise ValueError(f'{path}: expected HTTP 200, got {status}')
    if path == '/' and HOMEPAGE_MARKER not in body:
        raise ValueError('Homepage no longer matches the failover monitor; update the contract together')
    if path == '/health.json' and json.loads(body).get('status') != 'ok':
        raise ValueError('Health document is not ok')
    if path.endswith('.mjs') and content_type is not None and content_type.split(';')[0].strip().lower() not in JS_TYPES:
        raise ValueError('Module scripts require a JavaScript content type, not an octet-stream response')


def check_local():
    public = ROOT / 'public'
    check_response('/', 200, (public / 'index.html').read_text())
    check_response('/health.json', 200, (public / 'health.json').read_text())
    if not (public / MODULE.lstrip('/')).is_file():
        raise ValueError('The representative module is missing')


def header_problems(path, expected, responses):
    """Drift on one path. expected: the _headers values for it; responses: {provider: (status, headers)}."""
    clean = lambda value: ' '.join(value.split()) if value else None
    expected = {name.lower(): clean(value) for name, value in expected.items()}
    problems = [f'{provider} {path}: HTTP {status}' for provider, (status, _) in responses.items() if status != 200]
    for name in SECURITY + ['cache-control', 'x-robots-tag']:
        values = {provider: clean(headers.get(name)) for provider, (_, headers) in responses.items()}
        if name in expected:
            problems += [f'{provider} {path}: {name} is {value!r}; _headers sets {expected[name]!r}'
                         for provider, value in values.items() if value != expected[name]]
        elif name in SECURITY and len(set(values.values())) > 1:
            problems.append(f'{path}: {name} differs: ' + '; '.join(f'{p}={v!r}' for p, v in values.items()))
    return problems


def https_location(target, host, path):
    """Follows plain-HTTP redirects on one CDN; returns the first https:// Location, or what went wrong."""
    for _ in range(3):
        connection = http.client.HTTPConnection(target, 80, timeout=15)
        try:
            connection.request('GET', path, headers={'Host': host, 'User-Agent': 'evolvetech-monitor'})
            response = connection.getresponse()
            location = response.getheader('Location', '')
        finally:
            connection.close()
        if response.status not in (301, 308):
            return f'http://{host}{path} answered HTTP {response.status}, not a permanent redirect'
        if location.startswith('https://'):
            return location
        url = urlsplit(location)
        if url.scheme != 'http':
            return f'http://{host}{path} redirected to {location!r}'
        host, path = url.netloc, url.path + (f'?{url.query}' if url.query else '')
    return 'too many plain-HTTP redirects'


def live_header_problems():
    blocks = parse_headers((ROOT / 'public/_headers').read_text())
    problems = []
    for path in HEADER_PATHS:
        responses = {}
        for name in PROVIDERS:
            try:
                status, _, headers = fetch(C[name], path, include_headers=True)
                responses[name] = (status, headers)
            except NETWORK_ERRORS as error:
                problems.append(f'{name} {path}: {type(error).__name__}: {error}')
        if len(responses) == len(PROVIDERS):
            problems += header_problems(path, declared(blocks, path), responses)
    for name in PROVIDERS:
        for host in [C['hostname'], C['hostname'].removeprefix('www.')]:
            for path in ['/', '/resume/?from=http']:
                try:
                    location = https_location(C[name], host, path)
                except NETWORK_ERRORS as error:
                    location = f'{type(error).__name__}: {error}'
                if location != f'https://{C["hostname"]}{path}':
                    problems.append(f'{name} http://{host}{path}: {location}')
    return problems


def checked_headers(attempts=3, wait=20):
    """Live header and HTTPS problems, retried: edge-rule changes and the network can take a moment to settle."""
    for attempt in range(attempts):
        problems = live_header_problems()
        if not problems or attempt == attempts - 1:
            return problems
        time.sleep(wait)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--headers', action='store_true')
    args = parser.parse_args()
    check_local()
    print('Local homepage/monitor contract, health document and module artifact passed.')
    if args.live:
        for name in PROVIDERS:
            for path in ['/', '/health.json', MODULE]:
                status, body, headers = fetch(C[name], path, include_headers=True)
                check_response(path, status, body, headers.get('content-type', ''))
            print(f'{name}: HTTPS hostname, homepage, health and module MIME passed.')
    if args.headers:
        problems = checked_headers()
        if problems:
            raise SystemExit('Security header or HTTPS drift:\n' + '\n'.join(problems))
        print(f'Both CDNs: security headers on {len(HEADER_PATHS)} paths match _headers and each other; '
              'plain HTTP redirects to HTTPS.')


if __name__ == '__main__':
    main()
