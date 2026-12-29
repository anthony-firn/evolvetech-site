"""Third-party license notices the site writes beside its demos, from tools/third_party_sources.json.

Each text in tools/third_party/ is an unchanged copy of the file its entry names as source, except the few marked
'excerpt' (header comments or notice fields quoted from that file), with its SHA-256. A notice (THIRD-PARTY-LICENSES.txt,
or the NOTICE.txt a build already had) joins a short explanation with those texts.
build_demos.py writes an app's notices into every build; run this file to write them all into public/ without a
rebuild. tools/test_legal.py checks the copies, the served notices and each notice's checks (the versions it names).
"""
import hashlib
import json
from pathlib import Path
import textwrap

ROOT = Path(__file__).resolve().parents[1]
TEXTS = ROOT/'tools/third_party'
DATA = json.loads((ROOT/'tools/third_party_sources.json').read_text())
RULE = '=' * 80


def text(key):
    return (TEXTS/DATA['texts'][key]['file']).read_text(encoding='utf-8').replace('\r\n', '\n').rstrip('\n')


def render(notice):
    """A notice's text: its own paragraphs, wrapped, and each license under a heading naming it and its source. A part
    {'lines': [...]} is kept line for line (a table). Consecutive licenses whose files are the same text (crates of one
    project, say) share one heading, which names each of them, and the text follows once. A notice that is one bare text
    is that file, byte for byte."""
    if len(notice['parts']) == 1 and isinstance(notice['parts'][0], dict) and notice['parts'][0].get('bare'):
        return (TEXTS/DATA['texts'][notice['parts'][0]['text']]['file']).read_text(encoding='utf-8')
    parts, run = [], []
    def flush():
        if run:
            heads, sources = [], []
            for key in run:
                t = DATA['texts'][key]
                source = t['source'] + (f" ({t['member']})" if t.get('member') else '')
                if sources and sources[-1] == source:
                    heads.insert(len(heads) - 1, t['title'])  # same source as the one before: one Source line
                else:
                    heads += [t['title'], f'Source: {source}']
                sources.append(source)
            parts.append(f"{RULE}\n" + '\n'.join(heads) + f"\n{RULE}\n\n{text(run[0])}")
            run.clear()
    for part in notice['parts']:
        if isinstance(part, dict) and 'text' in part and not part.get('bare'):
            if run and DATA['texts'][part['text']]['file'] != DATA['texts'][run[0]]['file']:
                flush()
            run.append(part['text'])
            continue
        flush()
        if isinstance(part, str):
            parts.append(textwrap.fill(part, 100, break_long_words=False, break_on_hyphens=False))
        elif 'lines' in part:
            parts.append('\n'.join(part['lines']))
        else:
            parts.append(text(part['text']))
    flush()
    return '\n\n'.join(parts) + '\n'


def notices(app=None):
    """{path under public/: text} for every notice, or only those served from /play/<app>/."""
    return {path: render(notice) for notice in DATA['notices'].values() for path in notice['paths']
            if app is None or path.startswith(f'play/{app}/')}


def write(app, folder):
    """Write /play/<app>/'s notices into a build's output folder, which becomes public/play/<app>/. Where the folder's
    BUILD.json lists its files' SHA-256 (files_sha256: Evolve Drive, Fairground), it lists the notices too."""
    folder = Path(folder)
    for path, body in notices(app).items():
        out = folder/path.removeprefix(f'play/{app}/')
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(body, encoding='utf-8')
        manifest = folder/'BUILD.json'
        build = json.loads(manifest.read_text()) if manifest.exists() else {}
        if isinstance(build.get('files_sha256'), dict):
            build['files_sha256'][out.relative_to(folder).as_posix()] = hashlib.sha256(out.read_bytes()).hexdigest()
            manifest.write_text(json.dumps(build, indent=2) + '\n')


if __name__ == '__main__':
    for app in sorted({path.split('/')[1] for path in notices()}):
        write(app, ROOT/'public/play'/app)
        print('\n'.join(notices(app)))
