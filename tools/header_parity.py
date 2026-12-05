"""Keep the Bunny copy's response headers in step with public/_headers, which Bunny does not read.

Scoped CSPs have their own modules (*_csp.py). This one mirrors the remaining headers and describes which
_headers lines are set by the base Bunny rules created when the pull zone was set up.
"""
import copy
from fnmatch import fnmatchcase
from jobs_csp import make_rule

# (_headers path, header): created and updated on Bunny by parity_rules() on every deploy.
MIRRORED = [
    ('/*', 'Strict-Transport-Security'),
    ('/play/take-home-check/*', 'Referrer-Policy'),
    ('/play/evolve-health/*', 'Referrer-Policy'),
    ('/health.json', 'Cache-Control'),
    ('/wallet-setup/*', 'Cache-Control'),
    ('/play/evolve-hosting/*', 'Cache-Control'),
    ('/play/evolve-llm/preview/*', 'Cache-Control'),
    ('/play/offer-compare/*', 'X-Robots-Tag'),
]
# Set by the base Bunny edge rules from the pull zone's setup, which deploys do not change. Changing one of
# these _headers lines needs the same change in the Bunny dashboard; check_delivery.py --headers shows drift.
MANUAL = {
    ('/*', 'X-Content-Type-Options'), ('/*', 'Referrer-Policy'), ('/*', 'X-Frame-Options'),
    ('/*', 'Content-Security-Policy'), ('/play/*', 'Content-Security-Policy'),
    ('/play/fairground/*', 'Content-Security-Policy'),
}


def parse_headers(text):
    """Netlify _headers as [(path, {header: value})], in file order."""
    blocks = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        if line[0].isspace():
            name, value = line.split(':', 1)
            blocks[-1][1][name.strip()] = value.strip()
        else:
            blocks.append((line.strip(), {}))
    return blocks


def declared(blocks, url_path):
    """Headers Netlify serves for a path: each header comes from the last matching block that sets it."""
    headers = {}
    for pattern, values in blocks:
        if fnmatchcase(url_path, pattern):
            headers.update(values)
    return headers


def parity_rules(zone, headers):
    """Builds every rule before returning any, so a bad template or _headers stops the deploy before a write."""
    values = dict(parse_headers(headers))
    working = copy.deepcopy(zone)
    rules = []
    for path, header in MIRRORED:
        value = values.get(path, {}).get(header)
        if not value:
            raise RuntimeError(f'{path} no longer sets {header} in _headers; update header_parity.MIRRORED')
        scope = '/' if path == '/*' else path.rstrip('*')
        rule = make_rule(working, value, scope=scope, header=header,
                         description=f'Mirror _headers {header} for {path}')
        rules.append(rule)
        if 'Guid' not in rule:
            working.setdefault('EdgeRules', []).append(rule)
    return rules
