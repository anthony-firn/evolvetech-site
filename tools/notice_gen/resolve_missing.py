"""For crates whose package lacks a license file for the license used, look in the crate's GitHub repository at the
commit its .cargo_vcs_info.json names: the crate's own folder, then each parent up to the repository root.

usage: resolve_missing.py CRATES_DIR CLOSURE.json ...   (looks only at crates with no license file for the license used)
Writes CRATES_DIR/<crate>/repo.json and the files it found as CRATES_DIR/<crate>/repo__<path with / as __>.
"""
import hashlib, json, re, subprocess, sys, tomllib, urllib.request
from pathlib import Path
sys.path.insert(0, __file__.rsplit('/', 1)[0])
import licsel
cd = Path(sys.argv[1])
UA = {'User-Agent': 'license-notice-check (generic client)'}
LIC = re.compile(r'licen[cs]e|copying|copyright|notice|unlicense', re.I)
def gh(path):
    r = subprocess.run(['gh', 'api', path], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 else None
crates = {(r['name'], r['version']): r for path in sys.argv[2:] for r in json.loads(Path(path).read_text())['crates']
          if (r['source'] or '').startswith('registry+')}
for (name, version), r in sorted(crates.items()):
    d = cd/f'{name}-{version}'
    if (d/'repo.json').exists() or not licsel.select(str(d), r['license'], r['license_file'])['missing']:
        continue
    toml = tomllib.loads((d/'Cargo.toml').read_text())['package']
    repo = toml.get('repository', '') or ''
    vcs = json.loads((d/'.cargo_vcs_info.json').read_text()) if (d/'.cargo_vcs_info.json').exists() else None
    m = re.match(r'https?://github\.com/([^/]+)/([^/#?]+?)(?:\.git)?/?$', repo.split('/tree/')[0])
    out = {'repository': repo, 'vcs': vcs, 'found': []}
    if m and vcs:
        owner, rname = m.groups(); sha = vcs['git']['sha1']; sub = vcs.get('path_in_vcs', '')
        dirs = [sub]
        while sub:
            sub = sub.rsplit('/', 1)[0] if '/' in sub else ''
            dirs.append(sub)
        for dd in dirs:
            listing = gh(f'repos/{owner}/{rname}/contents/{dd}?ref={sha}')
            if not isinstance(listing, list):
                out.setdefault('errors', []).append(f'list {dd!r} failed'); continue
            for f in listing:
                if f['type'] == 'file' and LIC.search(f['name']) and not re.search(r'\.(rs|toml|json|ya?ml|py|sh)$', f['name']):
                    url = f'https://raw.githubusercontent.com/{owner}/{rname}/{sha}/{f["path"]}'
                    body = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
                    local = 'repo__' + f['path'].replace('/', '__')
                    (d/local).write_bytes(body)
                    out['found'].append({'path': f['path'], 'dir': dd, 'url': url, 'file': local, 'sha256': hashlib.sha256(body).hexdigest(),
                                         'ids': sorted(licsel.classify(body.decode('utf-8', 'replace')))})
            if out['found']:
                break
    (d/'repo.json').write_text(json.dumps(out, indent=1))
    print(name, version, repo, 'vcs' if vcs else 'NO-VCS', [(f['path'], f['ids']) for f in out['found']], out.get('errors', ''))
