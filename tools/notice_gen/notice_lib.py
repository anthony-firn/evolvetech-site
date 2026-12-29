"""Shared pieces for writing the Rust apps' notices into tools/third_party_sources.json (see gen_app.py)."""
import hashlib, json, shutil, tomllib
from pathlib import Path
import crate_texts as ct, licsel

DL = ct.DL
RUST = '1.91.1'
RUSTC = 'ed61e7d7e242494fb7057f2657300d9e77bb4fcb'
RUST_RAW = f'https://raw.githubusercontent.com/rust-lang/rust/{RUST}'


class Data:
    def __init__(self, repo):
        self.repo = Path(repo)
        self.J = self.repo/'tools/third_party_sources.json'
        self.T = self.repo/'tools/third_party'
        self.d = json.loads(self.J.read_text())
        self.by_sha = {}
        for f in self.T.rglob('*'):
            if f.is_file():
                self.by_sha.setdefault(hashlib.sha256(f.read_bytes()).hexdigest(), f.relative_to(self.T).as_posix())

    def text(self, key, body, file, **entry):
        """Add (or keep) a text; identical bodies share one file. Returns key."""
        sha = hashlib.sha256(body).hexdigest()
        if key in self.d['texts']:
            assert self.d['texts'][key]['sha256'] == sha, key
            return key
        rel = self.by_sha.get(sha)
        if rel is None:
            rel = file
            (self.T/rel).parent.mkdir(parents=True, exist_ok=True)
            assert not (self.T/rel).exists(), rel
            (self.T/rel).write_bytes(body)
            self.by_sha[sha] = rel
        self.d['texts'][key] = {'file': rel, **{k: v for k, v in entry.items() if v is not None}, 'sha256': sha}
        return key

    def save(self):
        """Write the JSON, dropping texts no notice uses any more (and their files, unless another text shares them)."""
        used = {p['text'] for n in self.d['notices'].values() for p in n['parts'] if isinstance(p, dict) and 'text' in p}
        for key in [k for k in self.d['texts'] if k not in used]:
            file = self.d['texts'].pop(key)['file']
            if all(t['file'] != file for t in self.d['texts'].values()):
                (self.T/file).unlink()
        self.J.write_text(json.dumps(self.d, indent=1, ensure_ascii=True) + '\n')


SPDX = {'MIT': 'MIT License', 'MPL-2.0': 'Mozilla Public License 2.0'}


def crate_rows(path):
    return [r for r in json.loads(Path(path).read_text())['crates'] if (r['source'] or '').startswith('registry+')]


def add_crates(data, rows):
    """Texts for registry crates; returns {(name, version): [keys]} and {standard id: [(crate, authors, repo)]}."""
    keys, standard = {}, {}
    for r in rows:
        ks = []
        for f in ct.crate_files(r):
            if 'standard' in f:
                lid = f['standard']
                body = ct.fetched(f'gh/spdx/{lid}.txt', f'{ct.SPDX}/{lid}.txt')
                k = data.text(f'spdx-{lid}', body, f'spdx-{ct.SPDX_TAG[1:]}-{lid}.txt',
                              title=f'{SPDX[lid]} (standard text, SPDX License List {ct.SPDX_TAG[1:]})',
                              source=f'{ct.SPDX}/{lid}.txt',
                              note='The standard text, for packages that have no license file in their package or repository.')
                standard.setdefault(lid, []).append((f['crate'], f['authors'], f['repository']))
                ks.append(k)
                continue
            base = f['key'][len(f"{r['name']}-{r['version']}-"):]
            ks.append(data.text(f['key'], f['body'], f"crates/{f['key']}", title=f['title'], source=f['source'],
                                member=f.get('member'), archive_sha256=f.get('archive_sha256'), note=f.get('note')))
        keys[(r['name'], r['version'])] = ks
    return keys, standard


def table(rows, chosen_of):
    lines = []
    for r in sorted(rows, key=lambda r: (r['name'], r['version'])):
        expr = r['license'] or 'see its license file'
        left = f"  {r['name']} {r['version']}"
        line = left.ljust(46) + ' ' + expr
        used = chosen_of(r)
        if ' OR ' in expr or '/' in expr:
            line += f'  (used: {used})'
        if r['proc_macro']:
            line += '  [procedural macro]'
        if r.get('origin'):
            line += f"  [{r['origin']}]"
        lines.append(line)
    return lines


def chosen_of(r):
    d = ct.CR/f"{r['name']}-{r['version']}"
    s = licsel.select(d, r['license'], r.get('license_file'))
    if s['missing'] and (d/'repo.json').exists():
        found = json.loads((d/'repo.json').read_text())['found']
        avail = set().union(*(set(f['ids']) for f in found)) if found else set()
        return ' AND '.join(licsel.choose(licsel.parse(r['license']), avail))
    return ' AND '.join(s['chosen'])


def text_parts(data, keys, order):
    """Parts for the crates' texts, identical texts next to each other (they then share a heading)."""
    groups = {}
    for crate in order:
        for k in keys[crate]:
            groups.setdefault(data.d['texts'][k]['file'], []).append(k)
    seen, parts = set(), []
    for crate in order:
        for k in keys[crate]:
            f = data.d['texts'][k]['file']
            if f in seen:
                continue
            seen.add(f)
            parts += [{'text': x} for x in dict.fromkeys(groups[f])]
    return parts


def std_rows():
    lock = tomllib.loads(ct.fetched('rust/library_Cargo.lock', f'{RUST_RAW}/library/Cargo.lock').decode())
    want = ['cfg-if', 'dlmalloc', 'hashbrown', 'libc', 'rustc-demangle']
    rows = []
    for p in lock['package']:
        if p['name'] in want:
            toml = tomllib.loads((ct.CR/f"{p['name']}-{p['version']}"/'Cargo.toml').read_text())['package']
            rows.append({'name': p['name'], 'version': p['version'], 'source': p['source'], 'checksum': p['checksum'],
                         'license': toml['license'], 'license_file': None, 'proc_macro': False})
    assert len(rows) == len(want)
    return sorted(rows, key=lambda r: r['name'])


def rust_std(data):
    """Parts for the Rust standard library compiled into every Rust wasm here (rustc 1.91.1)."""
    k_mit = data.text('rust-1.91.1-LICENSE-MIT', ct.fetched('rust/LICENSE-MIT', f'{RUST_RAW}/LICENSE-MIT'), 'rust-1.91.1-LICENSE-MIT',
                      title='Rust 1.91.1 standard library (MIT License)',
                      source=f'https://raw.githubusercontent.com/rust-lang/rust/{RUST}/LICENSE-MIT',
                      note=f'Tag {RUST} is commit {RUSTC}; every Rust wasm here contains the path /rustc/{RUSTC}/.')
    k_uni = data.text('rust-1.91.1-Unicode-3.0', ct.fetched('rust/Unicode-3.0.txt', f'{RUST_RAW}/LICENSES/Unicode-3.0.txt'), 'rust-1.91.1-Unicode-3.0.txt',
                      title="Rust 1.91.1 core library's Unicode tables (Unicode License v3)",
                      source=f'https://raw.githubusercontent.com/rust-lang/rust/{RUST}/LICENSES/Unicode-3.0.txt',
                      note=("COPYRIGHT-library.html of Rust 1.91.1 lists library/core/src/unicode/unicode_data.rs under "
                            "Unicode-3.0, Copyright 1991-2024 Unicode, Inc."))
    rows = std_rows()
    keys, standard = add_crates(data, rows)
    assert not standard
    names = ', '.join(f"{r['name']} {r['version']}" for r in rows)
    parts = [
        (f"The Rust standard library, from Rust {RUST} (commit {RUSTC[:10]}): Copyright (c) The Rust Project Contributors, "
         "available under the MIT License or the Apache License 2.0 and used here under the MIT License, below. Its "
         "Unicode tables (library/core/src/unicode/unicode_data.rs) are derived from Unicode data, Copyright 1991-2024 "
         "Unicode, Inc., under the Unicode License v3, below. On wasm32-unknown-unknown the standard library also "
         f"contains code from these crates, at the versions in Rust {RUST}'s library/Cargo.lock: {names} (dlmalloc is its "
         "memory allocator); each is available under MIT OR Apache-2.0 and used here under the MIT License, and their "
         "license files follow. Rust lists every notice of its standard library in COPYRIGHT-library.html, which comes "
         "with each Rust release."),
        {'text': k_mit}, {'text': k_uni}, *text_parts(data, keys, [(r['name'], r['version']) for r in rows])]
    return parts


def standard_paragraphs(standard):
    out = {}
    for lid, crates in standard.items():
        by = {}
        for crate, authors, repo in crates:
            by.setdefault((tuple(authors), repo.rstrip('/') if repo else None), []).append(crate)
        bits = []
        for (authors, repo), cs in by.items():
            who = ' and '.join(authors) if authors else 'nobody'
            bits.append(f"{', '.join(cs)} (repository {repo}; its Cargo.toml names as authors: {who})")
        placeholder = " Its copyright line is the SPDX template's placeholder." if lid == 'MIT' else ''
        one = len(crates) == 1
        out[lid] = ((f"This package has no license file in its crates.io package or in its repository at the commit it was "
                     f"published from, and its Cargo.toml gives the license as {lid}: " if one else
                     f"These packages have no license file in their crates.io package or in their repository at the commit "
                     f"they were published from, and their Cargo.toml gives the license as {lid}: ") + f"{'; '.join(bits)}. The "
                    f"text below is the standard {SPDX[lid]} text from the SPDX License List {ct.SPDX_TAG[1:]}.{placeholder}")
    return out


def mpl_lines(rows, chosen):
    out = []
    for r in sorted(rows, key=lambda r: (r['name'], r['version'])):
        if 'MPL-2.0' in chosen(r):
            toml = tomllib.loads((ct.CR/f"{r['name']}-{r['version']}"/'Cargo.toml').read_text())['package']
            out.append(f"  {r['name']} {r['version']}: {ct.STATIC}/{r['name']}/{r['name']}-{r['version']}.crate"
                       + (f" (repository: {toml['repository'].rstrip('/')})" if toml.get('repository') else ''))
    return out


LICENSE_NAMES = {'MIT': 'MIT License', 'Apache-2.0': 'Apache License 2.0', 'Unlicense': 'The Unlicense', 'ISC': 'ISC License',
                 'BSD-3-Clause': 'BSD 3-Clause License', 'BSD-2-Clause': 'BSD 2-Clause License', '0BSD': 'BSD Zero Clause License'}


def npm_text(data, name, version, member='LICENSE', licence=None, note=None, key=None):
    """A file from an npm package's registry tarball (fetched and integrity-checked by npm_get.py)."""
    d = DL/'npm'/f"{name.replace('/', '__')}@{version}"
    meta = json.loads((d/'meta.json').read_text())
    licence = licence or meta['license']
    base = name.lstrip('@').replace('/', '-')
    key = key or f'{base}-{version}-{member.replace("/", "-")}'
    return data.text(key, (d/'package'/member).read_bytes(), f'{base}-{version}-{member.replace("/", "-")}',
                     title=f'{name} {version} ({LICENSE_NAMES.get(licence, licence)})', source=meta['tarball'],
                     member=f'package/{member}', note=note)
