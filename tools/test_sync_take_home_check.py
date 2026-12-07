"""Fail if the vendored Take-home check files drift from the tag recorded in take-home-check-source.json.
Set TAKE_HOME_CHECK_SOURCE to a local take-home-check checkout to also re-vendor from the tag and compare byte for byte."""
import hashlib
import json
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sync_take_home_check as sync

RECORD = json.loads(sync.MANIFEST.read_text())
PAGE = sync.ROOT / sync.PAGE


class TakeHomeCheckVendor(unittest.TestCase):
    def test_vendored_files_match_recorded_hashes(self):
        for name, digest in RECORD["files_sha256"].items():
            self.assertEqual(hashlib.sha256((sync.ROOT / name).read_bytes()).hexdigest(), digest, f"{name} drifted from {RECORD['tag']}; edit upstream and re-run sync_take_home_check.py")

    def test_no_unrecorded_fixtures(self):
        found = {str(p.relative_to(sync.ROOT)) for d in sync.FIXTURE_DIRS for p in (sync.ROOT / sync.FIXTURES / d).rglob("*") if p.is_file()}
        self.assertEqual(found, {k for k in RECORD["files_sha256"] if k.startswith(sync.FIXTURES)})

    def test_page_runs_the_recorded_release(self):
        self.assertRegex(RECORD["commit"], r"^[0-9a-f]{40}$")
        page = (PAGE / "index.html").read_text()
        self.assertIn(f"take-home-check#{RECORD['tag']}", page)
        self.assertIn(RECORD["source"], page)
        self.assertNotIn("import ", "\n".join(l for l in (PAGE / "app.js").read_text().splitlines() if "../" in l))

    def test_matches_upstream_tag(self):
        source = os.environ.get("TAKE_HOME_CHECK_SOURCE")
        if not source:
            self.skipTest("TAKE_HOME_CHECK_SOURCE not set")
        commit, files = sync.build(Path(source), RECORD["tag"])
        self.assertEqual(commit, RECORD["commit"], "tag moved")
        self.assertEqual({k: hashlib.sha256(v).hexdigest() for k, v in files.items()}, RECORD["files_sha256"])


if __name__ == "__main__":
    unittest.main()
