"""Vendor the live inbox and its backend tests from a committed Evolve Inbox checkout.

Only the explicit source/test/license allowlist is copied; local settings and mail
are never included. The static fictional demo is built separately by build_demos.py.
Site-specific edits listed under site_overlay.edits in SOURCE.json are re-applied after copying.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "src/inbox.mjs", "src/incoming.mjs", "src/mail-store.mjs", "src/oidc.mjs", "src/outgoing.mjs", "src/security.mjs",
    "test/inbox.test.mjs", "test/security.test.mjs", "LICENSE", "NOTICE",
)


def apply_edit(content, edit):
    """Insert edit["insert"] after the one upstream line containing edit["after"]; stop if that line moved."""
    lines = content.decode().splitlines(keepends=True)
    hits = [i for i, line in enumerate(lines) if edit["after"] in line]
    if len(hits) != 1:
        raise SystemExit(f"Site overlay for {edit['file']}: anchor found {len(hits)} times; update SOURCE.json")
    lines.insert(hits[0] + 1, edit["insert"] + "\n")
    return "".join(lines).encode()


def sync(source):
    source = source.resolve()
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=source,
                            check=True, capture_output=True, text=True).stdout.strip()
    target = ROOT / "netlify/lib/evolve-inbox"
    manifest = target / "SOURCE.json"
    overlay = json.loads(manifest.read_text()).get("site_overlay") if manifest.exists() else None
    contents = {name: subprocess.run(["git", "show", f"{commit}:{name}"], cwd=source,
                                     check=True, capture_output=True).stdout for name in FILES}
    for edit in (overlay or {}).get("edits", []):
        contents[edit["file"]] = apply_edit(contents[edit["file"]], edit)
    hashes = {}
    for name, content in contents.items():
        output = target / name
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(content)
        hashes[name] = hashlib.sha256(content).hexdigest()
    record = {"source": "https://github.com/anthony-firn/evolve-inbox", "commit": commit, "files_sha256": hashes}
    manifest.write_text(json.dumps(record | ({"site_overlay": overlay} if overlay else {}), indent=2) + "\n")
    print(f"Live inbox: synced {len(FILES)} committed files from {commit[:12]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Local Evolve Inbox Git checkout; reads committed files only")
    sync(parser.parse_args().source)
