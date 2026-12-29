"""Mirror Evolve Drive's browser policy on the Bunny copy.

The app talks to storage nodes chosen by each person (any https: origin, or a node on their own computer at
localhost) and enforces Trusted Types with one policy, evolve-script-worker, which only names its Scripts worker.
header_parity.py mirrors its Referrer-Policy.
"""
from jobs_csp import make_rule

DESCRIPTION = 'Evolve Drive encrypted drive policy'


def drive_policy(headers):
    block = headers.split('/play/evolve-drive/*\n', 1)[1].split('\n\n', 1)[0]
    return next(line.split(':', 1)[1].strip() for line in block.splitlines()
                if line.strip().startswith('Content-Security-Policy:'))


def drive_rule(zone, headers):
    return make_rule(zone, drive_policy(headers), slug='evolve-drive', description=DESCRIPTION)
