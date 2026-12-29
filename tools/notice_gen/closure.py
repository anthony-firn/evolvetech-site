"""Crates compiled into one wasm: walk `cargo metadata --filter-platform wasm32-unknown-unknown` from a root package.

usage: closure.py WORKSPACE_DIR ROOT_PACKAGE OUT.json [--wasm SERVED.wasm] [cargo-metadata feature args...]

With --wasm, the target features the served file records (its target_features section, for example +simd128) are
passed to cargo as RUSTFLAGS, so dependencies under cfg(target_feature = ...) resolve as they did in that build.

Follows normal dependencies only (no build or dev dependencies). Procedural macro crates are listed, since the code
they generate is compiled in, but not descended into (their own dependencies run only inside the compiler).
Every registry crate's checksum comes from the workspace's Cargo.lock.
"""
import json, os, subprocess, sys, tomllib
from pathlib import Path


def leb(b, i):
    r = s = 0
    while True:
        x = b[i]; i += 1; r |= (x & 0x7f) << s; s += 7
        if x < 0x80:
            return r, i


def target_features(wasm):
    """The features in a wasm file's target_features custom section, such as ['+simd128', '+bulk-memory']."""
    b, i = Path(wasm).read_bytes(), 8
    while i < len(b):
        sid = b[i]; size, j = leb(b, i + 1); end = j + size
        if sid == 0:
            n, k = leb(b, j)
            if b[k:k + n] == b'target_features':
                k += n; count, k = leb(b, k); out = []
                for _ in range(count):
                    prefix = chr(b[k]); length, k = leb(b, k + 1); out.append(prefix + b[k:k + length].decode()); k += length
                return out
        i = end
    return []


ws, root_name, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
extra = sys.argv[4:]
env, features = dict(os.environ), []
if extra[:1] == ['--wasm']:
    features, extra = target_features(extra[1]), extra[2:]
    env['RUSTFLAGS'] = f"-C target-feature={','.join(features)}" if features else ''
cmd = ['cargo', 'metadata', '--format-version', '1', '--locked', '--offline',
       '--filter-platform', 'wasm32-unknown-unknown', '--manifest-path', str(ws/'Cargo.toml'), *extra]
meta = json.loads(subprocess.run(cmd, capture_output=True, check=True, text=True, env=env).stdout)
lock = tomllib.loads((ws/'Cargo.lock').read_text())
checksums = {(p['name'], p['version'], p.get('source')): p.get('checksum') for p in lock['package']}
pkgs = {p['id']: p for p in meta['packages']}
nodes = {n['id']: n for n in meta['resolve']['nodes']}
roots = [p['id'] for p in meta['packages'] if p['name'] == root_name and p['source'] is None]
assert len(roots) == 1, roots
seen, stack = {}, [(roots[0], None)]
while stack:
    pid, parent = stack.pop()
    if pid in seen:
        continue
    p = pkgs[pid]
    proc = any('proc-macro' in t['kind'] for t in p['targets'])
    seen[pid] = parent
    if proc and pid != roots[0]:
        continue
    for d in nodes[pid]['deps']:
        if any(k['kind'] is None for k in d['dep_kinds']):
            stack.append((d['pkg'], pid))
rows = []
for pid in seen:
    p = pkgs[pid]
    rows.append({'name': p['name'], 'version': p['version'], 'source': p['source'],
                 'checksum': checksums.get((p['name'], p['version'], p['source'])),
                 'license': p['license'], 'license_file': p['license_file'], 'authors': p['authors'],
                 'repository': p['repository'], 'manifest_path': p['manifest_path'],
                 'proc_macro': any('proc-macro' in t['kind'] for t in p['targets']), 'root': pid == roots[0],
                 'via': pkgs[seen[pid]]['name'] if seen[pid] else None})
rows.sort(key=lambda r: (r['name'], r['version']))
out.write_text(json.dumps({'workspace': str(ws), 'root': root_name, 'args': extra, 'target_features': features,
                          'crates': rows}, indent=1))
reg = [r for r in rows if r['source'] and r['source'].startswith('registry+')]
other = [r for r in rows if not (r['source'] and r['source'].startswith('registry+'))]
print(f"{root_name}: {len(rows)} packages, {len(reg)} from crates.io ({sum(r['proc_macro'] for r in reg)} proc-macro), "
      f"other: {[(r['name'], r['source']) for r in other]}")
missing = [r['name'] for r in reg if not r['checksum']]
assert not missing, missing
