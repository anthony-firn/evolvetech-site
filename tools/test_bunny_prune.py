"""The Bunny prune against a fake storage zone and CDN: no network, no credentials."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import unquote
import deploy
from deploy import C, ROOT, list_bunny, prune_bunny, upload_bunny

STORAGE = f"https://{C['bunny_storage_region']}.storage.bunnycdn.com/zone/"
CDN = f"https://{C['bunny_target']}/"
KEY = "storage-key-must-not-be-printed"
ZONE = {"Name": "zone", "Password": KEY}
ON_MAIN = {"GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/main"}


class FakeBunny:
    """Bunny's account API, one storage zone holding {path: bytes}, and its CDN."""
    def __init__(self, files, custom_404=None, failing=(), bad_entry=None, also_delete=None):
        self.files, self.custom_404, self.failing = dict(files), custom_404, set(failing)
        self.bad_entry, self.also_delete = bad_entry, also_delete  # (folder, entry) to list; path a DELETE also drops
        self.calls = []

    def bunny(self, method, path, data=None):
        self.calls.append((method, path))
        if (method, path) == ("GET", f"/storagezone/{C['bunny_storage_zone']}"):
            return {**ZONE, "Custom404FilePath": self.custom_404}
        if (method, path) == ("POST", f"/pullzone/{C['bunny_pull_zone']}/purgeCache"):
            return None
        raise AssertionError(f"unexpected Bunny API call {method} {path}")

    def request(self, method, url, data=None, headers=None):
        assert url.startswith(STORAGE) and headers["AccessKey"] == KEY, url
        self.calls.append((method, url))
        path = unquote(url[len(STORAGE):])
        if path in self.failing and method in ("PUT", "DELETE"):
            raise RuntimeError(f"{method} {url} returned HTTP 500")
        if method == "PUT":
            self.files[path] = data
        elif method == "DELETE":  # Like Bunny, a folder path deletes everything under it.
            folder = not path or path.endswith("/")
            gone = [name for name in self.files if name == path or (folder and name.startswith(path))]
            for name in gone + ([self.also_delete] if self.also_delete in self.files else []):
                del self.files[name]
        elif method == "GET":
            children = {}
            for name, body in self.files.items():
                if name.startswith(path):
                    head, slash, _ = name[len(path):].partition("/")
                    children[head] = {"ObjectName": head, "Path": f"/zone/{path}", "IsDirectory": bool(slash),
                                      "Length": 0 if slash else len(body)}
            extra = [self.bad_entry[1]] if self.bad_entry and self.bad_entry[0] == path else []
            return list(children.values()) + extra

    def urlopen(self, request, timeout):
        assert request.full_url.startswith(CDN) and not request.has_header("Accesskey"), request.full_url
        path = unquote(request.full_url[len(CDN):])
        if path not in self.files:
            raise HTTPError(request.full_url, 404, "Not Found", {}, None)
        return io.BytesIO(self.files[path])

    def deleted(self):
        return sorted(unquote(url[len(STORAGE):]) for method, url in self.calls if method == "DELETE")

    def purges(self):
        return [call for call in self.calls if call[0] == "POST"]


class PruneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.public, self.save = Path(self.tmp.name) / "public", Path(self.tmp.name) / "bunny-prune"

    def tearDown(self):
        self.tmp.cleanup()

    def site(self, count=60, extra=()):
        """A public/ tree with nested folders, plus Netlify-only files that Bunny never receives."""
        names = [f"index-{i}.html" if i % 3 == 0 else f"play/game-{i % 4}/deep/{i}.js" for i in range(count)]
        for name in [*names, *extra, "_headers", "_redirects", "play/example/_headers"]:
            (self.public / name).parent.mkdir(parents=True, exist_ok=True)
            (self.public / name).write_bytes(f"body of {name}".encode())
        return {path: (self.public / path).read_bytes() for path in deploy.public_files(self.public)}

    def run_prune(self, fake, env=ON_MAIN, **options):
        out = io.StringIO()
        with patch.object(deploy, "bunny", fake.bunny), patch.object(deploy, "request", fake.request), \
                patch.object(deploy, "urlopen", fake.urlopen), patch.dict(os.environ, env), \
                contextlib.redirect_stdout(out):
            try:
                return prune_bunny(public=self.public, save=self.save, **options), out.getvalue()
            finally:
                self.assertNotIn(KEY, out.getvalue())

    def assert_untouched(self, fake):
        self.assertEqual((fake.deleted(), fake.purges()), ([], []))

    def test_removes_only_files_missing_from_public_saves_them_purges_and_rechecks(self):
        files = self.site()
        fake = FakeBunny({**files, "old.css": b"x", "play/removed-game/deep/a.js": b"y"})
        removed, out = self.run_prune(fake)
        self.assertEqual(removed, ["old.css", "play/removed-game/deep/a.js"])
        self.assertEqual(fake.deleted(), removed)
        self.assertEqual(fake.files, files)
        self.assertEqual(len(fake.purges()), 1)
        self.assertIn("  /play/removed-game/deep/a.js", out)
        self.assertEqual((self.save / "removed.txt").read_text(), "/old.css\n/play/removed-game/deep/a.js\n")
        self.assertEqual((self.save / "files/play/removed-game/deep/a.js").read_bytes(), b"y")
        last_delete = max(i for i, call in enumerate(fake.calls) if call[0] == "DELETE")
        self.assertIn(("GET", STORAGE), fake.calls[last_delete:], "the zone is listed again after deleting")

    def test_nothing_stale_changes_nothing(self):
        fake = FakeBunny(self.site())
        self.assertEqual(self.run_prune(fake)[0], [])
        self.assert_untouched(fake)
        self.assertFalse(self.save.exists())

    def test_dry_run_lists_and_changes_nothing(self):
        fake = FakeBunny({**self.site(), "old.css": b"x"})
        removed, out = self.run_prune(fake, dry_run=True)
        self.assertEqual(removed, ["old.css"])
        self.assertIn("(dry run)", out)
        self.assertIn("  /old.css", out)
        self.assert_untouched(fake)
        self.assertFalse(self.save.exists())

    def test_protected_paths_and_custom_404_stay(self):
        files = self.site()
        fake = FakeBunny({**files, "bunnycdn_errors/404.html": b"a", "errors/missing.html": b"b", "old.css": b"c"},
                         custom_404="/errors/missing.html")
        removed, out = self.run_prune(fake)
        self.assertEqual(removed, ["old.css"])
        self.assertIn("2 kept as protected", out)
        self.assertEqual(set(fake.files) - set(files), {"bunnycdn_errors/404.html", "errors/missing.html"})

    def test_cap_refuses_large_prune_unless_the_count_matches(self):
        files, over = self.site(count=600), deploy.PRUNE_LIMIT + 1
        fake = FakeBunny({**files, **{f"old/{i}.js": b"x" for i in range(over)}})
        with self.assertRaisesRegex(SystemExit, "refused, nothing was removed"):
            self.run_prune(fake)
        for wrong in [over - 1, over + 1]:
            with self.assertRaisesRegex(SystemExit, f"expected {wrong} files, but there are {over}"):
                self.run_prune(fake, allow_count=wrong)
        self.assert_untouched(fake)
        removed, out = self.run_prune(fake, dry_run=True)
        self.assertEqual(len(removed), over)
        self.assertIn(f"A real prune would stop here: {over} files is more than 25", out)
        self.assert_untouched(fake)
        self.assertEqual(len(self.run_prune(fake, allow_count=over)[0]), over)
        self.assertEqual(fake.files, files)

    def test_cap_is_also_a_share_of_the_zone(self):
        files = self.site(count=60)  # 5% of 63 files is 3, below the 25-file limit.
        fake = FakeBunny({**files, "a.js": b"1", "b.js": b"2", "c.js": b"3"})
        self.assertEqual(len(self.run_prune(fake, dry_run=True)[0]), 3)
        fake.files["d.js"] = b"4"
        with self.assertRaisesRegex(SystemExit, "more than 3"):
            self.run_prune(fake)
        self.assert_untouched(fake)

    def test_failed_upload_means_no_deletes(self):
        self.site()
        target = "play/game-1/deep/1.js"
        fake = FakeBunny({"old.css": b"x"}, failing={target})
        with patch.object(deploy, "request", fake.request), self.assertRaises(RuntimeError):
            upload_bunny(ZONE, self.public)
        # A failed upload also cancels queued ones, so how many are missing varies.
        with self.assertRaisesRegex(SystemExit, "public/ files are missing on Bunny or differ in size"):
            self.run_prune(fake)
        self.assert_untouched(fake)

    def test_one_file_of_a_different_size_means_no_deletes(self):
        files = self.site()
        fake = FakeBunny({**files, "play/game-1/deep/1.js": b"older", "old.css": b"x"})
        with self.assertRaisesRegex(SystemExit, r"1 public/ files .* \(first: /play/game-1/deep/1.js\)"):
            self.run_prune(fake)
        self.assert_untouched(fake)

    def test_bunny_only_files_are_uploaded_and_never_pruned(self):
        files = self.site()
        only = Path(self.tmp.name) / "bunny-only" / "play/big/runtime.wasm"
        only.parent.mkdir(parents=True)
        only.write_bytes(b"large page code")
        fake = FakeBunny({})
        with patch.object(deploy, "request", fake.request):
            upload_bunny(ZONE, self.public)
        self.assertEqual(fake.files, {**files, "play/big/runtime.wasm": b"large page code"})
        fake.files["old.css"] = b"x"
        self.assertEqual(self.run_prune(fake)[0], ["old.css"])
        self.assertIn("play/big/runtime.wasm", fake.files)

    def test_odd_names_are_encoded_once_and_round_trip(self):
        odd = ["odd name #1?.txt", "100%.css", "ünï/ß 2.js", "a+b&c=d;e.txt"]
        files = self.site(extra=odd)
        fake = FakeBunny({})
        with patch.object(deploy, "request", fake.request):
            upload_bunny(ZONE, self.public)
        self.assertEqual(fake.files, files)
        self.assertFalse({"_headers", "_redirects", "play/example/_headers"} & set(fake.files))
        fake.files.update({"old #2?.js": b"x", "ünï/gone 100%.js": b"y"})
        removed, _ = self.run_prune(fake)
        self.assertEqual(removed, ["old #2?.js", "ünï/gone 100%.js"])
        urls = [url for method, url in fake.calls if method == "DELETE"]
        self.assertIn(STORAGE + "old%20%232%3F.js", urls)
        self.assertIn(STORAGE + "%C3%BCn%C3%AF/gone%20100%25.js", urls)
        self.assertEqual(fake.files, files)
        self.assertEqual((self.save / "files/ünï/gone 100%.js").read_bytes(), b"y")

    def test_listing_walks_nested_folders(self):
        fake = FakeBunny({"a.txt": b"1", "x/y/z/b.txt": b"22", "x/c.txt": b"333"})
        with patch.object(deploy, "request", fake.request):
            self.assertEqual(list_bunny(ZONE), {"a.txt": 1, "x/y/z/b.txt": 2, "x/c.txt": 3})

    def test_bad_listing_entries_stop_before_any_delete(self):
        files = self.site()
        def entry(name, path="/zone/play/", folder=False):
            return {"ObjectName": name, "Path": path, "IsDirectory": folder, "Length": 1}
        for bad in [entry(""), entry("x/"), entry("a/b"), entry("."), entry(".."), entry("..", folder=True),
                    entry("ok.js", path="/zone/"), entry("ok.js", path="/other-zone/play/"),
                    entry("ok.js", path="/zone/play")]:
            with self.subTest(bad=bad):
                fake = FakeBunny({**files, "old.css": b"x"}, bad_entry=("play/", bad))
                with self.assertRaisesRegex(SystemExit, "unexpected entry"):
                    self.run_prune(fake)
                self.assert_untouched(fake)

    def test_a_folder_path_is_never_deleted(self):
        files = self.site()
        sizes = {path: len(body) for path, body in files.items()}
        for bad in ["play/", "", "play/../x", "play//x"]:
            with self.subTest(bad=bad):
                fake = FakeBunny(files)  # No CDN copies, so only this check stands between the path and a DELETE.
                with patch.object(deploy, "list_bunny", lambda zone: {**sizes, bad: 1}), \
                        patch.object(deploy, "PRUNE_COPY_BYTES", 0), self.assertRaisesRegex(SystemExit, "names a folder"):
                    self.run_prune(fake)
                self.assert_untouched(fake)
                self.assertEqual(fake.files, files)

    def test_public_file_missing_after_the_prune_fails(self):
        files = self.site()
        fake = FakeBunny({**files, "old.css": b"x"}, also_delete="play/game-1/deep/1.js")
        with self.assertRaisesRegex(SystemExit, "after removing files, 1 public/ files are missing"):
            self.run_prune(fake)

    def test_failed_delete_still_purges(self):
        fake = FakeBunny({**self.site(), "a.js": b"1", "b.js": b"2"}, failing={"b.js"})
        with self.assertRaises(RuntimeError):
            self.run_prune(fake)
        self.assertEqual(len(fake.purges()), 1)

    def test_copy_failure_stops_before_deleting_and_large_sets_save_the_list_only(self):
        fake = FakeBunny({**self.site(), "a.js": b"1", "b.js": b"2"})
        with patch.object(fake, "urlopen", side_effect=HTTPError(CDN, 404, "Not Found", {}, None)), \
                self.assertRaises(HTTPError):
            self.run_prune(fake)
        self.assert_untouched(fake)
        with patch.object(deploy, "PRUNE_COPY_BYTES", 1):
            removed, out = self.run_prune(fake)
        self.assertEqual(removed, ["a.js", "b.js"])
        self.assertIn("saved the list only", out)
        self.assertEqual((self.save / "removed.txt").read_text(), "/a.js\n/b.js\n")
        self.assertFalse((self.save / "files").exists())

    def test_a_copy_of_the_wrong_size_stops_before_deleting(self):
        fake = FakeBunny({**self.site(), "a.js": b"12345"})
        with patch.object(fake, "urlopen", return_value=io.BytesIO(b"<html>folder index</html>")), \
                self.assertRaises(SystemExit) as stop:
            self.run_prune(fake)
        self.assertIn("not a usable copy", str(stop.exception))
        self.assert_untouched(fake)

    def test_runs_only_in_actions_on_main(self):
        fake = FakeBunny({**self.site(), "old.css": b"x"})
        for env in [{"GITHUB_ACTIONS": "", "GITHUB_REF": "refs/heads/main", "EVOLVETECH_RELEASE": ""},
                    {"GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/feature", "EVOLVETECH_RELEASE": ""},
                    {"GITHUB_ACTIONS": "", "GITHUB_REF": "", "EVOLVETECH_RELEASE": "main"}]:
            for dry_run in [False, True]:
                with self.subTest(env=env, dry_run=dry_run), self.assertRaisesRegex(SystemExit, "only in GitHub"):
                    self.run_prune(fake, env=env, dry_run=dry_run)
        self.assertEqual(fake.calls, [])

    def test_runs_in_a_release_tool_deploy(self):
        fake = FakeBunny({**self.site(), "old.css": b"x"})
        env = {"GITHUB_ACTIONS": "", "GITHUB_REF": "", "EVOLVETECH_RELEASE": "0123456789abcdef" * 2 + "01234567"}
        stale, _ = self.run_prune(fake, env=env, dry_run=True)
        self.assertEqual(stale, ["old.css"])

    def test_command_line_options_are_exact(self):
        for args, message in [(["--allow-large-prune", "45"], "only applies with --prune-bunny"),
                              (["--prune-bunny", "ON"], "invalid choice: 'ON'"),
                              (["--prune-bunny", "On"], "invalid choice: 'On'"),
                              (["--prune-bunny", "on", "--allow-large-prune", "4 5"], "invalid int value")]:
            with self.subTest(args=args):
                result = subprocess.run([sys.executable, str(ROOT / "tools/deploy.py"), *args], capture_output=True,
                                        text=True, timeout=60, env={"PATH": "/usr/bin:/bin"})
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(message, result.stderr)


if __name__ == "__main__":
    unittest.main()
