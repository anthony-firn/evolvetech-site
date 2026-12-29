"""Mirror the Take-home check page policy onto Bunny so a failover serves the same CSP."""
from jobs_csp import make_rule

DESCRIPTION = 'Take-home check GitHub-read policy'


def take_home_rule(zone, headers):
    block = headers.split('/play/take-home-check/*\n', 1)[1].split('\n\n', 1)[0]
    policy = next(line.split(':', 1)[1].strip() for line in block.splitlines()
                  if line.strip().startswith('Content-Security-Policy:'))
    return make_rule(zone, policy, slug='take-home-check', description=DESCRIPTION)
