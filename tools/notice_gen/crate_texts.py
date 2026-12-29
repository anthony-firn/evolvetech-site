"""License texts for the crates compiled into a wasm: which files, from where, with what title.

crate_files(row) -> [dict(key, title, source, member, archive_sha256, body, note, ids)] for one crate (a closure row).
"""
import hashlib, json, os, re, tomllib
from pathlib import Path
import licsel

if not os.environ.get('THIRD_PARTY_CACHE'):
    raise SystemExit('set THIRD_PARTY_CACHE to the download folder described in README.md (Third-party notices)')
DL = Path(os.environ['THIRD_PARTY_CACHE']).resolve()


def fetched(rel, url):
    """The bytes of url, kept in DL/rel after the first download (the JSON's SHA-256 then pins them)."""
    local = DL/rel
    if not local.exists():
        import urllib.request
        local.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={'User-Agent': 'license-notice-check (generic client)'})
        local.write_bytes(urllib.request.urlopen(req, timeout=60).read())
    return local.read_bytes()

CR = DL/'crates'
SPDX_TAG = 'v3.29.0'
SPDX = f'https://raw.githubusercontent.com/spdx/license-list-data/{SPDX_TAG}/text'
STATIC = 'https://static.crates.io/crates'

# License files below a crate's top folder that cover code compiled from that crate (vendored code or data).
NESTED = {
    'loro-internal': ['src/diff/LICENSE'],
    'tracing-core': ['src/spin/LICENSE'],
    'regex-syntax': ['src/unicode_tables/LICENSE-UNICODE'],
    'ring': ['LICENSE', 'src/polyfill/once_cell/LICENSE-MIT', 'third_party/fiat/LICENSE'],
    'minijinja': ['src/vendor/self_cell/LICENSE'],
    'parking': ['LICENSE-THIRD-PARTY'],
}
# Repository files to add beyond the license used (code from another project inside the crate).
REPO_EXTRA = {'accesskit': ['LICENSE.chromium']}
# Packages whose crate and repository have no license file at the commit they were published from: the license's
# standard text from the SPDX License List, with the authors Cargo.toml names.
STANDARD = {'app_units', 'selectors', 'stylo', 'stylo_atoms', 'stylo_derive', 'stylo_dom', 'stylo_static_prefs',
            'stylo_traits', 'to_shmem', 'to_shmem_derive'}
# Packages with no license file whose repository keeps it somewhere the lookup by folder does not reach.
REPO_FILE = {
    'generic-btree': ('loro-dev/loro', 'LICENSE', 'published from crates/generic-btree of the loro repository at this commit'),
    'serde_columnar_derive': ('loro-dev/columnar', 'LICENSE', 'published from columnar_derive/ of the columnar repository at this commit'),
    'cookie-factory': ('rust-bakery/cookie-factory', 'LICENSES/MIT.txt', 'the repository keeps its license texts in LICENSES/ (REUSE)'),
    'priority-queue': ('garro95/priority-queue', 'MPL-2.0.txt', 'the repository root has MPL-2.0.txt and LGPL-3.0-or-later.txt'),
    'void': ('reem/rust-void', 'LICENSE-MIT', 'the package has no .cargo_vcs_info.json and the tree of tag 1.0.2 has no '
             'license file; LICENSE-MIT was added by commit ea5a2526, "Relicense to dual MIT/Apache-2.0", shown here',
             'ea5a2526d7a81ff45960525b62a3dbfd34c1703c'),
    'realfft': ('HEnquist/realfft', 'LICENSE', 'the repository had none at the commit 3.5.0 was published from; LICENSE was '
                'added by commit 9fdcf59c60, "Add MIT license file, bump version to 3.5.1", shown here',
                '9fdcf59c60c7ecacbf75774d378a068811a2e6ea'),
}
SIBLING = {'derive-deftly-macros': 'derive-deftly'}  # same repository commit, license at the repository root


def lic_name(ids, fallback):
    names = [licsel.NAMES.get(i, i) for i in sorted(ids)]
    return ', '.join(names) if names else fallback


def toml(name, version):
    return tomllib.loads((CR/f'{name}-{version}'/'Cargo.toml').read_text())['package']


def authors(name, version):
    a = toml(name, version).get('authors', [])
    return [re.sub(r'\s*<[^>]*>', '', x).strip() for x in a]


def crate_files(row):
    name, version, expr = row['name'], row['version'], row['license']
    d = CR/f'{name}-{version}'
    meta = json.loads((d/'meta.json').read_text())
    archive = f'{STATIC}/{name}/{name}-{version}.crate'
    sel = licsel.select(d, expr, row.get('license_file'))
    out = []
    def add(body, source, member, ids, note=None, key_file=None, archive_sha=None):
        base = key_file or member.rsplit('/', 1)[-1]
        e = {'key': f'{name}-{version}-{base}', 'title': f'{name} {version} ({lic_name(ids, base)})', 'source': source,
             'member': member, 'body': body, 'ids': sorted(ids)}
        if archive_sha:
            e['archive_sha256'] = archive_sha
        if note:
            e['note'] = note
        out.append(e)
    for k, _ in sel['picked']:
        body = (d/k['file']).read_bytes()
        add(body, archive, k['member'], licsel.classify(body.decode('utf-8', 'replace')), archive_sha=meta['sha256'])
    for rel in NESTED.get(name, []):
        k = next((k for k in meta['kept'] if k['member'] == f'{name}-{version}/{rel}'), None)
        assert k, (name, rel)
        if any(o['member'] == k['member'] for o in out):
            continue
        body = (d/k['file']).read_bytes()
        add(body, archive, k['member'], licsel.classify(body.decode('utf-8', 'replace')), archive_sha=meta['sha256'],
            key_file=rel.replace('/', '-'))
    if not sel['missing']:
        return out
    chosen = {licsel.base_id(c) for c in sel['chosen']}
    vcs = json.loads((d/'.cargo_vcs_info.json').read_text()) if (d/'.cargo_vcs_info.json').exists() else None
    if name in SIBLING:
        sib = SIBLING[name]
        sd = CR/f'{sib}-{version}'
        smeta = json.loads((sd/'meta.json').read_text())
        svcs = json.loads((sd/'.cargo_vcs_info.json').read_text())
        assert svcs['git']['sha1'] == vcs['git']['sha1'] and svcs['path_in_vcs'] == ''
        k = next(k for k in smeta['kept'] if re.search(r'licen[cs]e', k['file'], re.I))
        body = (sd/k['file']).read_bytes()
        add(body, f'{STATIC}/{sib}/{sib}-{version}.crate', k['member'], licsel.classify(body.decode()), archive_sha=smeta['sha256'],
            note=(f"{name} {version} has no license file. It was published from the macros/ folder of the same repository "
                  f"commit ({vcs['git']['sha1'][:10]}) as {sib} {version}, whose package holds the repository's top-level "
                  "license file, shown here."))
        return out
    if name in REPO_FILE:
        repo, path, why, *fixed = REPO_FILE[name]
        sha = fixed[0] if fixed else vcs['git']['sha1']
        url = f'https://raw.githubusercontent.com/{repo}/{sha}/{path}'
        body = fetched(f'gh/repo-files/{repo.replace("/", "__")}__{sha[:10]}__{path.replace("/", "__")}', url)
        ids = licsel.classify(body.decode())
        assert ids & chosen, (name, ids, chosen)
        add(body, url, None, ids, key_file='repo-' + path.rsplit('/', 1)[-1],
            note=f'{name} {version} has no license file in its package; this is the file in its repository ({why}).')
        return out
    if name in STANDARD:
        (lid,) = chosen
        return [{'key': f'spdx-{lid}', 'standard': lid, 'crate': f'{name} {version}', 'authors': authors(name, version),
                 'repository': toml(name, version).get('repository'), 'ids': [lid]}]
    repo = json.loads((d/'repo.json').read_text())
    found = [f for f in repo['found'] if set(f['ids']) & chosen]
    # The chosen license among those offered: MIT before Apache-2.0 and so on (licsel.PREFER), from the files found.
    avail = set().union(*(set(f['ids']) for f in repo['found']))
    pick = {licsel.base_id(c) for c in licsel.choose(licsel.parse(expr), avail)}
    found = [f for f in repo['found'] if set(f['ids']) & pick] + [f for f in repo['found'] if f['path'].rsplit('/', 1)[-1] in REPO_EXTRA.get(name, [])]
    assert found, (name, repo)
    for f in found:
        body = (d/f['file']).read_bytes()
        assert hashlib.sha256(body).hexdigest() == f['sha256']
        where = f"its repository's {f['dir'] + '/' if f['dir'] else 'top-level '}folder" 
        add(body, f['url'], None, f['ids'], key_file='repo-' + f['path'].rsplit('/', 1)[-1],
            note=(f"{name} {version} has no license file in its package; this file is in {where} at the commit its "
                  f".cargo_vcs_info.json names ({vcs['git']['sha1'][:10]}, folder {vcs.get('path_in_vcs') or '/'})."))
    return out
