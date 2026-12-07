"""Vendor the Take-home check rules, page script and test fixtures from a tagged checkout of anthony-firn/take-home-check.

Only committed files at the tag are read. The page keeps its own index.html and style.css (site header and look);
the rules (src/rules.mjs, src/collect.mjs) and web/app.js are copied, with the two import paths in app.js
pointed at the sibling copies. tools/take-home-check-source.json records the tag, commit and sha256 of every
vendored file; test_sync_take_home_check.py fails if any file drifts from it.
Run: python3 tools/sync_take_home_check.py --source /path/to/take-home-check [--tag v0.2.1]
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PAGE = "public/play/take-home-check/"
MANIFEST = ROOT / "tools/take-home-check-source.json"
FIXTURES = "tools/fixtures/take-home/"
PAGE_FILES = {"src/rules.mjs": PAGE + "rules.mjs", "src/collect.mjs": PAGE + "collect.mjs", "web/app.js": PAGE + "app.js"}
IMPORTS = {'"../src/rules.mjs"': '"./rules.mjs"', '"../src/collect.mjs"': '"./collect.mjs"'}
FIXTURE_DIRS = ("clean", "malicious")


def git(source, *args):
    return subprocess.run(["git", "-C", str(source), *args], check=True, capture_output=True).stdout


def build(source, tag):
    """Return (commit, {site path: bytes}) for the tag."""
    commit = git(source, "rev-parse", f"{tag}^{{commit}}").decode().strip()
    out = {}
    for src, dest in PAGE_FILES.items():
        data = git(source, "show", f"{commit}:{src}")
        if src == "web/app.js":
            text = data.decode()
            for old, new in IMPORTS.items():
                if text.count(old) != 1:
                    raise SystemExit(f"web/app.js: expected one import of {old}; update IMPORTS")
                text = text.replace(old, new)
            data = text.encode()
        out[dest] = data
    for name in git(source, "ls-tree", "-r", "--name-only", commit, "test/fixtures/").decode().splitlines():
        if name.split("/")[2] in FIXTURE_DIRS:
            out[FIXTURES + name[len("test/fixtures/"):]] = git(source, "show", f"{commit}:{name}")
    return commit, out


def sync(source, tag):
    commit, files = build(source.resolve(), tag)
    for d in FIXTURE_DIRS:
        shutil.rmtree(ROOT / FIXTURES / d, ignore_errors=True)
    for dest, data in files.items():
        (ROOT / dest).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / dest).write_bytes(data)
    record = {"source": "https://github.com/anthony-firn/take-home-check", "tag": tag, "commit": commit,
              "files_sha256": {k: hashlib.sha256(v).hexdigest() for k, v in sorted(files.items())}}
    MANIFEST.write_text(json.dumps(record, indent=2) + "\n")
    print(f"Take-home check: vendored {len(files)} files from {tag} ({commit[:12]})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Local take-home-check Git checkout; reads committed files only")
    parser.add_argument("--tag", default="v0.2.1")
    args = parser.parse_args()
    sync(args.source, args.tag)
