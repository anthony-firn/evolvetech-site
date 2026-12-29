"""Write one app's third-party notice into tools/third_party_sources.json.

usage: THIRD_PARTY_CACHE=DIR gen_app.py REPO APP   (APP: emergence, evolve-drive, evolve-jobs, evolve-llm, splatweave,
fairground). Reads the closures, crates, npm packages and pinned upstream files in DIR (see README.md, Third-party
notices); running it twice leaves the tree unchanged. Then run tools/third_party.py to write the notices into public/.
"""
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import notice_lib as nl, crate_texts as ct

repo, app = Path(sys.argv[1]), sys.argv[2]
data = nl.Data(repo)
CL = nl.DL/'closure'
PUB = repo/'public'


def sha(path):
    return hashlib.sha256((repo/path).read_bytes()).hexdigest()


def module_section(label, rows, intro, chosen=None):
    """Table of one wasm module's crates."""
    return [intro, {'lines': [f'{label}: {len(rows)} crates'] + nl.table(rows, chosen or nl.chosen_of)}]


def crates_parts(all_rows, skip=(), extra=None):
    """The crate license texts (each crate once, even when several modules use it), with the MPL and standard notes.
    extra: {(name, version): [keys]} for crates not from crates.io."""
    uniq = {}
    for r in all_rows:
        uniq[(r['name'], r['version'])] = r
    rows = [uniq[k] for k in sorted(uniq)]
    keys, standard = nl.add_crates(data, rows)
    keys.update(extra or {})
    parts = []
    mpl = nl.mpl_lines(rows, nl.chosen_of)
    if mpl:
        parts += [("These crates are used under the Mozilla Public License 2.0 (MPL-2.0). Their source code is available "
                   "from crates.io, as the exact packages compiled in, and from their repositories:"), {'lines': mpl}]
    paras = nl.standard_paragraphs(standard)
    order = sorted(set((r['name'], r['version']) for r in rows) | set(extra or {}))
    tparts = nl.text_parts(data, keys, order)
    out, done = [], set()
    for p in tparts:
        if p['text'] in skip:  # already shown with the standard library
            continue
        if p['text'].startswith('spdx-'):
            lid = p['text'][5:]
            if lid in done:
                continue
            done.add(lid)
            out.append(paras[lid])
        out.append(p)
    return parts, out


CHOICE = ("Where a crate offers a choice of licenses, it is used under the MIT License if that is one of them and the "
          "crate includes its text, and otherwise under the first of Apache-2.0, BSD-3-Clause, BSD-2-Clause, ISC, Zlib, "
          "BSL-1.0, Unicode-3.0 and MPL-2.0 whose text it includes; the tables show each choice.")
TEXTS_INTRO = ("The crates' license files follow, unchanged: from each crate's crates.io package (whose SHA-256 matches "
               "the checksum in the lock file), or, where the package has none, from the crate's repository at the commit it "
               "was published from, as each heading's Source line shows. Crates of one project that ship the same file share "
               "a heading.")


def rust_app(title, intro, modules, checks, extra_before=(), extra_after=()):
    parts = [title, intro, CHOICE]
    all_rows = []
    for label, closure, mintro in modules:
        rows = nl.crate_rows(CL/closure)
        all_rows += rows
        parts += module_section(label, rows, mintro)
    parts += list(extra_before)
    std = nl.rust_std(data)
    parts += std
    mpl, texts = crates_parts(all_rows, {p['text'] for p in std if isinstance(p, dict)})
    parts += mpl + [TEXTS_INTRO] + texts + list(extra_after)
    return parts


def ort_texts():
    """ONNX Runtime's LICENSE and ThirdPartyNotices.txt at the commit of the onnxruntime-web build served."""
    O = '8d85527a010e294a26b274749f74294b2a32cec5'
    ORT_RAW = f'https://raw.githubusercontent.com/microsoft/onnxruntime/{O}'
    note = ("onnxruntime-web 1.31.0-dev.20260914-8d85527a0 has no license file; its __commit.txt names this commit, "
            "and the served files are byte-identical to the package's dist/ files.")
    ko = data.text('onnxruntime-8d85527a0-LICENSE', ct.fetched('gh/ort/LICENSE', f'{ORT_RAW}/LICENSE'), 'onnxruntime-8d85527a0-LICENSE',
                   title='ONNX Runtime (MIT License)',
                   source=f'https://raw.githubusercontent.com/microsoft/onnxruntime/{O}/LICENSE', note=note)
    kn = data.text('onnxruntime-8d85527a0-ThirdPartyNotices', ct.fetched('gh/ort/ThirdPartyNotices.txt', f'{ORT_RAW}/ThirdPartyNotices.txt'),
                   'onnxruntime-8d85527a0-ThirdPartyNotices.txt', title='ONNX Runtime third-party notices',
                   source=f'https://raw.githubusercontent.com/microsoft/onnxruntime/{O}/ThirdPartyNotices.txt', note=note)
    return ko, kn


if app == 'emergence':
    C = '481f59821f1285810c4853437b7d37454b43d970'
    parts = rust_app(
        'Emergence: third-party licenses',
        (f"emergence_web.wasm in this folder is compiled from https://github.com/anthony-firn/emergence at commit {C[:8]} "
         f"(the emergence-web package in fluid/) with Rust {nl.RUST}. It contains the Rust standard library and code from "
         "the crates listed below, at the versions locked in that commit's fluid/Cargo.lock: every crate emergence-web "
         "depends on for the wasm32-unknown-unknown target through normal dependencies, as cargo metadata resolves them "
         "(procedural macros are listed, since the code they generate is compiled in; build scripts and crates used only "
         "by them or by macros are not). The compiler may leave some of them out entirely, so the list can be longer than "
         "what the file contains."),
        [('emergence_web.wasm', 'emergence.json', 'The crates, with the license each declares:')],
        None)
    data.d['notices']['emergence'] = {
        'paths': ['play/emergence/THIRD-PARTY-LICENSES.txt'], 'parts': parts,
        'checks': [{'file': 'public/play/emergence/BUILD.json', 'contains': C},
                   {'file': 'public/play/emergence/emergence_web.wasm', 'sha256': sha('public/play/emergence/emergence_web.wasm')},
                   {'file': 'public/play/emergence/emergence_web.wasm', 'contains': f'/rustc/{nl.RUSTC}/'}]}
elif app == 'evolve-drive':
    C = 'aa4d17c2ccdbae14cf8eca90cdf9608e922c192f'
    parts = rust_app(
        'Evolve Drive: third-party licenses',
        (f"pkg/evolve_drive_wasm_bg.wasm and script-pkg/evolve_drive_script_bg.wasm in this folder are compiled from "
         f"https://github.com/anthony-firn/evolve-drive at commit {C[:8]} with Rust {nl.RUST}: pkg/ from the "
         "evolve-drive-wasm package with its xlsx feature (scripts/build-web.sh builds it that way by default), "
         "script-pkg/ from evolve-drive-script. They contain the Rust standard library and code from the crates listed "
         "below, at the versions locked in that commit's Cargo.lock: every crate each package depends on for the "
         "wasm32-unknown-unknown target through normal dependencies, as cargo metadata resolves them (procedural macros "
         "are listed, since the code they generate is compiled in; build scripts and crates used only by them or by macros "
         "are not). The compiler may leave some of them out entirely, so the lists can be longer than what the files "
         "contain. pkg/evolve_drive_wasm.js and script-pkg/evolve_drive_script.js are generated by wasm-bindgen 0.2.130, "
         "and pkg/snippets/ironcalc_base-*/inline0.js is JavaScript from the ironcalc_base crate; their licenses are those "
         "of wasm-bindgen and ironcalc_base below."),
        [('pkg/evolve_drive_wasm_bg.wasm', 'drive-wasm.json', 'The crates in each file, with the license each declares:'),
         ('script-pkg/evolve_drive_script_bg.wasm', 'drive-script.json', None)],
        None)
    parts = [p for p in parts if p is not None]
    data.d['notices']['evolve-drive'] = {
        'paths': ['play/evolve-drive/THIRD-PARTY-LICENSES.txt'], 'parts': parts,
        'checks': [{'file': 'public/play/evolve-drive/BUILD.json', 'contains': C},
                   {'file': 'public/play/evolve-drive/pkg/evolve_drive_wasm_bg.wasm',
                    'sha256': sha('public/play/evolve-drive/pkg/evolve_drive_wasm_bg.wasm')},
                   {'file': 'public/play/evolve-drive/script-pkg/evolve_drive_script_bg.wasm',
                    'sha256': sha('public/play/evolve-drive/script-pkg/evolve_drive_script_bg.wasm')},
                   {'file': 'public/play/evolve-drive/pkg/evolve_drive_wasm_bg.wasm', 'contains': f'/rustc/{nl.RUSTC}/'},
                   {'file': 'public/play/evolve-drive/script-pkg/evolve_drive_script_bg.wasm', 'contains': f'/rustc/{nl.RUSTC}/'}]}
elif app == 'evolve-jobs':
    C = 'baaa5a19c1e129b6801331397b3c46d8e903bb10'
    pkgs = [('@noble/ciphers', '2.1.1'), ('@noble/curves', '2.0.1'), ('@noble/hashes', '2.0.1'), ('@scure/base', '2.0.0'),
            ('nostr-tools', '2.25.5')]
    keys = [nl.npm_text(data, n, v) for n, v in pkgs]
    std = nl.rust_std(data)
    parts = [
        'Evolve Jobs: third-party licenses',
        (f"This folder holds a build of https://github.com/anthony-firn/evolve-jobs at commit {C[:8]}. app.js bundles the "
         "app's own code with code from these npm packages, at the versions in that commit's package-lock.json: "
         "@noble/ciphers 2.1.1, @noble/curves 2.0.1, @noble/hashes 2.0.1 and @scure/base 2.0.0, by Paul Miller and under "
         "the MIT License (their copyright lines are in the license files below), and nostr-tools 2.25.5, released into "
         "the public domain under the Unlicense. Their license files follow, unchanged, from each package's registry tarball (whose integrity matches "
         "the lock file)."),
        *[{'text': k} for k in keys],
        (f"matcher.wasm is compiled from the commit's wasm/ crate, which has no dependencies, with Rust {nl.RUST}: the file "
         f"names standard library sources under /rustc/{nl.RUSTC}/, the commit of Rust {nl.RUST}. So the only third-party "
         "code in it is the Rust standard library's."),
        *std,
        ("evolve-jobs-extension.zip, the browser extension, contains this matcher.wasm and the extension's own scripts, "
         "which bundle no npm packages, so this notice covers it too. The zip does not yet include a copy of this notice: "
         "it is made by the app's full build (tools/build.mjs, which compiles matcher.wasm and bundles the scripts), so "
         "adding the notice to it needs a rebuild."),
    ]
    data.d['notices']['evolve-jobs'] = {
        'paths': ['play/evolve-jobs/THIRD-PARTY-LICENSES.txt'], 'parts': parts,
        'checks': [{'file': 'public/play/evolve-jobs/BUILD.json', 'contains': C},
                   {'file': 'public/play/evolve-jobs/app.js', 'sha256': sha('public/play/evolve-jobs/app.js')},
                   {'file': 'public/play/evolve-jobs/matcher.wasm', 'sha256': sha('public/play/evolve-jobs/matcher.wasm')},
                   {'file': 'public/play/evolve-jobs/matcher.wasm', 'contains': f'/rustc/{nl.RUSTC}/'},
                   {'file': 'public/play/evolve-jobs/evolve-jobs-extension.zip',
                    'sha256': sha('public/play/evolve-jobs/evolve-jobs-extension.zip')},
                   *[{'file': 'public/play/evolve-jobs/app.js', 'contains': f'// node_modules/{n}/'} for n, _ in pkgs]]}
elif app == 'evolve-llm':
    E, B, M = ('733c81746edb363924e09c7c5fbe7ffdf53e7197', 'c28b664c575432d9495b554937b790fc72f7c247',
               '3a103637e679db08fe10394c2c9a704215974bdc')
    W = 'a2432984ee657fec6905269cdfeb013254ef2c26'
    NAY = '720f62bddb7226106071d4728c292cb1df519ceb'
    raw = lambda repo, ref, path: f'https://raw.githubusercontent.com/{repo}/{ref}/{path}'
    # The repository's NOTICE and font licenses at main 3a10363, served as they are.
    k_notice = data.text('evolve-llm-3a10363-NOTICE', ct.fetched('gh/llm-3a10363/NOTICE', raw('anthony-firn/evolve-llm', M, 'NOTICE')), 'evolve-llm-3a10363-NOTICE',
                         title='Evolve LLM NOTICE (commit 3a103637)', source=raw('anthony-firn/evolve-llm', M, 'NOTICE'),
                         note=(f"The NOTICE of Evolve LLM's main branch at 3a103637; the parts it describes that this build "
                               f"serves (webtor at {W[:8]}, Pi 1.5.1, @noble/secp256k1 3.2.0, the fonts, the Public Suffix "
                               f"List of 2026-11-13) are the same at {B[:8]}, which the served build names."))
    fonts = {}
    for f, title in [('DROID-LICENSE.txt', 'Droid Sans Fallback license (Apache License 2.0)'),
                     ('DEJAVU-LICENSE.txt', 'DejaVu fonts license'),
                     ('LIBERATION-OFL.txt', 'Liberation fonts license (SIL Open Font License 1.1)')]:
        fonts[f] = data.text(f'evolve-llm-3a10363-{f}', ct.fetched(f'gh/llm-3a10363/{f}', raw('anthony-firn/evolve-llm', M, f'browser/fonts/{f}')), f'evolve-llm-3a10363-{f}',
                             title=title, source=raw('anthony-firn/evolve-llm', M, f'browser/fonts/{f}'),
                             note=(f"browser/fonts/ at 3a103637, whose font files are byte-identical to the served ones; "
                                   f"it replaces the shorter Debian copyright summary the build at {B[:8]} copied."))
    k_arti = data.text('webtor-rs-a2432984-arti-LICENSE-MIT', ct.fetched('gh/webtor/arti-LICENSE-MIT', raw('ethereum/webtor-rs', W, 'vendor/arti/LICENSE-MIT')),
                       'webtor-rs-a2432984-arti-LICENSE-MIT', title='Arti crates from webtor-rs (MIT License)',
                       source=raw('ethereum/webtor-rs', W, 'vendor/arti/LICENSE-MIT'),
                       note=("The Arti crates (tor-*, caret, fs-mistrust, oneshot-fused-workaround, retry-error, safelog, "
                             "slotmap-careful) are compiled from vendor/arti/crates/ of webtor-rs at this commit, through "
                             "[patch.crates-io] in browser/Cargo.toml. Their folders have no license files; this is Arti's "
                             "top-level LICENSE-MIT in the same tree."))
    k_webtor = data.text('evolve-llm-c28b664-LICENSE-webtor', ct.fetched('gh/webtor/LICENSE-webtor', raw('anthony-firn/evolve-llm', B, 'browser/vendor/LICENSE-webtor')),
                         'evolve-llm-c28b664-LICENSE-webtor', title='webtor 0.5.7 and subtle-tls 0.1.0 (MIT License)',
                         source=raw('anthony-firn/evolve-llm', B, 'browser/vendor/LICENSE-webtor'),
                         note=("webtor-rs has no license file; its Cargo.toml gives license MIT and authors "
                               "\"Webtor Contributors\". browser/vendor/LICENSE-webtor is the MIT text with those authors."))
    k_pi = data.text('evolve-llm-c28b664-PI-LICENSE', ct.fetched('gh/llm-c28b664c/PI-LICENSE.txt', raw('anthony-firn/evolve-llm', B, 'vendor/PI-LICENSE.txt')),
                     'evolve-llm-c28b664-PI-LICENSE.txt', title='Pi 1.5.1 (MIT License)',
                     source=raw('anthony-firn/evolve-llm', B, 'vendor/PI-LICENSE.txt'),
                     note=("The npm packages @earendil-works/pi-agent-core, pi-ai and pi-schema 1.5.1 ship no license file; "
                           "this is the license of their repository, which the build also serves as shell-pkg/PI-LICENSE.txt."))
    k_typebox = nl.npm_text(data, '@earendil-works/pi-schema', '1.5.1', member='THIRD_PARTY_NOTICES/typebox-LICENSE',
                            licence='MIT', key='pi-schema-1.5.1-typebox-LICENSE')
    data.d['texts'][k_typebox]['title'] = 'TypeBox, in @earendil-works/pi-schema 1.5.1 (MIT License)'
    nay = ct.fetched('gh/nayuki/qrcodegen.ts', raw('nayuki/QR-Code-generator', NAY, 'typescript-javascript/qrcodegen.ts')).decode().split('\n')
    end = nay.index(' */') + 1
    k_nay = data.text('nayuki-qrcodegen-1.8.0-header', ('\n'.join(nay[:end]) + '\n').encode(),
                      'nayuki-qrcodegen-1.8.0-header.txt', title='QR Code generator library, Project Nayuki (MIT License)',
                      source=raw('nayuki/QR-Code-generator', NAY, 'typescript-javascript/qrcodegen.ts'),
                      note=f"Excerpt: the header comment (lines 1-{end}) of the file, which holds its license. Tag v1.8.0.",
                      excerpt=True)
    git = lambda r: (r['source'] or '').startswith('git+')
    def rows_of(closure):
        out = []
        for r in json.loads((CL/closure).read_text())['crates']:
            if git(r):
                out.append({**r, 'origin': f'webtor-rs {W[:8]}, vendor/arti'})
            elif r['source'] is None and r['name'] in ('webtor', 'subtle-tls'):
                out.append({**r, 'origin': 'vendored, browser/vendor/'})
            elif (r['source'] or '').startswith('registry+'):
                out.append(r)
        return out
    chosen = lambda r: 'MIT' if r.get('origin') else nl.chosen_of(r)
    mods = [('pkg/evolve_llm_bg.wasm', 'llm-engine.json'), ('browser-pkg/browser_bg.wasm', 'llm-browser.json'),
            ('shell-pkg/shell_bg.wasm', 'llm-shell.json')]
    parts = [
        'Evolve LLM: third-party licenses',
        (f"This folder holds a build of https://github.com/anthony-firn/evolve-llm. NOTICE.txt beside this file is the "
         f"repository's NOTICE (from its main branch at commit {M[:8]}; its paths are the repository's): it covers the code "
         "derived from ggml, the vendored webtor and subtle-tls crates, the Pi bundle, @noble/secp256k1 in "
         "vendor/noble-secp256k1.mjs (whose license is in its header), the fonts in browser-fonts/ (each with its license "
         "file there) and the Public Suffix List the browser engine compiles in. That NOTICE comes from the project's main "
         "branch, so it may also describe components this build does not serve, such as ghostty-web. This file adds the "
         "license texts of everything else the build contains."),
        (f"Three WebAssembly modules, compiled with Rust {nl.RUST}: pkg/evolve_llm_bg.wasm, the language model engine, from "
         f"commit {E[:8]} (the evolve-llm package without default features, Cargo.lock at the repository root); "
         f"browser-pkg/browser_bg.wasm, the web browser engine, from commit {B[:8]} (the evolve-browser package, "
         "browser/Cargo.lock; it also contains C code of the ring crate, compiled with clang); and shell-pkg/shell_bg.wasm, "
         f"the sandboxed shell, from commit {B[:8]} (the evolve-shell package, sandbox/Cargo.lock). Each contains the Rust "
         "standard library and code from the crates listed below for it: every crate its package depends on for the "
         "wasm32-unknown-unknown target through normal dependencies, as cargo metadata resolves them from its lock file "
         "(procedural macros are listed, since the code they generate is compiled in; build scripts and crates used only by "
         "them or by macros are not). The compiler may leave some of them out entirely, so the lists can be longer than what "
         "the files contain. The crates come from crates.io, except the Arti crates, from webtor-rs at commit "
         f"{W[:8]}, and webtor and subtle-tls, vendored in browser/vendor/."),
        CHOICE,
        'The crates in each file, with the license each declares:',
    ]
    reg_rows, extra = [], {}
    for label, closure in mods:
        rows = rows_of(closure)
        parts += [{'lines': [f'{label}: {len(rows)} crates'] + nl.table(rows, chosen)}]
        for r in rows:
            if git(r): extra[(r['name'], r['version'])] = [k_arti]
            elif r.get('origin'): extra[(r['name'], r['version'])] = [k_webtor]
            else: reg_rows.append(r)
    parts += [
        ("pi-agent.bundle.mjs and local-pi-agent.bundle.mjs bundle Pi 1.5.1 (@earendil-works/pi-agent-core, the event "
         "stream of pi-ai and parts of pi-schema; Copyright (c) 2025 Mario Zechner, MIT License) and, inside pi-schema, code "
         "from TypeBox (Copyright (c) 2017-2026 Haydn Paterson, MIT License). Both licenses follow."),
        {'text': k_pi}, {'text': k_typebox},
        ("qr.mjs, which draws the pairing QR codes, follows Project Nayuki's QR Code generator library, whose license "
         "(the header of its qrcodegen.ts) follows."),
        {'text': k_nay},
    ]
    std = nl.rust_std(data)
    parts += std
    mpl, texts = crates_parts(reg_rows, {p['text'] for p in std if isinstance(p, dict)}, extra)
    parts += mpl + [TEXTS_INTRO] + texts
    P = 'public/play/evolve-llm/'
    data.d['notices']['evolve-llm'] = {
        'paths': ['play/evolve-llm/THIRD-PARTY-LICENSES.txt'], 'parts': parts,
        'checks': [{'file': P + 'BUILD.json', 'contains': f'"engine_commit": "{E}"'},
                   {'file': P + 'BUILD.json', 'contains': f'"browser_commit": "{B}"'},
                   *[{'file': P + f, 'sha256': sha(P + f)} for f, _ in mods],
                   *[{'file': P + f, 'contains': f'/rustc/{nl.RUSTC}/'} for f, _ in mods],
                   {'file': P + 'pi-agent.bundle.mjs', 'sha256': sha(P + 'pi-agent.bundle.mjs')},
                   {'file': P + 'local-pi-agent.bundle.mjs', 'sha256': sha(P + 'local-pi-agent.bundle.mjs')},
                   {'file': P + 'qr.mjs', 'sha256': sha(P + 'qr.mjs')},
                   {'file': P + 'vendor/noble-secp256k1.mjs', 'contains': '@noble/secp256k1 3.2.0'},
                   *[{'file': P + f'browser-pkg/BUILD.json', 'contains': f'"{n}": "{sha(P + "browser-fonts/" + n)}"'}
                     for n in sorted(json.loads((repo/P/'browser-pkg/BUILD.json').read_text())['fonts'])]]}
    data.d['notices']['evolve-llm-notice'] = {'paths': ['play/evolve-llm/NOTICE.txt'], 'parts': [{'text': k_notice, 'bare': True}]}
    for f, k in fonts.items():
        data.d['notices'][f'evolve-llm-{f}'] = {'paths': [f'play/evolve-llm/browser-fonts/{f}'],
                                               'parts': [{'text': k, 'bare': True}]}
elif app == 'splatweave':
    O = '8d85527a010e294a26b274749f74294b2a32cec5'
    V = '1.31.0-dev.20260914-8d85527a0'
    ko, kn = ort_texts()
    k_nay = data.d['texts']['nayuki-qrcodegen-1.8.0-header'] and 'nayuki-qrcodegen-1.8.0-header'
    P, BO = 'public/play/splatweave/', 'bunny-only/play/splatweave/'
    wasm = 'make/ort/1.31.0-dev.20260914/ort-wasm-simd-threaded.asyncify.wasm'
    parts = [
        'Splatweave: third-party licenses',
        (f"make/ort/ort.webgpu.bundle.min.js, and {wasm} (served from the CDN only), are unchanged copies of "
         f"dist/ort.webgpu.bundle.min.mjs and dist/ort-wasm-simd-threaded.asyncify.wasm in the npm package onnxruntime-web "
         f"{V}, built from https://github.com/microsoft/onnxruntime at commit {O[:10]} (the commit the package's "
         "__commit.txt names). ONNX Runtime is Copyright (c) Microsoft Corporation, under the MIT License. The package has "
         "no license file, so ONNX Runtime's LICENSE and ThirdPartyNotices.txt, the notices of the third-party code it "
         "includes (among them what is compiled into the .wasm), follow from the repository at that commit."),
        {'text': ko},
        ("make/qr.js, copied from Evolve LLM's qr.mjs, follows Project Nayuki's QR Code generator library, whose license "
         "(the header of its qrcodegen.ts) follows. make/vendor/noble-secp256k1.js is @noble/secp256k1 3.2.0, Copyright "
         "(c) 2019 Paul Miller, MIT License, with the license in its header."),
        {'text': k_nay},
        ("trainer/trainer.wasm is compiled from Splatweave's trainer crate, which has no dependencies, with Rust 1.91.1 "
         "(trainer/BUILD.json), so the only third-party code in it is the Rust standard library's."),
        *nl.rust_std(data),
        'ONNX Runtime\'s ThirdPartyNotices.txt, for the ONNX Runtime files above:',
        {'text': kn},
    ]
    data.d['notices']['splatweave'] = {
        'paths': ['play/splatweave/THIRD-PARTY-LICENSES.txt'], 'parts': parts,
        'checks': [{'file': P + 'make/BUILD.json', 'contains': f'onnxruntime-web@{V}'},
                   {'file': P + 'make/ort/ort.webgpu.bundle.min.js', 'sha256': sha(P + 'make/ort/ort.webgpu.bundle.min.js')},
                   {'file': BO + wasm, 'sha256': sha(BO + wasm)},
                   {'file': P + 'make/qr.js', 'sha256': sha(P + 'make/qr.js')},
                   {'file': P + 'make/vendor/noble-secp256k1.js', 'contains': '@noble/secp256k1 3.2.0'},
                   {'file': P + 'trainer/BUILD.json', 'contains': 'rustc 1.91.1 (ed61e7d7e 2025-11-07)'},
                   {'file': P + 'trainer/trainer.wasm', 'sha256': sha(P + 'trainer/trainer.wasm')},
                   {'file': P + 'trainer/trainer.wasm', 'contains': f'/rustc/{nl.RUSTC}/'}]}
elif app == 'fairground':
    C = '2a54e5d2f986401e390664688b257f14fc9a0a03'
    LAME_COMMIT = '1fb0ef5fa177413107e2e107d054a9b994e3f79c'
    ko, kn = ort_texts()
    t = lambda n, v, m='LICENSE', **kw: nl.npm_text(data, n, v, member=m, **kw)
    gnu = lambda f, title: data.text(f'gnu-{f}', ct.fetched(f'gnu/{f}', f'https://www.gnu.org/licenses/{f}'), f'gnu-{f}', title=title,
                                     source=f'https://www.gnu.org/licenses/{f}')
    k_lame = t('@breezystack/lamejs', '1.2.7', licence='LGPL-3.0')
    data.d['texts'][k_lame]['title'] = '@breezystack/lamejs 1.2.7 (LAME; GNU Lesser General Public License 3.0)'
    k_lgpl = gnu('lgpl-3.0.txt', 'GNU Lesser General Public License, version 3')
    k_gpl = gnu('gpl-3.0.txt', 'GNU General Public License, version 3')
    k_tf = t('@huggingface/transformers', '4.3.1')
    k_tok = t('@huggingface/tokenizers', '0.2.0')
    k_jinja = t('@huggingface/jinja', '0.5.10')
    k_hls = t('hls.js', '1.7.3')
    k_urltk = t('url-toolkit', '2.2.5')
    k_ee3 = t('eventemitter3', '5.0.4')
    k_brsa = t('@cloudflare/blindrsa-ts', '0.4.6', 'LICENSE.txt')
    k_sjcl = t('sjcl', '1.0.9', 'LICENSE.txt', licence='BSD-2-Clause OR GPL-2.0-only')
    data.d['texts'][k_sjcl]['title'] = 'sjcl 1.0.9 (BSD 2-Clause License, or GPL 2.0)'
    mit = [t(n, v, m) for n, v, m in [('react', '19.3.1', 'LICENSE'), ('react-dom', '19.3.1', 'LICENSE'),
                                       ('scheduler', '0.28.0', 'LICENSE'), ('@capacitor/core', '8.5.3', 'LICENSE'),
                                       ('qrcode', '1.5.4', 'license'), ('dijkstrajs', '1.0.3', 'LICENSE.md'),
                                       ('@noble/ciphers', '2.4.0', 'LICENSE'), ('@noble/curves', '2.4.0', 'LICENSE'),
                                       ('@noble/hashes', '2.4.0', 'LICENSE'), ('@noble/post-quantum', '0.7.1', 'LICENSE'),
                                       ('@scure/base', '2.4.0', 'LICENSE')]]
    k_nostr = t('nostr-tools', '2.25.2')
    P = 'public/play/fairground/'
    files = sorted(f.relative_to(repo/P).as_posix() for f in (repo/P/'assets').glob('*.js'))
    pick = lambda prefix: next(f for f in files if f.startswith('assets/' + prefix))
    star = lambda f: f.rsplit('-', 1)[0] + '-*.js'
    parts = [
        'Fairground: third-party licenses',
        (f"This folder holds the app built from https://github.com/anthony-firn/fairground at commit {C[:8]} (npm run "
         "app:build). The JavaScript files in assets/ bundle Fairground's own code with code from the npm packages below, "
         "at the versions in that commit's package-lock.json. A package is listed when its code is in a file: when text "
         "found only in that package (messages and other string constants) is in the file. Packages the lock file names "
         "whose code is not in the files (Node-only ones, the native Capacitor platforms, nostr-tools' own older copies of "
         "@noble and @scure) are left out."),
        {'lines': [
            f'{star(pick("index-"))}:',
            '  react 19.3.1, react-dom 19.3.1, scheduler 0.28.0 (MIT)',
            '  @capacitor/core 8.5.3 (MIT)',
            '  qrcode 1.5.4, dijkstrajs 1.0.3 (MIT)',
            '  @noble/ciphers 2.4.0, @noble/curves 2.4.0, @noble/hashes 2.4.0, @noble/post-quantum 0.7.1,',
            '  @scure/base 2.4.0 (MIT)',
            '  nostr-tools 2.25.2 (Unlicense)',
            '  @cloudflare/blindrsa-ts 0.4.6 (Apache-2.0), and sjcl 1.0.9, which it uses',
            '  (BSD-2-Clause OR GPL-2.0-only; used under BSD-2-Clause)',
            f'{star(pick("embed.worker-"))}:',
            '  @huggingface/transformers 4.3.1 (Apache-2.0), whose dist file includes @huggingface/tokenizers 0.2.0',
            '  (Apache-2.0) and @huggingface/jinja 0.5.10 (MIT)',
            '  ONNX Runtime Web: dist/ort.wasm.min.mjs of onnxruntime-web 1.31.0-dev.20260914-8d85527a0, and',
            '  onnxruntime-common 1.30.0, which transformers.js imports (MIT, Microsoft)',
            f'{star(pick("hls-"))}:',
            '  hls.js 1.7.3 (Apache-2.0), whose dist file includes eventemitter3 5.0.4 (MIT) and',
            '  url-toolkit 2.2.5 (Apache-2.0), the versions its package.json pins',
            f'{star(pick("lamejs-"))}:',
            '  @breezystack/lamejs 1.2.7: LAME (LGPL-3.0)',
            'ort/ort-wasm-simd-threaded.mjs and ort/ort-wasm-simd-threaded.wasm:',
            '  unchanged copies of the same files in dist/ of onnxruntime-web 1.31.0-dev.20260914-8d85527a0',
        ]},
        (f"{star(pick('lamejs-'))} is LAME, the MP3 encoder (https://lame.sourceforge.io), as ported to JavaScript by "
         "lamejs (Alex Zhukov, https://github.com/zhuker/lamejs), from the npm package @breezystack/lamejs 1.2.7, a fork of "
         "lamejs. It is licensed under the GNU Lesser General Public License, version 3, which adds permissions to the GNU "
         "General Public License, version 3: the package's LICENSE file and both license texts follow. The app loads it as "
         "its own file, only when a recording is converted to MP3. Its source: dist/lamejs.js in the npm package "
         "(https://registry.npmjs.org/@breezystack/lamejs/-/lamejs-1.2.7.tgz) is the readable code this file was minified "
         "from by the app's build (the string and numeric constants of dist/lamejs.js are in this file, apart from a few "
         "the minifier rewrote or folded together), and the files dist/lamejs.js was built from are in src/js/ of "
         f"https://github.com/shijinyu/lamejs at commit {LAME_COMMIT[:10]}, the commit npm records for the package."),
        {'text': k_lame}, {'text': k_lgpl}, {'text': k_gpl},
        ("hls.js and url-toolkit, transformers.js and its tokenizers, and blindrsa-ts are under the Apache License 2.0. "
         "blindrsa-ts's LICENSE.txt is its copyright line and the license's short notice; the full license text is the one in "
         "transformers.js's LICENSE below."),
        {'text': k_hls}, {'text': k_urltk}, {'text': k_tf}, {'text': k_tok}, {'text': k_brsa},
        ("sjcl offers the BSD 2-Clause License or the GNU GPL 2.0 and is used here under the BSD 2-Clause License; its "
         "LICENSE.txt has both."),
        {'text': k_sjcl},
        'The MIT and Unlicense packages\' license files:',
        {'text': k_jinja}, {'text': k_ee3}, *[{'text': k} for k in mit], {'text': k_nostr},
        ("ONNX Runtime (onnxruntime-web and onnxruntime-common) is Copyright (c) Microsoft Corporation, under the MIT "
         "License. Its packages have no license file; onnxruntime-web's __commit.txt names onnxruntime commit "
         "8d85527a01, whose LICENSE and ThirdPartyNotices.txt (the notices of the third-party code it includes, among them "
         "what is compiled into ort/ort-wasm-simd-threaded.wasm) follow."),
        {'text': ko}, {'text': kn},
    ]
    data.d['notices']['fairground'] = {
        'paths': ['play/fairground/THIRD-PARTY-LICENSES.txt'], 'parts': parts,
        'checks': [{'file': P + 'BUILD.json', 'contains': C},
                   *[{'file': P + star(f), 'sha256': sha(P + f)} for f in files],
                   {'file': P + 'ort/ort-wasm-simd-threaded.mjs', 'sha256': sha(P + 'ort/ort-wasm-simd-threaded.mjs')},
                   {'file': P + 'ort/ort-wasm-simd-threaded.wasm', 'sha256': sha(P + 'ort/ort-wasm-simd-threaded.wasm')}]}
else:
    raise SystemExit(f'unknown app {app}')
data.save()
print(app, 'parts', len(data.d['notices'][app]['parts']), 'texts', len(data.d['texts']))
