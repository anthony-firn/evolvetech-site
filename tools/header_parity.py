"""Keep the Bunny copy's response headers in step with public/_headers, which Bunny does not read.

Scoped CSPs have their own modules (*_csp.py). This one mirrors the remaining headers and describes which
_headers lines are set by the base Bunny rules created when the pull zone was set up.
"""
import copy
from fnmatch import fnmatchcase
import hashlib
import re
from hosting import CONFIG, chunks
from jobs_csp import make_rule

# Descriptions of the rules parity_rules() makes start with this; tools/deploy.py deletes a rule that starts with it
# once nothing makes it any more.
RULE_PREFIX = 'Mirror _headers '
URL_TRIGGER, MATCH_ANY, SET_RESPONSE_HEADER = 0, 0, 5  # Bunny edge-rule enums (api.bunny.net, AddOrUpdate edge rule)
# (_headers path, header): created and updated on Bunny by parity_rules() on every deploy. Paths that set a header to
# the same value share one rule (Bunny allows 50 rules per pull zone); see groups().
MIRRORED = [
    ('/*', 'Strict-Transport-Security'),
    ('/play/take-home-check/*', 'Referrer-Policy'),
    ('/play/evolve-health/*', 'Referrer-Policy'),
    ('/play/evolve-drive/*', 'Referrer-Policy'),
    ('/health.json', 'Cache-Control'),
    ('/play/emergence/cad/data/tt_motor_controller.LICENSE', 'Content-Type'),  # no extension a host knows as text
    ('/play/open-case-law/LICENSE', 'Content-Type'),
    ('/play/de111/vendor/pdf-lib-LICENSE.md', 'Content-Type'),  # .md may be served as markdown or a download
    ('/play/de221/vendor/pdf-lib-LICENSE.md', 'Content-Type'),
    ('/play/probate/vendor/pdf-lib-LICENSE.md', 'Content-Type'),
    ('/wallet-setup/*', 'Cache-Control'),
    ('/play/evolve-hosting/*', 'Cache-Control'),
    ('/play/evolve-llm/preview/*', 'Cache-Control'),
    ('/play/offer-compare/*', 'X-Robots-Tag'),
    # Site-wide first, then the per-app exceptions: a new rule gets the next order index and Bunny lets the later rule
    # win, so each app's Permissions-Policy replaces the site-wide one, as the more specific _headers block does.
    ('/*', 'Permissions-Policy'),
    ('/*', 'Cross-Origin-Opener-Policy'),
    ('/play/fairground/*', 'Permissions-Policy'),
    ('/play/evolve-health/*', 'Permissions-Policy'),
    ('/play/evolve-drive/*', 'Permissions-Policy'),
    ('/play/emberwake/*', 'Permissions-Policy'),
    # The data-move pages (tools/app_hosts.py). The receiving page is opened by www's page in a window and must keep
    # window.opener to answer it, so its COOP is unsafe-none (after the site-wide COOP, which it replaces).
    ('/move/*', 'Content-Security-Policy'),
    ('/move/*', 'Referrer-Policy'),
    ('/move/*', 'X-Robots-Tag'),
    ('/move/evolve-drive/receive/*', 'Cross-Origin-Opener-Policy'),
    ('/move/evolve-health/receive/*', 'Cross-Origin-Opener-Policy'),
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


def groups(values):
    """MIRRORED as [(header, value, [paths])], one per Bunny rule: specific paths that set a header to the same value
    share a rule, in the place of the first of them. A site-wide /* entry keeps a rule of its own, so it still comes
    before every exception to it. values is dict(parse_headers(_headers))."""
    found = {}
    for path, header in MIRRORED:
        value = values.get(path, {}).get(header)
        if not value:
            raise RuntimeError(f'{path} no longer sets {header} in _headers; update header_parity.MIRRORED')
        found.setdefault((header, value, path == '/*'), []).append(path)
    return [(header, value, paths) for (header, value, _), paths in found.items()]


def description(header, value, paths):
    """A rule for one path is named by its path, as before rules were shared. A shared rule is named by its value, so
    adding a path to it keeps the same rule; a long value is named by its hash."""
    if len(paths) == 1:
        return f'{RULE_PREFIX}{header} for {paths[0]}'
    shown = value if len(value) <= 40 else 'sha256 ' + hashlib.sha256(value.encode()).hexdigest()[:12]
    return f'{RULE_PREFIX}{header}: {shown}'


def scope(path):
    return '/' if path == '/*' else path.rstrip('*')


def mirror_rule(zone, header, value, paths):
    """One rule setting header to value for every path. A shared rule's patterns are rebuilt from the template on every
    deploy (make_rule keeps an existing rule's patterns), so they follow MIRRORED; Bunny's 5 patterns per trigger are
    kept by matching any of several triggers."""
    name = description(header, value, paths)
    if len(paths) == 1:
        return make_rule(zone, value, scope=scope(paths[0]), header=header, description=name)
    rules = zone.get('EdgeRules', [])
    existing = next((rule for rule in rules if rule.get('Description') == name), None)
    # Every copy is left out (a second one, from an interrupted deploy, is deleted by tools/deploy.py), so make_rule
    # builds each part from the template.
    fresh = {**zone, 'EdgeRules': [rule for rule in rules if rule.get('Description') != name]}
    parts = [make_rule(fresh, value, scope=scope(path), header=header, description=name) for path in paths]
    if any(len(part['Triggers']) != 1 or part['Triggers'][0].get('Type', URL_TRIGGER) != URL_TRIGGER
           or part['Triggers'][0].get('PatternMatchingType', MATCH_ANY) != MATCH_ANY for part in parts):
        raise RuntimeError(f'{name}: a shared rule needs the Fairground template to have one URL trigger that matches '
                           'any of its patterns')
    patterns = list(dict.fromkeys(pattern for part in parts for pattern in part['Triggers'][0]['PatternMatches']))
    rule = parts[0]
    rule.update(TriggerMatchingType=MATCH_ANY,
                Triggers=[{**rule['Triggers'][0], 'PatternMatches': chunk} for chunk in chunks(patterns)])
    if existing:
        rule.update(Guid=existing['Guid'], OrderIndex=existing.get('OrderIndex', 0))
    return rule


def parity_rules(zone, headers):
    """Builds every rule before returning any, so a bad template or _headers stops the deploy before a write."""
    working = copy.deepcopy(zone)
    built, rules = groups(dict(parse_headers(headers))), []
    for header, value, paths in built:
        rule = mirror_rule(working, header, value, paths)
        rules.append(rule)
        if 'Guid' not in rule:
            working.setdefault('EdgeRules', []).append(rule)
    # Bunny lets the later rule win, so an app exception at or below its site-wide rule's index is overridden. That
    # happens if the site-wide rule is deleted and recreated (it gets the next index) or moved in the dashboard.
    site_wide = {header: rule['OrderIndex'] for (header, _, paths), rule in zip(built, rules) if paths == ['/*']}
    overridden = [f'{" ".join(paths)} {header}' for (header, _, paths), rule in zip(built, rules)
                  if paths != ['/*'] and header in site_wide and rule['OrderIndex'] <= site_wide[header]]
    if overridden:
        raise RuntimeError(f'Bunny: the site-wide rule would override {overridden}. Delete those rules in the Bunny '
                           'dashboard (pull zone, Edge Rules) and deploy again; they are recreated after it.')
    return rules


def matches(rule, url):
    """Whether a Bunny edge rule's URL triggers match url: * matches anything (? is literal); a trigger matches any
    (0), all (1) or none (2) of its patterns, and the rule any, all or none of its triggers."""
    combine = {0: any, 1: all, 2: lambda found: not any(found)}
    hit = lambda pattern: re.fullmatch('.*'.join(map(re.escape, pattern.split('*'))), url) is not None
    return combine[rule.get('TriggerMatchingType', 0)](
        combine[trigger.get('PatternMatchingType', 0)]([hit(p) for p in trigger.get('PatternMatches') or []])
        for trigger in rule.get('Triggers') or [])


def bunny_headers(rules, path, blocks):
    """The headers the Bunny copy serves for path: the base rules' (MANUAL, as _headers gives them), then each rule
    that sets a response header, in order index order, the later one winning. rules leaves out the base rules; a rule
    with a trigger other than a URL one cannot be modelled and is left out too."""
    headers = {}
    for pattern, values in blocks:
        if fnmatchcase(path, pattern):
            headers.update({name: value for name, value in values.items() if (pattern, name) in MANUAL})
    url = f"https://{CONFIG['hostname']}{path}"
    for rule in sorted(rules, key=lambda rule: rule.get('OrderIndex', 0)):
        if any(trigger.get('Type', URL_TRIGGER) != URL_TRIGGER for trigger in rule.get('Triggers') or []) \
                or not matches(rule, url):
            continue
        for action in [rule, *(rule.get('ExtraActions') or [])]:
            if action.get('ActionType') == SET_RESPONSE_HEADER:
                headers[action.get('ActionParameter1')] = action.get('ActionParameter2')
    return headers


def header_problems(rules, headers):
    """Where the Bunny copy, with these rules, would serve other headers than Netlify does from _headers, checked for
    each _headers block's path: [] when nowhere. Catches a rule that overrides another's header by its order."""
    blocks = parse_headers(headers)
    paths = sorted({block.replace('*', end) for block, _ in blocks for end in ('', 'index.html', 'x/index.html')})
    problems = []
    for path in paths:
        bunny, netlify = bunny_headers(rules, path, blocks), declared(blocks, path)
        wrong = sorted(name for name in set(bunny) | set(netlify) if bunny.get(name) != netlify.get(name))
        if wrong:
            problems.append(f'{path}: Bunny would serve other {", ".join(wrong)} than _headers')
    return problems
