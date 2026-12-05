"""Check that sync_inbox.py re-applies the site overlay, records published hashes and stops if the anchor moved."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sync_inbox

EDIT = {"file": "src/inbox.mjs", "after": "const form = login()", "insert": "  form.append(privacyLink());"}


class SyncInbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.source, self.root = base / "upstream", base / "site"
        self.target = self.root / "netlify/lib/evolve-inbox"
        self.target.mkdir(parents=True)
        self.commit("function render() {\n  const form = login();\n  return form;\n}\n")
        self.addCleanup(setattr, sync_inbox, "ROOT", sync_inbox.ROOT)
        sync_inbox.ROOT = self.root

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, inbox):
        git = ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid"]
        for name in sync_inbox.FILES:
            (self.source / name).parent.mkdir(parents=True, exist_ok=True)
            (self.source / name).write_text(inbox if name == "src/inbox.mjs" else f"// {name}\n")
        subprocess.run(["git", "init", "-q", str(self.source)], check=True)
        subprocess.run(git + ["-C", str(self.source), "add", "-A"], check=True)
        subprocess.run(git + ["-C", str(self.source), "commit", "-qm", "upstream"], check=True)

    def manifest(self, overlay):
        (self.target / "SOURCE.json").write_text(json.dumps({"site_overlay": overlay} if overlay else {}))

    def test_reapplies_overlay_and_records_published_hash(self):
        overlay = {"purpose": "privacy link", "files": ["src/inbox.mjs"], "edits": [EDIT]}
        self.manifest(overlay)
        sync_inbox.sync(self.source)
        inbox = (self.target / "src/inbox.mjs").read_bytes()
        self.assertIn(b"  const form = login();\n  form.append(privacyLink());\n  return form;", inbox)
        record = json.loads((self.target / "SOURCE.json").read_text())
        self.assertEqual(record["site_overlay"], overlay)
        self.assertEqual(record["files_sha256"]["src/inbox.mjs"], hashlib.sha256(inbox).hexdigest())

    def test_without_overlay_copies_upstream_unchanged(self):
        self.manifest(None)
        sync_inbox.sync(self.source)
        self.assertNotIn(b"privacyLink", (self.target / "src/inbox.mjs").read_bytes())
        self.assertNotIn("site_overlay", json.loads((self.target / "SOURCE.json").read_text()))

    def test_stops_before_writing_when_anchor_moved(self):
        self.manifest({"edits": [EDIT]})
        self.commit("function render() {\n  return signIn();\n}\n")
        with self.assertRaises(SystemExit):
            sync_inbox.sync(self.source)
        self.assertFalse((self.target / "src/inbox.mjs").exists())


if __name__ == "__main__":
    unittest.main()
