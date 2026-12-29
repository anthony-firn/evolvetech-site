"""Check the delivery contract without changing routing or uploading files.

Default: local artifacts only. --live also probes each CDN with the real TLS
hostname/SNI, independently of current DNS. --headers compares each CDN's
security headers with public/_headers and with each other, and checks that
plain HTTP redirects to https://www. --app-hosts checks the app hosts that
hosting.json has past "off" (--headers checks the live ones). No provider
credentials are needed.
"""
import argparse
import http.client
import json
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit
import app_hosts
from header_parity import declared, parse_headers
from monitor import C, HOMEPAGE_MARKER, fetch

ROOT = Path(__file__).resolve().parents[1]
MODULE = '/play/symmetry-forge/pyodide/pyodide.mjs'
JS_TYPES = {'text/javascript', 'application/javascript'}
# At least one page for every _headers block (test_delivery.py checks this).
HEADER_PATHS = ['/', '/health.json', '/play/symmetry-forge/', '/play/fairground/', '/play/take-home-check/',
                '/play/offer-compare/', '/play/evolve-jobs/', '/play/evolve-hosting/', '/wallet-setup/',
                '/play/evolve-llm/', '/play/evolve-llm/preview/', '/play/open-case-law/', '/play/evolve-health/',
                '/play/evolve-drive/',
                '/play/splatweave/', '/play/splatweave/make/', '/play/emberwake/',
                '/play/emergence/cad/data/tt_motor_controller.LICENSE', '/play/open-case-law/LICENSE',
                '/play/de111/vendor/pdf-lib-LICENSE.md', '/play/de221/vendor/pdf-lib-LICENSE.md',
                '/play/probate/vendor/pdf-lib-LICENSE.md', '/move/evolve-drive/', '/move/evolve-drive/receive/',
                '/move/evolve-health/receive/']
# frame-ancestors is compared as part of the CSP. Cache-Control, X-Robots-Tag and Content-Type are compared where
# _headers sets them; elsewhere the providers' defaults differ by design. Content-Type is compared ignoring case.
SECURITY = ['content-security-policy', 'strict-transport-security', 'referrer-policy', 'x-content-type-options',
            'x-frame-options', 'permissions-policy', 'cross-origin-opener-policy']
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
    caseless = lambda name, value: value.lower() if value and name == 'content-type' else value  # media type, charset
    expected = {name.lower(): caseless(name.lower(), clean(value)) for name, value in expected.items()}
    problems = [f'{provider} {path}: HTTP {status}' for provider, (status, _) in responses.items() if status != 200]
    for name in SECURITY + ['cache-control', 'x-robots-tag', 'content-type']:
        values = {provider: caseless(name, clean(headers.get(name))) for provider, (_, headers) in responses.items()}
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


def app_host_problems(entries=None, stages=('ready', 'live')):
    """Each app host at one of these stages, on each CDN that carries it: its root opens the app, the app and its
    data-move page carry the same security headers as on www, other paths (another app, the site's pages) go to www,
    plain HTTP goes to HTTPS, and functions do not answer there. Once live, www's old address moves on."""
    entries = app_hosts.hosts() if entries is None else entries
    blocks = parse_headers((ROOT / 'public/_headers').read_text())
    problems = []

    def get(provider, host, path):
        try:
            status, _, headers = fetch(C[provider], path, include_headers=True, host=host)
            return status, headers
        except NETWORK_ERRORS as error:
            problems.append(f'{provider} https://{host}{path}: {type(error).__name__}: {error}')
            return None, {}

    def redirects(provider, host, path, statuses, to):
        status, headers = get(provider, host, path)
        location = urljoin(f'https://{host}{path}', headers.get('location', ''))
        if status is not None and (status not in statuses or location != to):
            problems.append(f'{provider} https://{host}{path}: HTTP {status} to {location!r}; expected {to}')

    for entry in entries:
        if entry['stage'] not in stages:
            continue
        host, path, app, static = entry['host'], entry['path'], entry['app'], entry['kind'] == 'static'
        providers = PROVIDERS if static else ['netlify_target']  # A function host is on Netlify only.
        for provider in providers:
            redirects(provider, host, '/', {301, 302, 307, 308}, f'https://{host}{path}')
            redirects(provider, host, '/privacy/', {301, 308}, f'{app_hosts.SITE}/privacy/')
            redirects(provider, host, '/play/fairground/', {301, 308}, f'{app_hosts.SITE}/play/fairground/')
            try:  # The root: functions answer plain HTTP on their own paths, as on www (browsers never send it).
                location = https_location(C[provider], host, '/')
            except NETWORK_ERRORS as error:
                location = f'{type(error).__name__}: {error}'
            if location != f'https://{host}/':
                problems.append(f'{provider} http://{host}/: {location}')
        if static:
            for page in (path, f'/move/{app}/receive/'):
                responses = {provider: get(provider, host, page) for provider in PROVIDERS}
                if all(status is not None for status, _ in responses.values()):
                    problems += header_problems(f'https://{host}{page}', declared(blocks, page), responses)
            status, _ = get('netlify_target', host, '/mail/')  # Functions run before _redirects; the gate stops them.
            if status is not None and status != 404:
                problems.append(f'netlify_target https://{host}/mail/: HTTP {status}; the inbox function must be 404 on another app host')
        else:
            status, headers = get('netlify_target', host, path)
            policy = headers.get('content-security-policy', '')
            if status is not None and (status != 200 or "script-src 'sha256-" not in policy or 'strict-transport-security' not in headers):
                problems.append(f'netlify_target https://{host}{path}: HTTP {status}, CSP {policy!r}; expected the inbox page with its own policy and HSTS')
        if entry['stage'] == 'live':
            if static:
                for provider in PROVIDERS:
                    redirects(provider, C['hostname'], path, {302}, f'{app_hosts.SITE}/move/{app}/')
            else:
                redirects('netlify_target', C['hostname'], path, {308}, f'https://{host}{path}')
    return problems


def checked_headers(attempts=3, wait=20):
    """Live header and HTTPS problems, retried: edge-rule changes and the network can take a moment to settle."""
    for attempt in range(attempts):
        problems = live_header_problems() + app_host_problems(stages=('live',))
        if not problems or attempt == attempts - 1:
            return problems
        time.sleep(wait)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--headers', action='store_true')
    parser.add_argument('--app-hosts', action='store_true', help='check the app hosts past "off" in hosting.json')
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
    if args.app_hosts:
        problems = app_host_problems()
        if problems:
            raise SystemExit('App host problems:\n' + '\n'.join(problems))
        print('App hosts:', ', '.join(f"{e['host']} ({e['stage']})" for e in app_hosts.hosts() if e['stage'] != 'off') or 'all off')


if __name__ == '__main__':
    main()
