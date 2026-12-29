"""The Netlify deploy runs a locked CLI with only the Netlify token, and each workflow job holds one credential."""
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import deploy

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools/netlify-cli"
WORKFLOW = (ROOT / ".github/workflows/hosting.yml").read_text()


def jobs(text):
    """{job id: its lines} for a workflow's top-level jobs."""
    body = text.split("\njobs:\n", 1)[1]
    return dict(re.findall(r"^  ([\w-]+):\n((?:(?:    .*)?\n)*)", body, re.M))


class NetlifyDeploy(unittest.TestCase):
    def test_cli_gets_only_the_netlify_token(self):
        environ = {"PATH": "/usr/bin", "HOME": "/home/runner", "CI": "true", "NETLIFY_AUTH_TOKEN": "netlify",
                   "BUNNY_API_KEY": "bunny", "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "oidc",
                   "ACTIONS_ID_TOKEN_REQUEST_URL": "https://oidc.invalid", "AWS_SECRET_ACCESS_KEY": "aws",
                   "AWS_SESSION_TOKEN": "aws", "GITHUB_TOKEN": "github", "GITHUB_SHA": "0123456789abcdef"}
        calls = []

        def run(command, **kwargs):
            calls.append((command, kwargs))
            return type("Done", (), {"returncode": 0, "stdout": '{"deploy_id": "d1"}', "stderr": ""})()

        with tempfile.TemporaryDirectory() as folder:
            cli = Path(folder) / "netlify"
            cli.write_text("")
            with patch.dict("os.environ", environ, clear=True), patch.object(deploy, "NETLIFY_CLI", cli), \
                    patch("deploy.subprocess.run", run):
                deploy.deploy_netlify()
        (command, kwargs), = calls
        self.assertEqual(command[:2], [str(cli), "deploy"])
        self.assertNotIn("npx", command)
        self.assertIn("0123456789ab", command)
        self.assertEqual(kwargs["env"], {"PATH": "/usr/bin", "HOME": "/home/runner", "CI": "true",
                                         "NETLIFY_AUTH_TOKEN": "netlify"})

    def test_cli_path_is_the_locked_install(self):
        self.assertEqual(deploy.NETLIFY_CLI, CLI / "node_modules/.bin/netlify")

    def test_whole_cli_tree_is_pinned_from_the_npm_registry(self):
        wanted = json.loads((CLI / "package.json").read_text())["dependencies"]["netlify-cli"]
        self.assertRegex(wanted, r"^\d+\.\d+\.\d+$", "pin an exact version")
        lock = json.loads((CLI / "package-lock.json").read_text())
        packages = {path: entry for path, entry in lock["packages"].items() if path}
        self.assertEqual(packages["node_modules/netlify-cli"]["version"], wanted)
        self.assertGreater(len(packages), 100)
        for path, entry in packages.items():
            with self.subTest(path=path):
                self.assertTrue(entry.get("resolved", "").startswith("https://registry.npmjs.org/"), entry.get("resolved"))
                self.assertTrue(entry.get("integrity", "").startswith("sha512-"))


class WorkflowCredentials(unittest.TestCase):
    def test_each_credential_is_only_in_the_jobs_that_use_it(self):
        found = jobs(WORKFLOW)
        self.assertTrue({"verify", "netlify", "bunny", "check", "prune", "monitor", "certificates"} <= set(found))
        for name, lines in found.items():
            with self.subTest(job=name):
                npm = "npm " in lines
                self.assertFalse(npm and ("BUNNY_API_KEY" in lines or "id-token" in lines or "aws-actions" in lines))
                self.assertEqual("id-token: write" in lines, "aws-actions/configure-aws-credentials" in lines)
                if npm:
                    self.assertNotRegex(lines, r"npm (ci|install)(?! --ignore-scripts)")
                    self.assertNotIn("npx", lines)
        self.assertNotIn("NETLIFY_AUTH_TOKEN", found["bunny"] + found["prune"] + found["check"] + found["verify"])
        self.assertNotIn("BUNNY_API_KEY", found["netlify"] + found["check"] + found["verify"])

    def test_deploy_jobs_wait_for_the_main_only_gate(self):
        found = jobs(WORKFLOW)
        self.assertIn("if: github.ref == 'refs/heads/main' && (github.event_name == 'push' || inputs.task == 'deploy')",
                      found["verify"])
        self.assertIn("needs: verify", found["netlify"])
        self.assertIn("needs: verify", found["bunny"])
        self.assertIn("needs: [netlify, bunny]", found["check"])
        self.assertIn("needs: check", found["prune"])
        for name in ("netlify", "bunny", "check", "prune"):
            self.assertNotIn("if:", found[name].split("steps:", 1)[0], f"{name} must not override the gate")


if __name__ == "__main__":
    unittest.main()
