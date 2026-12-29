"""Pick the license files to reproduce for one crate, from the files fetch_crates.py kept.

A crate's license expression (Cargo.toml) decides which licenses apply: for OR the first available of PREFER, for AND
all parts. Root-level license files are matched to licenses by their text; NOTICE/COPYRIGHT files always come along.
"""
import json, re, tomllib
from pathlib import Path

PREFER = ['MIT', 'Apache-2.0', 'BSD-3-Clause', 'BSD-2-Clause', 'ISC', 'Zlib', 'BSL-1.0', 'Unicode-3.0', 'Unicode-DFS-2016',
          'MPL-2.0', 'CC0-1.0', 'Unlicense', '0BSD', 'CDLA-Permissive-2.0']
NAMES = {'MIT': 'MIT License', 'Apache-2.0': 'Apache License 2.0', 'BSD-3-Clause': 'BSD 3-Clause License',
         'BSD-2-Clause': 'BSD 2-Clause License', 'ISC': 'ISC License', 'Zlib': 'zlib License', 'BSL-1.0': 'Boost Software License 1.0',
         'Unicode-3.0': 'Unicode License v3', 'Unicode-DFS-2016': 'Unicode License Agreement (Data Files and Software, 2016)',
         'MPL-2.0': 'Mozilla Public License 2.0', 'CC0-1.0': 'CC0 1.0', 'Unlicense': 'The Unlicense', '0BSD': 'BSD Zero Clause License',
         'CDLA-Permissive-2.0': 'Community Data License Agreement Permissive 2.0'}


def tokens(expr):
    expr = expr.replace('/', ' OR ')
    return re.findall(r'\(|\)|[A-Za-z0-9.+-]+', expr)


def parse(expr):
    """SPDX expression -> ('or'|'and', [children]) or ('id', 'MIT'); WITH exceptions are folded into the id."""
    toks = tokens(expr); pos = 0
    def prim():
        nonlocal pos
        t = toks[pos]; pos += 1
        if t == '(':
            e = orx(); assert toks[pos] == ')'; pos += 1; return e
        if pos < len(toks) and toks[pos] == 'WITH':
            pos += 1; exc = toks[pos]; pos += 1; return ('id', f'{t} WITH {exc}')
        return ('id', t)
    def andx():
        nonlocal pos
        kids = [prim()]
        while pos < len(toks) and toks[pos] == 'AND':
            pos += 1; kids.append(prim())
        return kids[0] if len(kids) == 1 else ('and', kids)
    def orx():
        nonlocal pos
        kids = [andx()]
        while pos < len(toks) and toks[pos] == 'OR':
            pos += 1; kids.append(andx())
        return kids[0] if len(kids) == 1 else ('or', kids)
    e = orx(); assert pos == len(toks), expr
    return e


def classify(text):
    text = re.sub(r'(?m)^[ \t]*(?://+|#+|;+|\*+|/\*+)[ \t]?', '', text)  # license text kept as a comment block
    t = re.sub(r'\s+', ' ', text)
    ids = set()
    if re.search(r'Permission is hereby granted, free of charge, to any person obtaining a copy of this software', t, re.I): ids.add('MIT')
    if re.search(r'Apache License,? Version 2\.0', t, re.I) and ('TERMS AND CONDITIONS' in t): ids.add('Apache-2.0')
    if 'Mozilla Public License' in t and ('Version 2.0' in t or '2.0' in t): ids.add('MPL-2.0')
    if 'Boost Software License' in t: ids.add('BSL-1.0')
    if 'UNICODE LICENSE V3' in t.upper(): ids.add('Unicode-3.0')
    elif 'UNICODE, INC. LICENSE AGREEMENT' in t.upper(): ids.add('Unicode-DFS-2016')
    if 'This is free and unencumbered software released into the public domain' in t: ids.add('Unlicense')
    if re.search(r"provided 'as-is', without any express or implied", t, re.I) and re.search(r'altered source versions must be plainly marked', t, re.I): ids.add('Zlib')
    if 'Redistribution and use in source and binary forms' in t:
        ids.add('BSD-3-Clause' if re.search(r'Neither the name|names of (its|the) contributors', t) else 'BSD-2-Clause')
    if re.search(r'Permission to use, copy, modify, and(/or)? distribute this software for any purpose with or without fee', t):
        ids.add('0BSD' if 'above copyright notice and this permission notice appear' not in t else 'ISC')
    if 'CC0' in t and 'Creative Commons' in t: ids.add('CC0-1.0')
    if 'Community Data License Agreement' in t and 'Permissive' in t and 'Version 2.0' in t: ids.add('CDLA-Permissive-2.0')
    return ids


def base_id(i):
    return i.split(' WITH ')[0].rstrip('+')


def choose(node, available):
    """The licenses to comply with: OR -> first preferred alternative whose text the crate ships (else first preferred)."""
    kind = node[0]
    if kind == 'id':
        return [node[1]]
    if kind == 'and':
        return [x for k in node[1] for x in choose(k, available)]
    alts = [choose(k, available) for k in node[1]]
    def rank(ids):
        have = all(base_id(i) in available for i in ids)
        return (not have, max(PREFER.index(base_id(i)) if base_id(i) in PREFER else 99 for i in ids))
    return min(alts, key=rank)


def select(crate_dir, expr, license_file=None):
    meta = json.loads((Path(crate_dir)/'meta.json').read_text())
    root = [k for k in meta['kept'] if k['member'].count('/') == 1 and k['file'] not in ('Cargo.toml', '.cargo_vcs_info.json')]
    nested = [k for k in meta['kept'] if k['member'].count('/') > 1]
    texts = {}
    for k in root:
        texts[k['file']] = classify((Path(crate_dir)/k['file']).read_text(encoding='utf-8', errors='replace'))
    available = set().union(*texts.values()) if texts else set()
    if expr:
        chosen = choose(parse(expr), available)
    else:
        chosen = ['license-file']
    picked, notes = [], []
    for k in root:
        ids = texts[k['file']]
        name = k['file']
        if re.search(r'notice|copyright', name, re.I) and not ids:
            picked.append((k, 'notice'))
        elif license_file and name == Path(license_file).name:
            picked.append((k, 'license-file'))
        elif ids & {base_id(c) for c in chosen}:
            picked.append((k, ','.join(sorted(ids))))
        elif not ids and not re.search(r'notice|copyright', name, re.I):
            notes.append(f'unclassified root file {name}')
    missing = [c for c in chosen if base_id(c) not in available and c != 'license-file']
    return {'chosen': chosen, 'picked': picked, 'missing': missing, 'nested': [k['member'] for k in nested],
            'notes': notes, 'available': sorted(available), 'meta': meta}
