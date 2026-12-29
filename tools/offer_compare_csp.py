"""Mirror the Offer comparator page policy onto Bunny so a failover serves the same CSP."""
from jobs_csp import make_rule

DESCRIPTION = 'Offer comparator same-origin-only policy'


def offer_compare_rule(zone, headers):
    block = headers.split('/play/offer-compare/*\n', 1)[1].split('\n\n', 1)[0]
    policy = next(line.split(':', 1)[1].strip() for line in block.splitlines()
                  if line.strip().startswith('Content-Security-Policy:'))
    return make_rule(zone, policy, slug='offer-compare', description=DESCRIPTION)
