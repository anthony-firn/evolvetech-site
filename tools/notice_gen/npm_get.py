"""Fetch npm tarballs from registry.npmjs.org, check dist.integrity, extract every regular file (data only).
usage: npm_get.py OUTDIR name@version ...   -> OUTDIR/<name with / as __>@<version>/package/... and meta.json"""
import base64, hashlib, io, json, os, sys, tarfile, urllib.request
out = sys.argv[1]
UA = {'User-Agent': 'license-notice-check (generic client)'}
def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read()
for spec in sys.argv[2:]:
    name, ver = spec.rsplit('@', 1)
    d = os.path.join(out, f'{name.replace("/", "__")}@{ver}')
    if os.path.exists(os.path.join(d, 'meta.json')):
        continue
    meta = json.loads(get(f'https://registry.npmjs.org/{name.replace("/", "%2F")}/{ver}'))
    url, integ = meta['dist']['tarball'], meta['dist'].get('integrity', '')
    data = get(url)
    algo, _, want = integ.partition('-')
    ok = base64.b64encode(hashlib.new(algo, data).digest()).decode() == want
    if not ok:
        print(spec, 'INTEGRITY MISMATCH'); continue
    tf = tarfile.open(fileobj=io.BytesIO(data))
    n = 0
    for m in tf.getmembers():
        if not m.isfile() or '..' in m.name.split('/') or m.name.startswith('/'):
            continue
        dest = os.path.join(d, m.name)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, 'wb') as f:
            f.write(tf.extractfile(m).read())
        n += 1
    json.dump({'tarball': url, 'integrity': integ, 'sha256': hashlib.sha256(data).hexdigest(), 'files': n,
               'license': meta.get('license'), 'repository': meta.get('repository'), 'gitHead': meta.get('gitHead')},
              open(os.path.join(d, 'meta.json'), 'w'), indent=1)
    print(spec, 'ok', n, 'files', meta.get('license'))
