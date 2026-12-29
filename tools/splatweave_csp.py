"""Mirror Splatweave's browser policies on the Bunny copy, and let the maker read its runtime from Bunny.

The tools (/play/splatweave/*) load only their own files: WebAssembly (the trainer) and module workers. The viewer reads
a visitor's file from their disk and sends nothing anywhere. The maker (/play/splatweave/make/*) also connects, after
the visitor presses Make it, to the site's Bunny host for ONNX Runtime's WebAssembly file, to Hugging Face for the
models the visitor agrees to (redirected to *.hf.co), and, only when a phone pairs with its owner's computer, to four
public Nostr relays. It shows the pictures it makes from blob: URLs, as PNGs it stamps with Content Credentials in the
page. Its rule is scoped to that folder and ordered after the tools' rule.

The runtime file (bunny-only/ in this repository) is on Bunny alone, so the maker fetches it from the Bunny host,
another origin: RUNTIME_CORS lets any page read it. It is not in public/_headers because Netlify never has the file.
"""
from jobs_csp import make_rule

DESCRIPTION = 'Splatweave tools policy'
MAKER_DESCRIPTION = 'Splatweave maker policy (runtime, model downloads, phone pairing)'
RUNTIME_SCOPE = '/play/splatweave/make/ort/'
RUNTIME_CORS = 'Splatweave maker runtime CORS (Bunny only)'


def splatweave_policy(headers, path='/play/splatweave/*'):
    block = headers.split(path + '\n', 1)[1].split('\n\n', 1)[0]
    return next(line.split(':', 1)[1].strip() for line in block.splitlines()
                if line.strip().startswith('Content-Security-Policy:'))


def splatweave_rule(zone, headers):
    return make_rule(zone, splatweave_policy(headers), slug='splatweave', description=DESCRIPTION)


def maker_rule(zone, headers):
    return make_rule(zone, splatweave_policy(headers, '/play/splatweave/make/*'), slug='splatweave-make',
                     scope='/play/splatweave/make/', description=MAKER_DESCRIPTION)


def runtime_cors_rule(zone, headers):
    return make_rule(zone, '*', slug='splatweave-runtime', scope=RUNTIME_SCOPE, description=RUNTIME_CORS,
                     header='Access-Control-Allow-Origin')
