"""Download each registry crate named in closure files from static.crates.io, check its SHA-256 against Cargo.lock's
checksum, and keep only its license-like files, Cargo.toml and .cargo_vcs_info.json.

usage: fetch_crates.py OUTDIR CLOSURE.json ...   (also accepts lines "name version checksum" in a .txt file)
"""
import hashlib, io, json, os, re, sys, tarfile, urllib.request
from concurrent.futures import ThreadPoolExecutor

out = sys.argv[1]
UA = {'User-Agent': 'license-notice-check (generic client)'}
CODE = re.compile(r'\.(rs|c|cc|cpp|h|hpp|py|js|mjs|ts|json|toml|ya?ml|sh|s|asm|go|java|pl|in|cmake|bat|ps1|wgsl|glsl|proto|svg|png|ttf|bin)$', re.I)
LIC = re.compile(r'licen[cs]e|copying|copyright|notice|patents|unlicense', re.I)

def wanted(name):
    base = name.rsplit('/', 1)[-1]
    parts = name.split('/')
    if base in ('Cargo.toml', '.cargo_vcs_info.json') and len(parts) == 2:
        return True
    if any(p.lower() in ('licenses', 'license') for p in parts[1:-1]):
        return not CODE.search(base)
    return bool(LIC.search(base)) and not CODE.search(base)

def get(name, version, checksum):
    d = os.path.join(out, f'{name}-{version}')
    if os.path.exists(os.path.join(d, 'meta.json')):
        return name, version, 'cached'
    url = f'https://static.crates.io/crates/{name}/{name}-{version}.crate'
    data = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read()
    sha = hashlib.sha256(data).hexdigest()
    if sha != checksum:
        return name, version, f'CHECKSUM MISMATCH {sha} != {checksum}'
    os.makedirs(d, exist_ok=True)
    tf = tarfile.open(fileobj=io.BytesIO(data))
    kept, total = [], 0
    for m in tf.getmembers():
        if not m.isfile():
            continue
        total += 1
        if wanted(m.name) and m.size < 2_000_000:
            body = tf.extractfile(m).read()
            safe = m.name.split('/', 1)[1].replace('/', '__')
            with open(os.path.join(d, safe), 'wb') as f:
                f.write(body)
            kept.append({'member': m.name, 'file': safe, 'size': m.size, 'sha256': hashlib.sha256(body).hexdigest()})
    json.dump({'url': url, 'sha256': sha, 'bytes': len(data), 'files': total, 'kept': kept}, open(os.path.join(d, 'meta.json'), 'w'), indent=1)
    return name, version, f'ok {len(kept)} kept of {total}'

todo = {}
for path in sys.argv[2:]:
    if path.endswith('.json'):
        for r in json.load(open(path))['crates']:
            if r['source'] and r['source'].startswith('registry+'):
                todo[(r['name'], r['version'])] = r['checksum']
    else:
        for line in open(path):
            if line.strip():
                n, v, c = line.split()
                todo[(n, v)] = c
with ThreadPoolExecutor(6) as ex:
    for n, v, status in ex.map(lambda k: get(k[0], k[1], todo[k]), sorted(todo)):
        if status != 'cached':
            print(n, v, status)
print(len(todo), 'crates')
