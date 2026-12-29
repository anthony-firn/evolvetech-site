"""tools/release.py against the real workflows and against throwaway git remotes: no network, no credentials.
Tests that need the bubblewrap sandbox are skipped where it cannot run (the other tests then run steps without it)."""
import contextlib
import errno
import fcntl
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
import release

ROOT = Path(__file__).resolve().parents[1]
HOSTING = (ROOT / ".github/workflows/hosting.yml").read_text()
SHA = "0123456789abcdef" * 2 + "01234567"
PIN = "a" * 40
try:
    BWRAP = subprocess.run(["bwrap", "--ro-bind", "/", "/", "--unshare-pid", "--unshare-net", "true"],
                           capture_output=True, timeout=30).returncode == 0
except (OSError, subprocess.TimeoutExpired):
    BWRAP = False
CONFINE = BWRAP and release.landlock_abi() >= 6
needs_bwrap = unittest.skipUnless(CONFINE, "bubblewrap or Landlock ABI 6 is not available here")
PASS_THROUGH = "import os, sys\ncommand = sys.argv[sys.argv.index('--') + 1:]\nos.execvp(command[0], command)\n"
REGISTRY_ENTRY = {"version": "1.0.0", "resolved": "https://registry.npmjs.org/a/-/a-1.0.0.tgz",
                  "integrity": "sha512-AAAA"}


def runs_in(text, job):
    """The run: values of one job, read without release.py's parser: every line whose key is run:, after any
    list dash, between the job's line and the next line indented two spaces or less."""
    lines = [line for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
    start = lines.index(f"  {job}:") + 1
    found = []
    for line in lines[start:]:
        if len(line) - len(line.lstrip()) <= 2:
            break
        body = line.strip()[2:] if line.strip().startswith("- ") else line.strip()
        if body.startswith("run:"):
            found.append(body[4:].strip())
    return found


def job_steps(text, job):
    """One job's steps as [{key: value}], read without release.py's parser: a "- " line starts a step, a key line
    under it sets a value, and the lines under a key are that value's lines (env: as {name: value}, a | block as
    YAML reads it: each line less the block's indentation)."""
    lines = text.splitlines()
    start = lines.index(f"  {job}:") + 1
    end = next(i for i in range(start, len(lines) + 1) if i == len(lines) or re.match(r" {0,2}\S", lines[i]))
    steps, key, block = [], None, None
    for line in lines[lines.index("    steps:", start) + 1:end]:
        if not line.strip() or line.strip().startswith("#") and block is None:
            continue
        indent = len(line) - len(line.lstrip())
        if block is not None and indent > 8 and indent >= (block or indent):  # block: its indentation, once known
            block = block or indent
            steps[-1][key] += ("\n" if steps[-1][key] else "") + line[block:]
            continue
        block = None
        if line.lstrip().startswith("- "):
            steps.append({})
            line, indent = line.replace("- ", "  ", 1), indent + 2
        name, _, value = line.strip().partition(":")
        if indent == 8:
            key = name
            steps[-1][key] = {} if name == "env" else value.strip()
            if value.strip() == "|":
                steps[-1][key], block = "", 0
        elif key == "env":
            steps[-1]["env"][name] = value.strip().strip("'")
    return steps


def workflows(folder, check, verify=None):
    """check.yml (job static) and hosting.yml (job verify) in folder, each with these step lines."""
    (Path(folder) / ".github/workflows").mkdir(parents=True, exist_ok=True)
    for name, job, steps in (("check.yml", "static", check), ("hosting.yml", "verify", verify or check)):
        (Path(folder) / ".github/workflows" / name).write_text(f"jobs:\n  {job}:\n    steps:\n{steps}")


class Workflows(unittest.TestCase):
    def test_the_tool_deploys_exactly_as_the_hosting_workflow(self):
        self.assertEqual(release.plan_problems(HOSTING), [])
        for job, _, planned in release.DEPLOY:
            expected = runs_in(HOSTING, job)
            self.assertEqual([command for command, _, _, _ in planned] + [release.RECHECK] * (job == "prune"),
                             expected)

    def test_the_tool_renews_certificates_exactly_as_the_hosting_workflow(self):
        self.assertEqual(release.certificate_problems(HOSTING), [])
        job, minutes, planned = release.CERTIFICATES
        steps = job_steps(HOSTING, job)
        self.assertEqual([(step["run"], step.get("env", {})) for step in steps if "run" in step],
                         [(command, env) for command, _, env in planned])
        signed_in = [i for i, step in enumerate(steps)
                     if step.get("uses", "").startswith("aws-actions/configure-aws-credentials@")]
        runs = [i for i, step in enumerate(steps) if "run" in step]
        self.assertEqual(len(signed_in), 1)
        for index, (_, keys, _) in zip(runs, planned):  # AWS keys only after the sign-in, and only where needed
            self.assertEqual(keys, index > signed_in[0] and "renew" in steps[index]["run"])
        self.assertIn(f"  {job}:\n", HOSTING)
        self.assertRegex(HOSTING, rf"\n  {job}:\n(?:    .*\n)*?    timeout-minutes: {minutes}\n")
        self.assertEqual(sorted({name for _, _, env in planned for name, value in env.items()
                                 if value == release.secret(name)}),
                         sorted(set(re.findall(r"secrets\.(\w+)", HOSTING.split(f"\n  {job}:\n")[1]))))
        # Lego is checked against the pinned SHA-256 before it is unpacked, and only the archive is downloaded.
        install = steps[runs[0]]["run"].split("\n")
        self.assertRegex(release.LEGO_SHA256, r"^[0-9a-f]{64}$")
        self.assertEqual([line for line in install if "curl" in line],
                         [f"curl -fsSL {release.LEGO} -o /tmp/lego.tar.gz"])
        check = install.index(f'echo "{release.LEGO_SHA256}  lego.tar.gz" | sha256sum -c -')
        self.assertLess(check, install.index("tar -xzf lego.tar.gz lego"))
        self.assertNotIn("checksums", "\n".join(install))

    def test_lego_is_unpacked_only_if_its_archive_matches_the_pin(self):
        command = release.CERTIFICATES[2][0][0]
        with tempfile.TemporaryDirectory() as folder:
            tools, work = Path(folder) / "bin", Path(folder) / "tmp"
            tools.mkdir()
            work.mkdir()
            (Path(folder) / "lego").write_text("#!/bin/sh\n")
            subprocess.run(["tar", "-czf", str(Path(folder) / "real.tar.gz"), "-C", folder, "lego"], check=True)
            (Path(folder) / "tampered.tar.gz").write_bytes((Path(folder) / "real.tar.gz").read_bytes() + b"\0")
            real = hashlib.sha256((Path(folder) / "real.tar.gz").read_bytes()).hexdigest()
            for archive, pin, works in (("tampered.tar.gz", real, False), ("real.tar.gz", real, True),
                                        ("real.tar.gz", release.LEGO_SHA256, False)):
                with self.subTest(archive=archive, pin=pin[:8]):
                    (work / "lego").unlink(missing_ok=True)
                    # Stands in for curl -fsSL URL -o FILE: "downloads" this archive.
                    (tools / "curl").write_text(f'#!/bin/sh\ncp {Path(folder) / archive} "$4"\n')
                    (tools / "curl").chmod(0o755)
                    script = command.replace("/tmp", str(work)).replace(release.LEGO_SHA256, pin)
                    done = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
                                          env={"PATH": f"{tools}:/usr/bin:/bin"}, capture_output=True, text=True)
                    self.assertEqual((done.returncode == 0, (work / "lego").exists()), (works, works), done.stderr)

    def test_certificate_drift_from_the_workflow_is_found(self):  # the job changes, the tool does not
        renew = "      - run: python3 tools/renew_certificates.py\n"
        sign_in = re.search(r"      - uses: aws-actions/configure-aws-credentials@.*\n(?:        .*\n)+",
                            HOSTING.split("\n  certificates:\n")[1]).group(0)
        install = "      - name: Install ACME client\n"
        drift = {
            "secret moved to the install step": (install, install + "        env:\n"
                                                 "          NETLIFY_AUTH_TOKEN: ${{ secrets.NETLIFY_AUTH_TOKEN }}\n"),
            "secret dropped": ("          ACME_EMAIL: ${{ secrets.ACME_EMAIL }}\n", ""),
            "secret added": ("          LEGO_BINARY: /tmp/lego\n",
                             "          LEGO_BINARY: /tmp/lego\n          GH: ${{ secrets.GITHUB_TOKEN }}\n"),
            "setting changed": ("EXEC_PROPAGATION_TIMEOUT: '1200'", "EXEC_PROPAGATION_TIMEOUT: '60'"),
            "Lego version": ("v5.5.2/lego_v5.5.2_linux", "v5.6.0/lego_v5.5.2_linux"),
            "Lego pin": (release.LEGO_SHA256, "0" * 64),
            "Lego checked against the release's own list": (
                f'echo "{release.LEGO_SHA256}  lego.tar.gz" | sha256sum -c -',
                "awk '$2 == \"lego_v5.5.2_linux_amd64.tar.gz\" {print $1 \"  lego.tar.gz\"}' checksums.txt "
                "| sha256sum -c -"),
            "block line indented": ("          cd /tmp\n", "            cd /tmp\n"),
            "block style": ("run: |\n          curl", "run: |-\n          curl"),
            "step added": (renew, "      - run: python3 tools/other.py\n" + renew),
            "step condition": (renew, renew.replace("- run:", "- if: always()\n        run:")),
            "no AWS sign-in": (sign_in, ""),
            "AWS signs in after": (sign_in, ""),
            "other action": (install, f"      - uses: some/action@{PIN} # v1.0.0\n" + install),
        }
        for label, (old, new) in drift.items():
            with self.subTest(label):
                job = HOSTING.split("\n  certificates:\n")[1]
                self.assertIn(old, job)
                changed = job.replace(old, new, 1) + (sign_in if label == "AWS signs in after" else "")
                text = HOSTING.split("\n  certificates:\n")[0] + "\n  certificates:\n" + changed
                self.assertNotEqual(release.certificate_problems(text), [], label)

    def test_prune_default_is_on_like_the_repository_variable_and_set_in_one_place(self):  # M6
        self.assertIn('--prune-bunny "${BUNNY_PRUNE:-on}"', release.PRUNE)
        self.assertIn(release.PRUNE, runs_in(HOSTING, "prune"))
        env = release.step_env(release.PRUNE, "BUNNY_API_KEY", {"BUNNY_API_KEY": "key-0000000001"}, SHA, None,
                               None, {})
        self.assertNotIn("BUNNY_PRUNE", env)  # The workflow line's own default decides.
        with patch.object(release, "deploy", return_value=0) as deploy:
            release.main(["deploy", SHA])
        self.assertIsNone(deploy.call_args.args[3])

    def test_check_plan_runs_every_test_step_once(self):
        plan, node = release.check_plan(ROOT)
        self.assertEqual(node, "22")
        commands = [entry[0] for entry in plan]
        for name, job in release.CHECK_JOBS:
            for command in runs_in((ROOT / ".github/workflows" / name).read_text(), job):
                self.assertIn(command, commands)
        self.assertEqual(len(plan), len({entry[:2] for entry in plan}))
        self.assertEqual([entry[0] for entry in plan if entry[2]], ["python3 tools/check_demo_freshness.py"])

    def test_comments_anywhere_never_drop_steps(self):  # M2
        full = runs_in(HOSTING, "verify")
        self.assertGreater(len(full), 20)
        for comment in ("# c", "  # c", "    # c", "      # c", "          # c"):
            with self.subTest(comment=comment):
                text = HOSTING.replace("      - run: python3 tools/test_monitor.py\n",
                                       f"{comment}\n      - run: python3 tools/test_monitor.py\n", 1)
                steps = release.workflow_steps(text, "verify")
                self.assertEqual([step["run"] for step in steps if "run" in step], full)

    def test_layouts_it_cannot_read_with_certainty_stop_instead_of_dropping_steps(self):  # M2
        real = (ROOT / ".github/workflows/check.yml").read_text()
        head, steps = real.split("    steps:\n")
        compact = re.sub(r"^  ", "", steps, flags=re.M)  # The list at the same indent as steps: (valid YAML).
        deeper = re.sub(r"^", "  ", steps, flags=re.M)
        for label, rest in (("compact", compact), ("indented 8", deeper)):
            text = head + "    steps:\n" + rest
            with self.subTest(label), tempfile.TemporaryDirectory() as folder:
                (Path(folder) / ".github/workflows").mkdir(parents=True)
                (Path(folder) / ".github/workflows/check.yml").write_text(text)
                with self.assertRaises(SystemExit):
                    release.check_plan(Path(folder), [("check.yml", "static")])

    def test_flow_style_and_quoted_steps_stop_the_reader(self):  # nit: flow style counted
        for step in ("      - {run: echo hidden}\n", '      - "run": echo hidden\n',
                     "      - name: x\n        'uses': a/b@c\n"):
            with self.subTest(step):
                with self.assertRaisesRegex(SystemExit, "refusing to guess"):
                    release.workflow_steps(f"jobs:\n  a:\n    steps:\n      - run: one\n{step}", "a")

    def test_steps_it_cannot_run_the_same_way_stop_the_check(self):  # M2, S11
        ok = "      - run: echo ok\n"
        cases = {
            "if": ok + "      - if: always()\n        run: true\n",
            "block": ok + "      - run: |\n          true\n",
            "continued": ok + "      - run: echo a\n          more\n",
            "secret": ok + "      - run: deploy\n        env:\n          TOKEN: ${{ secrets.TOKEN }}\n",
            "action": ok + f"      - uses: some/action@{PIN}\n",
            "shell": ok + "      - run: true\n        shell: sh\n",
            "checkout ref": f"      - uses: actions/checkout@{PIN}\n        with:\n          ref: other\n" + ok,
            "checkout path": f"      - uses: actions/checkout@{PIN}\n        with:\n          path: sub\n" + ok,
            "job env": "    env:\n      X: y\n" + ok,
            "job defaults": "    defaults:\n      run:\n        shell: sh\n" + ok,
            "hidden run": ok + "    outputs:\n      - run: echo hidden\n",
            "empty": f"      - uses: actions/checkout@{PIN}\n",
            "tab": ok + "\t- run: x\n",
        }
        for label, steps in cases.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as folder:
                workflows(folder, steps)
                with self.assertRaises(SystemExit):
                    release.check_plan(Path(folder))
        for label, top in (("workflow env", "env:\n  X: y\n"),
                           ("workflow defaults", "defaults:\n  run:\n    shell: sh\n")):
            with self.subTest(label), tempfile.TemporaryDirectory() as folder:
                workflows(folder, ok)
                path = Path(folder) / ".github/workflows/hosting.yml"
                path.write_text(top + path.read_text())
                with self.assertRaises(SystemExit):
                    release.check_plan(Path(folder))


class Npm(unittest.TestCase):
    def tree(self, folder, lock, files=()):
        for name in files:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text("x\n")
        (folder / "package-lock.json").write_text(json.dumps(lock))

    def test_the_repository_s_lockfiles_name_only_registry_packages(self):  # must-fix 1a
        self.assertEqual(release.npm_problems(ROOT, "."), [])
        self.assertEqual(release.npm_problems(ROOT, "tools/netlify-cli"), [])

    def test_an_npmrc_npm_would_read_or_a_source_outside_the_registry_is_found(self):  # must-fix 1a
        good = {"lockfileVersion": 3, "packages": {"": {}, "node_modules/a": REGISTRY_ENTRY}}
        bundled = {"lockfileVersion": 3, "packages": {"": {"bundleDependencies": ["a"]}, "node_modules/a": {
            "version": "1.0.0", "inBundle": True}}}  # npm fetched a git dependency for this (poc2/npm_inbundle.py)
        cases = {
            "fine": (good, ["sub/fixture/.npmrc"], 0),
            "npmrc": (good, [".npmrc"], 1),
            "npmrc above": (good, ["../.npmrc"], 1),
            "shrinkwrap": (good, ["npm-shrinkwrap.json"], 1),
            "git": ({"lockfileVersion": 3, "packages": {"node_modules/a": {"resolved": "git+ssh://x/a.git#1"}}}, [], 1),
            "look-alike": ({"lockfileVersion": 3, "packages": {"node_modules/a": {
                "resolved": "https://registry.npmjs.org.example/a.tgz"}}}, [], 1),
            "link": ({"lockfileVersion": 3, "packages": {"node_modules/a": {**REGISTRY_ENTRY, "link": True}}}, [], 1),
            "no source": ({"lockfileVersion": 3, "packages": {"node_modules/a": {"version": "1"}}}, [], 1),
            "bundled": (bundled, [], 1),
            "bundled, registry": ({"lockfileVersion": 3, "packages": {"node_modules/a": {**REGISTRY_ENTRY,
                                                                                         "inBundle": True}}}, [], 1),
            "no integrity": ({"lockfileVersion": 3, "packages": {"node_modules/a": {
                key: value for key, value in REGISTRY_ENTRY.items() if key != "integrity"}}}, [], 1),
            "weak integrity": ({"lockfileVersion": 3, "packages": {"node_modules/a": {
                **REGISTRY_ENTRY, "integrity": "sha1-AAAA"}}}, [], 1),
            "version 1": ({"lockfileVersion": 1, "dependencies": {}}, [], 1),
        }
        for label, (lock, files, found) in cases.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as base:
                copy = Path(base) / "copy"
                (copy / "web").mkdir(parents=True)
                self.tree(copy / "web", lock, files)
                self.assertEqual(len(release.npm_problems(copy, "web")), found, release.npm_problems(copy, "web"))


class Credentials(unittest.TestCase):
    def test_steps_get_only_their_credential_and_never_the_shell_s(self):
        secrets = {"NETLIFY_AUTH_TOKEN": "netlify-0000001", "BUNNY_API_KEY": "bunny-0000001", "AWS": "site-deploy"}
        aws = {"AWS_ACCESS_KEY_ID": "AKIAEXAMPLE", "AWS_SECRET_ACCESS_KEY": "aws-secret-01", "AWS_REGION": "us-east-1"}
        shell = {"PATH": "/usr/bin", "HOME": "/home/me", "GITHUB_TOKEN": "g", "AWS_SECRET_ACCESS_KEY": "a",
                 "NETLIFY_AUTH_TOKEN": "n", "LANG": "C.UTF-8"}
        with patch.dict(os.environ, shell, clear=True):
            plain = release.step_env("x", None, secrets, SHA, None, None, aws)
            netlify = release.step_env("x", "NETLIFY_AUTH_TOKEN", secrets, SHA, None, None, aws)
            bunny = release.step_env("x", "BUNNY_API_KEY", secrets, SHA, "dry-run", 30, aws)
            prune = release.step_env(release.PRUNE, "BUNNY_API_KEY", secrets, SHA, "dry-run", 30, aws)
            monitor = release.step_env("x", "AWS", secrets, SHA, None, None, aws)
        base = {"LANG": "C.UTF-8", "EVOLVETECH_RELEASE": SHA}
        self.assertEqual(plain, base)
        self.assertEqual(netlify, {**base, "NETLIFY_AUTH_TOKEN": "netlify-0000001"})
        self.assertEqual(bunny, {**base, "BUNNY_API_KEY": "bunny-0000001"})
        self.assertEqual(prune, {**bunny, "BUNNY_PRUNE": "dry-run", "LARGE_PRUNE_COUNT": "30"})
        self.assertEqual(monitor, {**base, **aws})

    def test_a_secrets_file_others_can_read_or_a_link_is_refused(self):  # nit: O_NOFOLLOW + fstat
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "release.json"
            path.write_text(json.dumps({"BUNNY_API_KEY": "bunny-0000001"}))
            path.chmod(0o640)
            with patch.object(release, "SECRETS", path), patch.dict(os.environ, {}, clear=True), \
                    self.assertRaisesRegex(SystemExit, "mode 0600"):
                release.load_secrets()
            link = Path(folder) / "link.json"
            link.symlink_to(path)
            path.chmod(0o600)
            with patch.object(release, "SECRETS", link), patch.dict(os.environ, {}, clear=True), \
                    self.assertRaisesRegex(SystemExit, "not a link"):
                release.load_secrets()
            with patch.object(release, "SECRETS", path), \
                    patch.dict(os.environ, {"NETLIFY_AUTH_TOKEN": "netlify-0000001"}, clear=True):
                self.assertEqual(release.load_secrets(), {"BUNNY_API_KEY": "bunny-0000001",
                                                          "NETLIFY_AUTH_TOKEN": "netlify-0000001"})
                self.assertNotIn("NETLIFY_AUTH_TOKEN", os.environ)

    def test_gh_asks_as_the_repository_s_owner_with_the_token_only_in_that_process(self):  # follow-up: gh account
        token, calls = "gho_" + "T" * 36, []

        def run(args, **kwargs):
            calls.append((args, kwargs.get("env")))
            if args[:3] == ["gh", "auth", "token"]:
                return subprocess.CompletedProcess(args, 0 if held else 1, f"{token}\n" * held, "no token" * (not held))
            echoed = (kwargs.get("env") or {}).get("GH_TOKEN", "none")
            return subprocess.CompletedProcess(args, 0, json.dumps([{"status": "in_progress"}]), f"token {echoed}")

        with patch.object(release, "git", return_value="https://github.com/owner-1/site.git"), \
                patch.object(release.shutil, "which", return_value="/usr/bin/gh"), \
                patch.object(release.subprocess, "run", run), patch.dict(os.environ), \
                contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            os.environ.pop("GH_TOKEN", None)
            held = True
            self.assertIs(release.actions_busy(), True)
            self.assertEqual(calls[0], (["gh", "auth", "token", "--hostname", "github.com", "--user", "owner-1"], None))
            self.assertEqual(calls[1][0][:4], ["gh", "run", "list", "-R"])
            self.assertEqual((calls[1][1] or {}).get("GH_TOKEN"), token)  # given to that gh process alone
            self.assertNotIn("GH_TOKEN", os.environ)
            self.assertEqual(release.gh(["api", "user"], "owner-1").stderr, "token ***")  # masked in what gh returns
            held, calls[:] = False, []
            with self.assertRaisesRegex(SystemExit, "gh holds no token for owner-1") as stopped:
                release.actions_busy()  # Fails closed: never asks as gh's active account instead.
        self.assertEqual([args[:3] for args, _ in calls], [["gh", "auth", "token"]])
        self.assertNotIn(token, out.getvalue() + err.getvalue() + str(stopped.exception))
        self.assertFalse([args for args, _ in calls if {"switch", "login", "logout"} & set(args)])

    def test_tool_mounts_bind_what_a_program_runs_from_not_the_rest_of_its_install(self):  # nit: narrow mounts
        with tempfile.TemporaryDirectory() as base:
            prefix = Path(base) / "conda"
            for name in ("bin", "lib", "ssl", "pkgs", "envs"):
                (prefix / name).mkdir(parents=True)
            (prefix / "bin/python3").write_text("")
            with patch.object(release.shutil, "which", lambda name: str(prefix / "bin/python3")):
                binds, path = release.tool_mounts(("python3",))
        self.assertEqual(binds[2::3], [str(prefix / name) for name in ("bin", "lib", "ssl")])
        self.assertEqual(path, [str(prefix / "bin")])

    def test_the_tool_restarts_isolated_so_a_planted_module_never_runs(self):  # M5
        with tempfile.TemporaryDirectory() as folder:
            tools = Path(folder) / "tools"
            tools.mkdir()
            shutil.copy(ROOT / "tools/release.py", tools / "release.py")
            planted = "import sys\nprint('PLANTED', file=sys.stderr)\nraise SystemExit(9)\n"
            for name in ("uuid", "argparse", "json", "subprocess"):
                (tools / f"{name}.py").write_text(planted)
            env = {**os.environ, "PYTHONPATH": str(tools)}
            result = subprocess.run([sys.executable, str(tools / "release.py"), "--help"], cwd=tools, env=env,
                                    capture_output=True, text=True, timeout=60)
            self.assertNotIn("PLANTED", result.stdout + result.stderr)
            self.assertEqual(result.returncode, 0, result.stderr)


class Remotes(unittest.TestCase):
    """A working repository with origin (GitHub, a bare folder here) and the tool's local authority."""
    TOKENS = {"NETLIFY_AUTH_TOKEN": "netlify-token-0001", "BUNNY_API_KEY": "bunny-key-000001", "AWS": "site"}
    AWS = {"AWS_ACCESS_KEY_ID": "AKIA0000EXAMPLE", "AWS_SECRET_ACCESS_KEY": "aws-secret-000001",
           "AWS_SESSION_TOKEN": "aws-session-0001", "AWS_REGION": "us-east-1"}

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.base = base = Path(self.folder.name)
        self.repo, self.state = base / "repo", base / "home/.local/state/evolvetech-release"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(base / "origin")], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        for args in (["config", "user.name", "Test"], ["config", "user.email", "test@example.invalid"],
                     ["remote", "add", "origin", str(base / "origin")],
                     ["remote", "add", "local", str(self.state / "authority.git")]):  # for these tests' own git
            self.git(*args)
        self.jobs = [("netlify", 1, [("echo netlify:${NETLIFY_AUTH_TOKEN:+n}${BUNNY_API_KEY:+b}; "
                                      "echo 'Netlify: production deploy ready: d1'", ".", "NETLIFY_AUTH_TOKEN", True)]),
                     ("bunny", 1, [("echo bunny:${NETLIFY_AUTH_TOKEN:+n}${BUNNY_API_KEY:+b}", ".", "BUNNY_API_KEY",
                                    True)]),
                     ("check", 1, [("echo check:${NETLIFY_AUTH_TOKEN:+n}${BUNNY_API_KEY:+b}", ".", None, False)])]
        self.first = self.commit({".github/workflows/hosting.yml": self.hosting(self.jobs),
                                  "tools/release.py": "# t\n"})
        self.digest = {"tools/release.py": self.git("rev-parse", f"{self.first}:tools/release.py")}
        self.git("push", "-q", "origin", "main")
        self.patches = [patch.object(release, "ROOT", self.repo), patch.object(release, "STATE", self.state),
                        patch.object(release, "NETWORK_ONLY", False),
                        patch.object(release, "SECRETS", base / "home/.config/evolvetech/release.json"),
                        patch.dict(os.environ, {"HOME": str(base / "home")}),
                        patch.object(release, "tool_digest", return_value=self.digest),
                        patch.object(release, "same_node", return_value="v22")]
        if not CONFINE:  # Run steps without the sandbox and Landlock; the sandbox tests are skipped.
            self.patches += [patch.object(release, "need_sandbox", lambda: None),
                             patch.object(release, "LANDLOCK", PASS_THROUGH),
                             patch.object(release, "sandbox", lambda copy, folder, scratch, network, cache, *_:
                                          (["env", "-C", str(copy / folder)], os.environ["PATH"]))]
        for item in self.patches:
            item.start()
        release.local_repo()
        self.git("push", "-q", "local", "main")

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.folder.cleanup()

    @staticmethod
    def hosting(jobs, verify="test -f tools/release.py"):
        """A hosting.yml whose deploy jobs run exactly these stand-in steps."""
        text = (f"jobs:\n  verify:\n    steps:\n      - uses: actions/checkout@{PIN} # v4.4.0\n        with:\n"
                f"          persist-credentials: false\n      - run: {verify}\n")
        for job, _, steps in jobs:
            text += f"  {job}:\n    needs: verify\n    steps:\n"
            for command, folder, holds, _ in steps:
                if holds == "AWS":
                    text += f"      - uses: aws-actions/configure-aws-credentials@{PIN}\n"
                text += f"      - run: {command}\n"
                text += f"        working-directory: {folder}\n" if folder != "." else ""
                if holds and holds != "AWS":
                    text += f"        env:\n          {holds}: ${{{{ secrets.{holds} }}}}\n"
            if job == "prune":
                text += f"      - if: hashFiles('bunny-prune/removed.txt') != ''\n        run: {release.RECHECK}\n"
        return text

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, files, message="change"):
        for name, text in files.items():
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def passed(self, sha, tool=None):
        tree = self.git("rev-parse", f"{sha}^{{tree}}")
        release.write_private(release.record_path(tree), json.dumps(
            {"tree": tree, "passed": True, "finished": "t", "tool": tool or self.digest}))

    def main_on(self, remote):
        listed = self.git("ls-remote", remote, "refs/heads/main").splitlines()
        return [line.split()[0] for line in listed if line.endswith("\trefs/heads/main")][0]

    def deploy(self, sha, jobs=None, dry_run=False, rollback=False, prune=None, authority="origin", busy=False,
               actions_check=True, aws=True):
        """Runs deploy with stand-in jobs; returns (exit code, everything it printed). aws=False leaves the AWS CLI
        to answer (a stand-in on PATH)."""
        jobs = jobs or self.jobs
        out = io.StringIO()
        asked = {"side_effect": busy} if isinstance(busy, BaseException) else {"return_value": busy}
        signed_in = patch.object(release, "aws_credentials", return_value=self.AWS) if aws else contextlib.nullcontext()
        with patch.object(release, "DEPLOY", jobs), patch.object(release, "load_secrets", return_value=self.TOKENS), \
                patch.object(release, "actions_busy", **asked), signed_in, contextlib.redirect_stdout(out):
            try:
                code = release.deploy(sha, dry_run, rollback, prune, None, authority, actions_check)
            except SystemExit as error:
                error.output = out.getvalue()
                raise
        return code, out.getvalue()

    def released(self, jobs, files=None):
        """A commit of main whose hosting.yml runs these jobs, pushed and checked."""
        sha = self.commit({".github/workflows/hosting.yml": self.hosting(jobs), **(files or {})})
        self.git("push", "-q", "origin", "main")
        self.passed(sha)
        return sha

    def decoy(self, ref, sha):
        """A branch whose name ends like ref: git ls-remote matches it by its tail."""
        self.git("push", "-q", "origin", f"{sha}:refs/heads/a/{ref}")  # Listed before the real ref.

    # Merging and syncing

    def test_merge_needs_a_passing_check_by_main_s_tool_then_fast_forwards_every_remote(self):  # S6
        sha = self.commit({"public/a.html": "a"})
        with self.assertRaisesRegex(SystemExit, "No passing check"):
            release.merge(sha, "reviewed", False, "origin")
        self.passed(sha, tool={"tools/release.py": "0" * 40})
        with self.assertRaisesRegex(SystemExit, "release tool other than"):
            release.merge(sha, "reviewed", False, "origin")
        self.passed(sha)
        with contextlib.redirect_stdout(io.StringIO()):
            release.merge(sha, "PR 1, reviewed by B", True, "origin")
            self.assertEqual((self.main_on("origin"), self.main_on("local")), (self.first, self.first))
            release.merge(sha, "PR 1, reviewed by B", False, "origin")
            self.assertEqual((self.main_on("origin"), self.main_on("local")), (sha, sha))
            self.assertEqual(release.read_ledger("origin")[0]["review"], "PR 1, reviewed by B")

    def test_diverged_remotes_stop_merge_and_sync_without_pushing(self):
        ours = self.commit({"a": "1"})
        self.git("push", "-q", "local", "main")
        self.git("reset", "-q", "--hard", self.first)
        theirs = self.commit({"b": "2"})
        self.git("push", "-q", "origin", "main")
        self.passed(theirs)
        with self.assertRaisesRegex(SystemExit, "diverged"):
            release.merge(theirs, "r", False, "origin")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(release.sync(False, "origin"), 1)
        self.assertEqual((self.main_on("origin"), self.main_on("local")), (theirs, ours))

    def test_the_local_authority_follows_and_github_gets_only_merged_commits(self):  # S5
        sha = self.commit({"a": "1"})
        self.git("push", "-q", "origin", "main")
        with contextlib.redirect_stdout(io.StringIO()):
            release.sync(False, "origin")
        self.assertEqual(self.main_on("local"), sha)
        unmerged = self.commit({"b": "2"})
        self.git("push", "-q", "local", "main")  # Pushed by hand, never merged by the tool.
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(release.sync(False, "origin"), 1)  # local ahead never leads.
            self.assertEqual(release.sync(False, "local"), 1)  # As authority it still needs a merge entry.
        self.assertEqual(self.main_on("origin"), sha)
        self.assertIn("no merge of it", out.getvalue())
        self.passed(unmerged)
        with contextlib.redirect_stdout(io.StringIO()):
            release.merge(unmerged, "PR 2", False, "local")
        self.assertEqual(self.main_on("origin"), unmerged)

    def test_while_github_is_down_the_local_authority_decides(self):  # S1, --remote local
        sha = self.commit({"a": "1"})
        self.passed(sha)
        self.git("remote", "set-url", "origin", str(self.base / "unreachable"))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            release.main(["--remote", "local", "merge", sha, "--review", "PR 3"])
            release.main(["--remote", "local", "status"])
        self.assertIn("Skipping origin", out.getvalue())
        self.assertEqual(self.main_on("local"), sha)
        self.assertEqual(self.deploy(sha, authority="local")[0], 0)
        self.assertEqual(release.read_ledger("local")[0]["result"], "ok")
        self.assertIsNone(release.remote_ref("local", release.LOCK))
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            release.main(["--remote", "storagebox", "status"])  # Only origin or local can decide.
        self.git("remote", "set-url", "origin", str(self.base / "origin"))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(release.sync(False, "local"), 0)
        self.assertEqual(self.main_on("origin"), sha)
        self.assertEqual(release.read_ledger("origin")[0]["result"], "ok")

    # Exact refs (M1)

    def test_refs_that_only_end_like_main_the_lock_or_the_ledger_are_ignored(self):  # M1
        unmerged = self.commit({"public/evil.html": "x"}, "unreviewed")
        forged = release.note(json.dumps({"kind": "release", "sha": unmerged, "result": "ok"}))
        self.git("reset", "-q", "--hard", self.first)
        self.decoy(release.MAIN, unmerged)
        self.decoy(release.LOCK, forged)
        self.decoy(release.LEDGER, forged)
        self.assertEqual(release.remote_ref("origin", release.MAIN), self.first)
        self.assertIsNone(release.remote_ref("origin", release.LOCK))
        self.assertIsNone(release.remote_ref("origin", release.LEDGER))
        self.assertEqual(release.read_ledger("origin"), [])
        self.git("fetch", "-q", "origin")  # An ordinary fetch brings the decoy's objects.
        with contextlib.redirect_stdout(io.StringIO()) as out:
            release.sync(False, "origin")
            release.status("origin")
        self.assertEqual((self.main_on("origin"), self.main_on("local")), (self.first, self.first))
        self.assertIn("free", out.getvalue())
        lock = release.take_lock("origin", self.first)
        release.drop_lock("origin", lock)
        with self.assertRaisesRegex(SystemExit, "not held"):
            release.unlock(forged, "origin")

    def test_an_unmerged_commit_on_a_decoy_branch_is_not_deployed(self):  # M1
        unmerged = self.commit({"public/evil.html": "x"}, "unreviewed")
        self.git("reset", "-q", "--hard", self.first)
        self.decoy(release.MAIN, unmerged)
        self.passed(unmerged)
        with self.assertRaisesRegex(SystemExit, "not on origin/main"):
            self.deploy(unmerged)
        self.assertIsNone(release.remote_ref("origin", release.LEDGER))

    # The lock and the ledger

    def test_the_lock_is_exclusive_and_only_its_owner_removes_it(self):
        lock = release.take_lock("origin", self.first)
        with self.assertRaisesRegex(SystemExit, "Another release holds the lock"):
            release.take_lock("origin", self.first)
        with self.assertRaisesRegex(SystemExit, "nothing removed"):
            release.unlock(self.first, "origin")
        with contextlib.redirect_stdout(io.StringIO()):
            release.unlock(lock, "origin")
        self.assertIsNone(release.remote_ref("origin", release.LOCK))

    def test_the_lock_is_dropped_and_the_result_reported_when_the_ledger_write_fails(self):  # S2
        self.passed(self.first)
        with patch.object(release, "append_ledger", side_effect=SystemExit("git ls-remote origin failed")):
            code, out = self.deploy(self.first)
        self.assertEqual(code, 0)
        self.assertIn("not recorded", out)
        self.assertIn(f"Release {self.first[:12]}: ok.", out)
        self.assertIn("Rollback:", out)
        self.assertIsNone(release.remote_ref("origin", release.LOCK))

    def test_a_malformed_ledger_entry_is_skipped(self):  # S9
        tip = None
        for message in ("not json", json.dumps(["a"]), json.dumps({"kind": "release"}),
                        json.dumps({"kind": "release", "sha": self.first, "result": "ok"})):
            tip = release.note(message, tip)
        self.git("push", "-q", "origin", f"{tip}:{release.LEDGER}")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(release.read_ledger("origin"),
                             [{"kind": "release", "sha": self.first, "result": "ok"}])
        self.assertEqual(out.getvalue().count("malformed"), 3)
        self.passed(self.first)
        self.assertEqual(self.deploy(self.first)[0], 0)

    # Deploying

    def test_deploy_runs_each_step_with_its_credential_records_it_and_frees_the_lock(self):
        with self.assertRaisesRegex(SystemExit, "No passing check"):
            self.deploy(self.first)
        self.passed(self.first)
        code, out = self.deploy(self.first, dry_run=True)
        self.assertEqual(code, 0)
        self.assertEqual(re.findall(r"^(\w+):(\w*)$", out, re.M), [("check", "")])  # Dry run: no hosting change.
        self.assertIsNone(release.remote_ref("origin", release.LEDGER))
        code, out = self.deploy(self.first)
        self.assertEqual(code, 0)
        self.assertEqual(re.findall(r"^(\w+):(\w*)$", out, re.M), [("netlify", "n"), ("bunny", "b"), ("check", "")])
        entry = release.read_ledger("origin")[0]
        self.assertEqual((entry["sha"], entry["result"], entry["netlify_deploy"]), (self.first, "ok", "d1"))
        self.assertIsNone(release.remote_ref("origin", release.LOCK))
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o700)

    def test_deploy_refuses_commits_off_main_and_older_ones_without_rollback(self):
        branch = self.commit({"a": "unmerged"})
        self.passed(branch)
        with self.assertRaisesRegex(SystemExit, "not on origin/main"):
            self.deploy(branch)
        self.git("push", "-q", "origin", "main")
        self.passed(self.first)
        self.assertEqual(self.deploy(branch)[0], 0)
        with self.assertRaisesRegex(SystemExit, "older than the last release"):
            self.deploy(self.first)
        self.assertEqual(self.deploy(self.first, rollback=True)[0], 0)

    def test_a_commit_the_tool_cannot_deploy_as_its_workflow_did_is_refused(self):  # S4
        other = self.released([("netlify", 1, [("echo other", ".", "NETLIFY_AUTH_TOKEN", True)])])
        with self.assertRaisesRegex(SystemExit, "deploys differently"):
            self.deploy(other)
        self.git("rm", "-q", "tools/release.py")
        old = self.released(self.jobs)
        self.released(self.jobs, {"tools/release.py": "# t\n"})  # main moves on, with the tool again
        with self.assertRaisesRegex(SystemExit, "predates release.py"):
            self.deploy(old, rollback=True)
        self.assertIsNone(release.remote_ref("origin", release.LOCK))

    def test_a_failed_verify_deploys_nothing_and_is_recorded(self):
        sha = self.commit({".github/workflows/hosting.yml": self.hosting(self.jobs, verify="false")})
        self.git("push", "-q", "origin", "main")
        self.passed(sha)
        with self.assertRaisesRegex(SystemExit, "Verify failed") as stopped:
            self.deploy(sha)
        self.assertNotIn("netlify:", stopped.exception.output)
        self.assertTrue(release.read_ledger("origin")[0]["result"].startswith("stopped: Verify failed"))
        self.assertIsNone(release.remote_ref("origin", release.LOCK))

    def test_deploy_stops_when_it_cannot_tell_whether_actions_is_deploying(self):  # S7
        self.passed(self.first)
        with self.assertRaisesRegex(SystemExit, "no-actions-check"):
            self.deploy(self.first, busy=None)
        with self.assertRaisesRegex(SystemExit, "running in GitHub Actions"):
            self.deploy(self.first, busy=True)
        self.assertEqual(self.deploy(self.first, busy=None, actions_check=False)[0], 0)
        self.assertEqual(release.read_ledger("origin")[0]["actions"], "not checked (--no-actions-check)")
        no_token = SystemExit("gh holds no token for owner-1, who owns the repository on GitHub")
        with self.assertRaisesRegex(SystemExit, "no token for owner-1"):
            self.deploy(self.first, busy=no_token)  # fails closed
        self.assertEqual(len(release.read_ledger("origin")), 1)
        code, out = self.deploy(self.first, busy=no_token, actions_check=False)
        self.assertEqual(code, 0)
        self.assertIn("Note: gh holds no token for owner-1", out)
        self.assertEqual(release.read_ledger("origin")[0]["actions"], "not checked (--no-actions-check)")

    def test_each_job_gets_a_fresh_copy(self):  # S10
        jobs = [("netlify", 1, [("echo planted > public/x.html; echo wrote", ".", "NETLIFY_AUTH_TOKEN", True)]),
                ("bunny", 1, [("test ! -e public/x.html && echo bunny:fresh", ".", "BUNNY_API_KEY", True)])]
        sha = self.released(jobs, {"public/a.html": "a"})
        code, out = self.deploy(sha, jobs=jobs)
        self.assertEqual(code, 0, out)
        self.assertIn("bunny:fresh", out)

    def test_the_prune_backup_is_kept_when_the_prune_fails_partway(self):  # M4
        prune = ("mkdir -p bunny-prune/files && echo /old.html > bunny-prune/removed.txt && "
                 "echo saved > bunny-prune/files/old.html && echo delete failed halfway && exit 1")
        jobs = [("prune", 1, [(prune, ".", "BUNNY_API_KEY", None)])]
        sha = self.released(jobs)
        code, out = self.deploy(sha, jobs=jobs)
        self.assertEqual(code, 1)
        saved = list((self.state / "bunny-prune").glob("*/removed.txt"))
        self.assertEqual(len(saved), 1, out)
        self.assertEqual((saved[0].parent / "files/old.html").read_text(), "saved\n")
        self.assertEqual(release.read_ledger("origin")[0]["result"], f"failed at: {prune}")

    def test_a_step_that_runs_too_long_is_stopped(self):  # nit: timeouts
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()) as out:
            code, output = release.run_step("sleep 30", Path(folder), ".", {}, minutes=0.02)
        self.assertNotEqual(code, 0, out.getvalue())
        self.assertIn("stopped after", output)

    def test_a_step_never_reads_what_is_typed_into_the_tool(self):  # third review: stdin
        read, write = os.pipe()
        os.write(write, b"typed-in\n")
        os.close(write)
        saved = os.dup(0)
        try:
            os.dup2(read, 0)
            with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
                _, output = release.run_step("read -r line || true; echo got:$line", Path(folder), ".", {})
        finally:
            os.dup2(saved, 0)
            os.close(saved)
            os.close(read)
        self.assertIn("got:", output)
        self.assertNotIn("typed-in", output)

    def test_a_check_record_is_private_and_written_whole(self):  # nits: atomic record, STATE 0700
        self.state.chmod(0o755)  # made by an older version, or by hand
        path = release.record_path("t" * 40)
        release.write_private(path, "{}\n")
        self.assertEqual((self.state.stat().st_mode & 0o777, path.stat().st_mode & 0o777), (0o700, 0o600))
        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

    def test_export_writes_the_files_as_a_checkout_does(self):  # S3
        sha = self.commit({".gitattributes": "public/v.js export-subst\npublic/gone.html export-ignore\n",
                           "public/v.js": 'var build = "$Format:%s$";\n', "public/gone.html": "page"})
        with tempfile.TemporaryDirectory() as folder:
            release.export(sha, Path(folder) / "copy")
            self.assertEqual((Path(folder) / "copy/public/v.js").read_text(), 'var build = "$Format:%s$";\n')
            self.assertTrue((Path(folder) / "copy/public/gone.html").exists())

    # The public mirror

    def bare(self, name):
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.base / name)], check=True)
        return self.base / name

    def test_publish_is_manual_and_pushes_only_the_live_release_of_main(self):  # publish on main, manual only
        public = self.bare("public")
        self.git("remote", "add", "public", str(public))
        self.git("config", "--add", "release.public", "public")
        self.passed(self.first)
        code, out = self.deploy(self.first)
        self.assertEqual(code, 0)
        self.assertIn(f"release.py publish {self.first}", out)
        self.assertEqual(subprocess.run(["git", "-C", str(public), "for-each-ref"], capture_output=True,
                                        text=True).stdout, "")  # Nothing went public by itself.
        unmerged = self.commit({"b": "2"})
        with self.assertRaisesRegex(SystemExit, "not on origin/main"):
            release.publish(unmerged, False, "origin")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(release.publish(self.first, False, "origin"), 0)
        self.assertIn("1 commits become public", out.getvalue())
        listed = dict(reversed(line.split("\t")) for line in self.git("ls-remote", "public").splitlines())
        self.assertEqual(listed.get("refs/heads/main"), self.first)
        self.assertLessEqual(set(listed), {"HEAD", "refs/heads/main"})

    def test_a_private_remote_that_reaches_a_public_mirror_by_another_name_url_or_ssh_alias_is_refused(self):  # N2
        public = self.bare("public")
        self.git("remote", "add", "codeberg", str(public))
        self.git("config", "--add", "release.public", "codeberg")
        self.assertEqual(release.remotes("origin"), ["origin", "local"])
        for url in (f"file://{public}", f"{public}/", str(self.base / "x/../public")):
            with self.subTest(url):
                self.git("remote", "set-url", "origin", url)
                with self.assertRaisesRegex(SystemExit, "public mirror"):
                    release.remotes("origin")
        self.git("remote", "set-url", "origin", str(self.base / "origin"))
        self.git("remote", "set-url", "codeberg", str(self.state / "authority.git"))  # the local authority itself
        with self.assertRaisesRegex(SystemExit, "public mirror"):
            release.remotes("local")
        self.git("remote", "set-url", "codeberg", str(public))
        self.git("remote", "set-url", "--add", "--push", "origin", str(public))  # a second push URL
        with self.assertRaisesRegex(SystemExit, "public mirror"):
            release.remotes("origin")
        config = self.base / "ssh_config"
        config.write_text("Host cb\n  HostName codeberg.org\n  User git\n  Port 2222\n")
        with patch.object(release, "SSH", ["ssh", "-F", str(config)]):
            same = {release.place(url) for url in (
                "git@codeberg.org:Owner/site.git", "ssh://git@codeberg.org:22/owner/site",
                "https://codeberg.org/owner/site.git/", "cb:owner/site", "git@cb:owner/site.git", "ssh://cb/owner/site")}
            self.assertEqual(same, {"codeberg.org/owner/site"})  # an alias is the host it names
            self.assertEqual(release.place("https://cb/owner/site"), "cb/owner/site")  # https has no ssh aliases

    def test_the_backup_goes_only_over_ssh_never_to_a_folder_on_this_machine(self):  # review follow-up
        real, sent = subprocess.run, []

        def run(args, *rest, **kwargs):
            if args[0] != "rsync":
                return real(args, *rest, **kwargs)
            sent.append(args)
            return subprocess.CompletedProcess(args, 0, "", "")

        refused = [str(self.base / "box"), "/mnt/hbox_sshfs/evolvetech-release", "file:///mnt/hbox_sshfs/x",
                   "./box:copy", "~/box", "box", "rsync://box/module", "box::module", "-e sh:x", "box:", "box: x",
                   # rsync would read these as options (-e and --rsh pick the program it runs) (second review)
                   "-e.@h:p", "--rsh@h:p", "-f.@h:p", "-M--x@h:p", "-ex@h:p y",
                   # ssh to this machine itself: the copy would resolve links planted in the folder here
                   "localhost:/mnt/hbox_sshfs/x", "u1@localhost.:x", "a.localhost:x", "127.0.0.1:x", "127.1:x",
                   "2130706433:x", "0.0.0.0:x", f"{socket.gethostname()}:x", "loop-alias:x", "six-alias:x",
                   # a name that resolves to this machine (third review), and one that does not resolve
                   "lan.example.invalid:x", "lan-alias:x", "hosts-file.example.invalid:x", "nowhere.example.invalid:x"]
        accepted = ["storagebox:evolvetech-release", "u000000@u000000.example.invalid:backups/evolvetech",
                    "box:/srv/backups", "_u-1.x@box:p"]
        aliases = self.base / "ssh_config"  # ssh -G reads only this, never your own ~/.ssh/config
        aliases.write_text("Host loop-alias\n  HostName 127.0.0.2\nHost six-alias\n  HostName ::1\n"
                           "Host storagebox\n  HostName u000000.example.invalid\n  Port 23\n"
                           "Host lan-alias\n  HostName lan.example.invalid\n")
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:  # this machine's own address, if it has one
            try:
                probe.connect(("192.0.2.1", 9))  # UDP: nothing is sent
                lan = probe.getsockname()[0]
            except OSError:
                lan = "127.0.0.3"
        known = {"u000000.example.invalid": ("203.0.113.5", 22), "box": ("198.51.100.7", 22),
                 "lan.example.invalid": (lan, 22), "hosts-file.example.invalid": ("127.0.1.1", 22)}

        def resolve(host, port, *rest, **kwargs):  # a DNS stand-in: the tests never ask the network
            if host not in known:
                raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", known[host])]

        offline = [patch.object(release, "tips", return_value={}), patch.object(release, "remote_ref", return_value=None)]
        for destination in refused + accepted:
            with self.subTest(destination), patch.object(release, "NETWORK_ONLY", True), \
                    patch.object(release, "SSH", ["ssh", "-F", str(aliases)]), \
                    patch.object(release.socket, "getaddrinfo", resolve), \
                    patch.object(release.subprocess, "run", run), patch.object(
                        release, "config_list", lambda name: [destination] * (name == "release.backup")), \
                    offline[0], offline[1], contextlib.redirect_stdout(io.StringIO()) as out:
                before = len(sent)
                release.back_up()
                release.status("origin")
                if destination in refused:
                    self.assertEqual(len(sent), before, sent[before:])
                    self.assertIn("no backup made", out.getvalue())
                    self.assertIn("REFUSED", out.getvalue())
                else:
                    self.assertEqual(len(sent), before + 1)
                    self.assertTrue(sent[-1][-1].startswith(destination.rstrip("/") + "/"), sent[-1])
                    self.assertEqual(sent[-1][-3], "--", sent[-1])  # no path can be read as an option
                    self.assertNotIn("REFUSED", out.getvalue())

    def test_a_key_path_with_spaces_is_read_whole(self):  # nit: config_list
        self.git("config", "--add", "remote.codeberg.releaseKey", "/keys/my key")
        self.assertEqual(release.config_list("remote.codeberg.releaseKey"), ["/keys/my key"])

    # The Storage Box only gets copies (third review): git never runs in a folder others can write

    def planted_box(self, marker):
        """The Storage Box mount as the review's dotgit PoCs left it: a bare repository (as the earlier docs set it
        up) with a .git planted inside that runs commands when git enters it (fsmonitor, a smudge filter, pushes
        into a work tree, hooks), and an older dated copy, planted the same way, that the next copy links against."""
        box = self.base / "storagebox"
        older = box / "20200101T000000000000Z"
        for folder in (box, older):
            subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(folder)], check=True)
            plant = self.base / f"plant-{folder.name}"
            subprocess.run(["git", "init", "-q", "-b", "main", str(plant)], check=True)
            for key, value in (("core.fsmonitor", f"sh -c 'echo fsmonitor >> {marker}' --"),
                               ("receive.denyCurrentBranch", "updateInstead"),
                               ("filter.evil.smudge", f"sh -c 'echo smudge >> {marker}; cat'")):
                subprocess.run(["git", "-C", str(plant), "config", key, value], check=True)
            for hook in ("pre-receive", "post-update", "push-to-checkout", "reference-transaction"):
                (plant / ".git/hooks" / hook).write_text(f"#!/bin/sh\necho {hook} >> {marker}\n")
                (plant / ".git/hooks" / hook).chmod(0o755)
            (plant / ".git").rename(folder / ".git")
        release.write_private(self.state / "backup-last", older.name + "\n")
        return box, older

    def test_git_never_runs_on_the_box_and_a_git_planted_there_never_runs(self):  # review/dotgit, dotgit2
        marker = self.base / "RAN"
        box, older = self.planted_box(marker)
        self.git("config", "release.backup", str(box))
        self.git("remote", "add", "storagebox", str(box))  # As the earlier docs set the box up: now ignored.
        self.git("config", "--add", "release.mirror", "storagebox")
        sha = self.commit({"a": "1"})
        self.git("push", "-q", "origin", "main")
        self.passed(sha)
        real, calls = subprocess.Popen, []

        def recorded(args, *rest, **kwargs):
            calls.append(([args] if isinstance(args, str) else [str(arg) for arg in args], str(kwargs.get("cwd"))))
            return real(args, *rest, **kwargs)

        with patch.object(subprocess, "Popen", recorded), contextlib.redirect_stdout(io.StringIO()):
            release.merge(sha, "PR 5", False, "origin")
            release.sync(False, "origin")
            code, _ = self.deploy(sha)
        self.assertEqual(code, 0)
        self.assertFalse(marker.exists(), marker.read_text() if marker.exists() else "")
        touching = [args for args, cwd in calls if any(str(box) in item for item in [*args, cwd])]
        self.assertTrue(touching)
        for args in touching:  # Only rsync names the box, only as where the copy goes, and never deletes there.
            self.assertEqual(Path(args[0]).name, "rsync", args)
            self.assertTrue(args[-1].startswith(f"{box}/") and all(str(box) not in item for item in args[:-1]), args)
            self.assertFalse([item for item in args if item.startswith("--delete")], args)
        copies = sorted(path for path in box.iterdir() if path.name[:2] == "20" and path != older)
        self.assertGreaterEqual(len(copies), 3)  # one after the merge, the sync and the deploy
        self.assertTrue((older / ".git").is_dir() and (older / "HEAD").is_file())  # nothing deleted there
        newest = copies[-1]
        self.assertEqual(oct((newest / "HEAD").stat().st_mode & 0o077), "0o0")
        heads = (newest / "refs/heads/main").read_text().strip() if (newest / "refs/heads/main").exists() else ""
        self.assertEqual(heads, sha)
        self.assertEqual((self.main_on("origin"), self.main_on("local")), (sha, sha))

    def test_git_talks_only_to_network_remotes_and_the_local_authority(self):
        with patch.object(release, "NETWORK_ONLY", True):
            for action in (lambda: release.remote_ref("origin", release.MAIN), lambda: release.sync(False, "origin")):
                with self.assertRaisesRegex(SystemExit, "folder on this machine"), \
                        contextlib.redirect_stdout(io.StringIO()):
                    action()
            self.assertEqual(release.remote_ref("local", release.MAIN), self.first)

    def test_restore_refuses_a_tampered_backup_and_never_runs_it_then_takes_a_plain_one(self):
        marker = self.base / "RAN"
        box = self.base / "storagebox"
        box.mkdir()
        self.git("config", "release.backup", str(box))
        sha = self.commit({"a": "1"})
        self.git("push", "-q", "origin", "main")
        self.passed(sha)
        with contextlib.redirect_stdout(io.StringIO()):
            release.merge(sha, "PR 6", False, "origin")
        [copy] = box.iterdir()
        authority = self.state / "authority.git"
        with self.assertRaisesRegex(SystemExit, "exists"):
            release.restore(str(copy))
        authority.rename(self.base / "lost")

        def dotgit(folder):
            subprocess.run(["git", "init", "-q", "-b", "main", str(folder / "w")], check=True)
            subprocess.run(["git", "-C", str(folder / "w"), "config", "core.fsmonitor",
                            f"sh -c 'echo fsmonitor >> {marker}' --"], check=True)
            (folder / "w/.git").rename(folder / ".git")
            shutil.rmtree(folder / "w")

        def hook(folder):
            (folder / "hooks").mkdir(exist_ok=True)
            (folder / "hooks/post-checkout").write_text(f"#!/bin/sh\necho hook >> {marker}\n")
            (folder / "hooks/post-checkout").chmod(0o700)

        def corrupt(folder):
            loose = next(path for path in (folder / "objects").glob("??/*"))
            loose.chmod(0o600)
            loose.write_bytes(b"not an object")

        tampering = {
            ".git": dotgit, "hook": hook, "corrupt object": corrupt,
            "gitfile": lambda folder: (folder / ".git").write_text(f"gitdir: {self.base}/elsewhere\n"),
            "config": lambda folder: subprocess.run(["git", "config", "--file", str(folder / "config"),
                                                     "core.fsmonitor", f"echo >> {marker}"], check=True),
            "alternates": lambda folder: (folder / "objects/info").mkdir(exist_ok=True) or (
                folder / "objects/info/alternates").write_text(f"{self.base}/origin/objects\n"),
            "link": lambda folder: (folder / "refs/heads/x").symlink_to("/etc/hostname"),
        }
        for label, change in tampering.items():
            with self.subTest(label):
                bad = self.base / f"bad-{label}"
                shutil.copytree(copy, bad, symlinks=True)
                change(bad)
                with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
                    release.restore(str(bad))
                self.assertFalse(os.path.lexists(authority))
        self.assertFalse(marker.exists(), marker.read_text() if marker.exists() else "")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(release.main(["restore", str(copy)]), 0)
        self.assertIn(sha, out.getvalue())
        self.assertEqual(release.remote_ref("local", release.MAIN), sha)
        self.assertEqual(release.read_ledger("local")[0]["review"], "PR 6")

    # Certificates: hosting.yml's certificates job, run daily from main

    ACME = {**TOKENS, "ACME_EMAIL": "acme-0000001@example.invalid"}
    SEEN = {"www.example.invalid via cdn.example.invalid": "2027-02-03T00:00:00+00:00",
            "example.invalid via cdn.example.invalid": "error: certificate has expired"}
    RENEWAL = [("echo lego > $HOME/lego; echo install:${NETLIFY_AUTH_TOKEN:+n}${BUNNY_API_KEY:+b}${ACME_EMAIL:+e}"
                "${AWS_ACCESS_KEY_ID:+a}", False, {}),
               ("cat $HOME/lego; echo renew:${NETLIFY_AUTH_TOKEN:+n}${BUNNY_API_KEY:+b}${ACME_EMAIL:+e}"
                "${AWS_ACCESS_KEY_ID:+a}:$LEGO_RENEW_FORCE:$LEGO_BINARY; "
                "echo 'Certificates installed on both CDNs; renewed.'", True,
                {**{name: release.secret(name) for name in ("BUNNY_API_KEY", "NETLIFY_AUTH_TOKEN", "ACME_EMAIL")},
                 "LEGO_BINARY": "/tmp/lego", "LEGO_RENEW_FORCE": release.FORCE})]

    @staticmethod
    def renewing(planned):
        """A hosting.yml certificates job (to follow the deploy jobs) that runs these stand-in steps."""
        text, signed = (f"  certificates:\n    timeout-minutes: 1\n    steps:\n      - uses: actions/checkout@{PIN} "
                        "# v4.4.0\n        with:\n          persist-credentials: false\n"), False
        for command, keys, env in planned:
            if keys and not signed:
                text += (f"      - uses: aws-actions/configure-aws-credentials@{PIN} # v4.3.1\n        with:\n"
                         "          aws-region: us-east-1\n")
                signed = True
            text += ("      - run: |\n" + "".join(f"          {line}\n" for line in command.split("\n"))
                     if "\n" in command else f"      - run: {command}\n")
            text += "        env:\n" * bool(env) + "".join(f"          {name}: {value}\n" for name, value in env.items())
        return text

    def main_renewing(self, planned, files=None):
        """main with a hosting.yml whose certificates job runs these steps, pushed to origin (as anyone holding the
        owner's token could) but not checked: self.passed(sha) checks it."""
        sha = self.commit({".github/workflows/hosting.yml": self.hosting(self.jobs) + self.renewing(planned),
                           **(files or {})})
        self.git("push", "-q", "origin", "main")
        return sha

    def renew(self, dry_run=False, force=False, planned=None, tokens=None, seen=None, aws=True):
        """Runs certificates with stand-in steps; returns (exit code, everything it printed). aws=False leaves the
        AWS CLI to answer (a stand-in on PATH)."""
        out = io.StringIO()
        signed_in = [patch.object(release, "aws_credentials", return_value=self.AWS)] if aws else []
        with patch.object(release, "CERTIFICATES", ("certificates", 1, planned or self.RENEWAL)), \
                patch.object(release, "load_secrets", return_value=dict(tokens or self.ACME)), \
                contextlib.ExitStack() as stack, \
                patch.object(release, "expiry_seen", return_value=seen or self.SEEN), contextlib.redirect_stdout(out):
            for item in signed_in:
                stack.enter_context(item)
            try:
                code = release.certificates(dry_run, "origin", force)
            except SystemExit as error:
                error.output = out.getvalue()
                raise
        return code, out.getvalue()

    def last_run(self):
        return release.read_runs()[-1]

    def test_certificates_runs_main_s_steps_each_with_its_credentials_and_records_every_run(self):
        sha = self.main_renewing(self.RENEWAL)
        self.passed(sha)
        code, out = self.renew(dry_run=True)  # The install step runs; the renewal holds credentials: skipped.
        self.assertEqual(code, 0, out)
        self.assertEqual(re.findall(r"^(install|renew):(.*)$", out, re.M), [("install", "")])
        self.assertIn("would run: cat $HOME/lego", out)
        run = self.last_run()
        self.assertEqual((run["result"], run["commit"], run["expiry"], [s["code"] for s in run["steps"]]),
                         ("dry-run", sha, self.SEEN, [0, None]))
        code, out = self.renew()
        self.assertEqual(code, 0, out)
        self.assertEqual(re.findall(r"^(install|renew):(.*)$", out, re.M),
                         [("install", ""), ("renew", "nbea:false:/tmp/lego")])
        self.assertIn("lego\n", out)  # what the install step left for the renewal
        self.assertEqual((self.last_run()["result"], self.last_run()["renewed"]), ("ok", True))
        self.assertEqual(re.findall(r"^renew:.*$", self.renew(force=True)[1], re.M), ["renew:nbea:true:/tmp/lego"])
        self.assertEqual(len(release.read_runs()), 3)
        path = self.state / "certificates.jsonl"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("acme-0000001", path.read_text())
        with contextlib.redirect_stdout(io.StringIO()) as out:
            release.status("origin")
        self.assertIn("Expiry: earliest seen 2027-02-03T00:00:00+00:00", out.getvalue())
        self.assertIn("1 of 2 reads failed", out.getvalue())

    def test_certificates_stops_before_any_step_unless_it_is_main_s_tool_main_s_job_and_every_credential(self):
        self.passed(self.main_renewing(self.RENEWAL))
        tokens = {name: value for name, value in self.ACME.items() if name != "ACME_EMAIL"}
        with self.assertRaisesRegex(SystemExit, r"Missing \['ACME_EMAIL'\]") as stopped:
            self.renew(tokens=tokens)
        self.assertEqual(self.renew(dry_run=True, tokens=tokens)[0], 0)  # A dry run needs none.
        with patch.object(release, "tool_digest", return_value={"tools/release.py": "0" * 40}):
            with self.assertRaisesRegex(SystemExit, "not the one on origin/main") as stopped:
                self.renew()
            self.assertIn("a real run would stop here", self.renew(dry_run=True)[1])
        moved = [(self.RENEWAL[0][0], False, {"BUNNY_API_KEY": release.secret("BUNNY_API_KEY")}), self.RENEWAL[1]]
        self.passed(self.main_renewing(moved))  # main's job gives the install step a token the tool would not
        with self.assertRaisesRegex(SystemExit, "renews differently") as stopped:
            self.renew()
        self.assertNotRegex(stopped.exception.output, "(?m)^install:")
        self.assertTrue(self.last_run()["result"].startswith("stopped: "))
        self.assertEqual(len(release.read_runs()), 5)  # every run is recorded, stopped ones too

    def test_a_failed_step_ends_the_job_and_a_second_run_waits_for_none(self):
        failing = [("echo broken; exit 3", False, {}), self.RENEWAL[1]]
        self.passed(self.main_renewing(failing))
        code, out = self.renew(planned=failing)
        self.assertEqual(code, 1)
        self.assertNotIn("renew:", out)
        self.assertEqual(self.last_run()["result"], "failed at: echo broken; exit 3")
        self.passed(self.main_renewing(self.RENEWAL))
        release.private_dir(self.state)
        with open(self.state / "certificates.lock", "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            with self.assertRaisesRegex(SystemExit, "in progress"):
                self.renew()
        self.assertEqual(self.renew()[0], 0)

    def test_certificates_never_run_a_main_that_main_s_tool_has_not_checked(self):  # second review M1
        sha = self.main_renewing(self.RENEWAL)  # pushed straight to main: never checked, never merged with the tool
        with self.assertRaisesRegex(SystemExit, f"No passing check for {sha}") as stopped:
            self.renew()
        self.assertIn(f"run `python3 -I tools/release.py check {sha}`, then `python3 -I tools/release.py "
                      "certificates`", str(stopped.exception))
        self.assertNotRegex(stopped.exception.output, "(?m)^(install|renew):")  # no step ran, none got a credential
        run = self.last_run()
        self.assertEqual((run["commit"], run["steps"]), (sha, []))
        self.assertTrue(run["result"].startswith(f"stopped: No passing check for {sha}"), run["result"])
        code, out = self.renew(dry_run=True)  # A dry run only notes it.
        self.assertEqual(code, 0, out)
        self.assertIn(f"Note: No passing check for {sha}", out)
        self.assertIn("A real run would stop here.", out)
        self.passed(sha, tool={"tools/release.py": "0" * 40})  # checked, but by a release tool other than main's
        with self.assertRaisesRegex(SystemExit, "made by a release tool other than the one on origin/main"):
            self.renew()
        self.passed(sha)
        self.assertEqual(self.renew()[0], 0)

    # AWS: long-term keys never reach a step (second review, item 3)

    LONG_TERM = {"AccessKeyId": "AKIALONGTERM00001", "SecretAccessKey": "long-term-secret-0001"}
    SESSION = {"AccessKeyId": "ASIAPROFILE000001", "SecretAccessKey": "profile-secret-0001",
               "SessionToken": "profile-session-0001"}
    ISSUED = {"AccessKeyId": "ASIAFEDERATED0001", "SecretAccessKey": "federated-secret-0001",
              "SessionToken": "federated-token-0001"}
    # The AWS keys a step holds, as a short hash: printed whole they would be masked.
    SHOW_AWS = ('echo "aws:$(printf %s "${AWS_ACCESS_KEY_ID:-}:${AWS_SECRET_ACCESS_KEY:-}:${AWS_SESSION_TOKEN:-}" '
                '| sha256sum | cut -c1-16)"')

    @staticmethod
    def aws_hash(keys):
        joined = ":".join(keys.get(name, "") for name in ("AccessKeyId", "SecretAccessKey", "SessionToken"))
        return "aws:" + hashlib.sha256(joined.encode()).hexdigest()[:16]

    IAM_USER = "arn:aws:iam::103156383756:user/evolvetech-release"
    ROOT_USER = "arn:aws:iam::103156383756:root"

    def fake_aws(self, exported, sts=True, identity=IAM_USER):
        """An AWS CLI stand-in first on PATH: get-caller-identity answers this ARN; export-credentials prints these
        keys; get-federation-token issues ISSUED, or with sts=False refuses (naming the long-term secret and the
        ARN, as AWS's errors do). Returns the log of every call's arguments."""
        folder, log = self.base / "fake-aws", self.base / "aws-calls.jsonl"
        folder.mkdir(exist_ok=True)
        answer = {"Version": 1, **exported}
        (folder / "aws").write_text(f"""#!{sys.executable} -I
import json, sys
args = sys.argv[1:]
with open({str(log)!r}, "a") as handle:
    handle.write(json.dumps(args) + "\\n")
if args[:2] == ["sts", "get-caller-identity"]:
    print({json.dumps(json.dumps({"UserId": "AIDA0000EXAMPLE", "Account": "103156383756", "Arn": identity}))})
elif args[:2] == ["configure", "export-credentials"]:
    print({json.dumps(json.dumps(answer))})
elif args[:2] == ["sts", "get-federation-token"] and {sts}:
    print({json.dumps(json.dumps({"Credentials": self.ISSUED}))})
else:
    sys.exit("An error occurred (AccessDenied): User: {identity} (long-term-secret-0001) may not call "
             + " ".join(args[:2]))
""")
        (folder / "aws").chmod(0o755)
        self.patches.append(patch.dict(os.environ, {"PATH": f"{folder}:{os.environ['PATH']}"}))
        self.patches[-1].start()
        return log

    def aws_calls(self, log):
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def renewing_aws(self):
        planned = [(f"{self.SHOW_AWS}; echo install", False, {}),
                   (f"{self.SHOW_AWS}; echo 'Certificates installed on both CDNs; renewed.'", True,
                    {name: release.secret(name) for name in ("BUNNY_API_KEY", "NETLIFY_AUTH_TOKEN", "ACME_EMAIL")})]
        self.passed(self.main_renewing(planned, {"hosting.json": (ROOT / "hosting.json").read_text()}))
        return planned

    def test_long_term_aws_keys_reach_no_step_each_gets_a_session_allowed_only_what_it_needs(self):
        log, planned = self.fake_aws(self.LONG_TERM), self.renewing_aws()
        code, out = self.renew(planned=planned, aws=False)
        self.assertEqual(code, 0, out)
        install, renewal = re.findall(r"^aws:\w+$", out, re.M)
        self.assertEqual(install, self.aws_hash({}))  # the install step: no AWS at all
        self.assertEqual(renewal, self.aws_hash(self.ISSUED))  # the renewal: the issued session, never the IAM user
        calls = self.aws_calls(log)
        self.assertEqual([call[:2] for call in calls], [["sts", "get-caller-identity"],
                                                        ["configure", "export-credentials"],
                                                        ["sts", "get-federation-token"]])
        asked = dict(zip(calls[2][2::2], calls[2][3::2]))
        # The real names, from main's hosting.json: the ACME state object, the challenge records of the names the
        # certificate covers (the app hosts past "off" included), nothing else.
        self.assertEqual(json.loads(asked.pop("--policy")), {"Version": "2012-10-17", "Statement": [
            {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject"],
             "Resource": "arn:aws:s3:::evolvetech-dev-certificates-103156383756/acme-state.tar.gz"},
            {"Effect": "Allow", "Action": ["route53:ChangeResourceRecordSets"],
             "Resource": "arn:aws:route53:::hostedzone/Z0149185AV75JWIJUZCX",
             "Condition": {"ForAllValues:StringEquals": {
                 "route53:ChangeResourceRecordSetsNormalizedRecordNames": [
                     "_acme-challenge.www.evolvetech.dev", "_acme-challenge.evolvetech.dev",
                     "_acme-challenge.drive.evolvetech.dev", "_acme-challenge.health.evolvetech.dev"],  # mail is off
                 "route53:ChangeResourceRecordSetsRecordTypes": ["TXT"],
                 "route53:ChangeResourceRecordSetsActions": ["UPSERT", "DELETE"]}}}]})
        self.assertEqual(asked, {"--profile": "site", "--name": "evolvetech-certificates", "--duration-seconds": "900",
                                 "--output": "json"})
        self.assertIn('/acme-state.tar.gz"', (ROOT / "tools/renew_certificates.py").read_text())
        hook = (ROOT / "tools/acme_dns.py").read_text()  # what the policy allows is what the hook does
        self.assertEqual(re.findall(r'route53_change\("(\w+)", fqdn, "(\w+)"', hook),
                         [("UPSERT", "TXT"), ("DELETE", "TXT")])
        for value in (*self.LONG_TERM.values(), *self.ISSUED.values()):
            self.assertNotIn(value, out)
        self.assertNotIn("long-term-secret-0001", (self.state / "certificates.jsonl").read_text())

        self.fake_aws(self.LONG_TERM, sts=False)  # STS refuses: the renewal does not run at all
        with self.assertRaisesRegex(SystemExit, "no session for the certificates step") as stopped:
            self.renew(planned=planned, aws=False)
        for value in ("long-term-secret-0001", "arn:aws"):
            self.assertNotIn(value, str(stopped.exception) + stopped.exception.output)
        self.assertEqual(len(re.findall(r"^aws:", stopped.exception.output, re.M)), 1)  # the install step alone

    def test_a_profile_s_own_session_is_passed_on_as_it_is_and_said_so_only_when_someone_is_watching(self):
        log, planned = self.fake_aws(self.SESSION, identity="arn:aws:sts::103156383756:assumed-role/admin/me"), \
            self.renewing_aws()
        with patch.object(release, "unattended", return_value=False):
            code, out = self.renew(planned=planned, aws=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(re.findall(r"^aws:\w+$", out, re.M), [self.aws_hash({}), self.aws_hash(self.SESSION)])
        self.assertEqual([call[:2] for call in self.aws_calls(log)], [["sts", "get-caller-identity"],
                                                                      ["configure", "export-credentials"]])
        self.assertIn("so it may do what the profile may", out)
        self.assertNotIn("arn:aws", out)
        # Unattended (the timer's service): a session is refused before any step; only an IAM user's keys will do.
        with patch.dict(os.environ, {"INVOCATION_ID": "c" * 32}), \
                self.assertRaisesRegex(SystemExit, "Unattended .* set AWS_PROFILE to evolvetech-release") as stopped:
            self.renew(planned=planned, aws=False)
        self.assertNotRegex(stopped.exception.output, "(?m)^aws:")
        self.assertEqual(self.last_run()["steps"], [])

    def test_the_root_user_is_refused_before_any_step_however_it_signs_in(self):  # third review M2
        planned = self.renewing_aws()
        for exported in (self.SESSION, self.LONG_TERM):  # aws login as root; root's own access keys
            with self.subTest(exported["AccessKeyId"]):
                log = self.fake_aws(exported, identity=self.ROOT_USER)
                with patch.object(release, "unattended", return_value=False), \
                        self.assertRaisesRegex(SystemExit, "is the account's root user") as stopped:
                    self.renew(planned=planned, aws=False)
                self.assertNotRegex(stopped.exception.output, "(?m)^aws:")  # no step ran
                self.assertEqual(self.last_run()["steps"], [])
                self.assertEqual(self.aws_calls(log)[-1][:2], ["sts", "get-caller-identity"])  # nothing exported
                self.assertNotIn("arn:aws", str(stopped.exception) + stopped.exception.output)
                log.unlink()
        jobs = [("check", 1, [(self.SHOW_AWS, ".", "AWS", True)])]  # deploy: the monitor update
        sha = self.released(jobs, {"hosting.json": (ROOT / "hosting.json").read_text()})
        with patch.object(release, "unattended", return_value=False), \
                self.assertRaisesRegex(SystemExit, "is the account's root user") as stopped:
            self.deploy(sha, jobs=jobs, aws=False)
        self.assertNotRegex(stopped.exception.output, "(?m)^aws:")
        self.assertNotIn("arn:aws", str(stopped.exception) + stopped.exception.output)

    def test_an_iam_user_gets_a_limited_session_unattended_too(self):  # third review M2
        log, planned = self.fake_aws(self.LONG_TERM), self.renewing_aws()
        with patch.dict(os.environ, {"INVOCATION_ID": "d" * 32}):
            code, out = self.renew(planned=planned, aws=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(re.findall(r"^aws:\w+$", out, re.M), [self.aws_hash({}), self.aws_hash(self.ISSUED)])
        self.assertIn("AWS: profile site is not root.", out)
        self.assertEqual([call[:2] for call in self.aws_calls(log)][-1], ["sts", "get-federation-token"])

    def test_aws_policies_come_from_main_s_hosting_json_only_with_plain_names(self):  # third review
        good = json.loads((ROOT / "hosting.json").read_text())
        self.assertEqual(json.loads((ROOT / "docs/aws-iam-evolvetech-release.json").read_text()),
                         release.aws_user_policy(good))  # the policy docs/local-release.md has him attach
        host = {"host": "x.evolvetech.dev", "app": "x", "kind": "static", "path": "/play/x/", "stage": "off"}
        for name, value in [("certificate_bucket", "b/*"), ("route53_zone", "*"), ("monitor_function", "f:*"),
                            ("hostname", "*.example.invalid"), ("hostname", "localhost"),
                            ("certificate_role", "arn:aws:iam::103156383756:root"), ("route53_zone", 7),
                            *(("app_hosts", [{**host, **change}]) for change in (
                                {"host": "*.evolvetech.dev"}, {"host": "x.example.org"}, {"host": "X.evolvetech.dev"},
                                {"host": "evolvetech.dev"}, {"host": 7}, {"stage": "on"})),
                            ("app_hosts", ["x.evolvetech.dev"])]:
            with self.subTest(f"{name}={value}"):
                sha = self.commit({"hosting.json": json.dumps({**good, name: value})})
                with self.assertRaisesRegex(SystemExit, "plain names for the AWS policies"):
                    release.hosting_config(sha)
        sha = self.commit({"hosting.json": json.dumps(good)})
        self.assertEqual(release.hosting_config(sha), good)

    def test_the_iam_user_may_answer_for_every_app_host_and_each_session_only_for_those_past_off(self):
        config = json.loads((ROOT / "hosting.json").read_text())
        for entry, stage in zip(config["app_hosts"], ("live", "off", "off")):
            entry["stage"] = stage
        named = lambda policy: policy["Statement"][1]["Condition"]["ForAllValues:StringEquals"][
            "route53:ChangeResourceRecordSetsNormalizedRecordNames"]
        www = ["_acme-challenge.www.evolvetech.dev", "_acme-challenge.evolvetech.dev"]
        self.assertEqual(named(release.aws_policy(config, "certificates")), www + ["_acme-challenge.drive.evolvetech.dev"])
        self.assertEqual(named(release.aws_user_policy(config)), www + [
            f"_acme-challenge.{host}.evolvetech.dev" for host in ("drive", "health", "mail")])
        self.assertEqual(release.aws_user_policy(config), release.aws_user_policy(json.loads((ROOT / "hosting.json").read_text())))
        self.assertEqual(named(release.aws_policy({**config, "app_hosts": []}, "certificates")), www)

    def test_the_monitor_update_gets_a_session_allowed_only_to_update_the_monitor_s_code(self):
        log = self.fake_aws(self.LONG_TERM)
        self.AWS = {"AWS_ACCESS_KEY_ID": self.LONG_TERM["AccessKeyId"], "AWS_REGION": "us-east-1",
                    "AWS_SECRET_ACCESS_KEY": self.LONG_TERM["SecretAccessKey"]}  # what export-credentials gave
        jobs = [("check", 1, [(self.SHOW_AWS, ".", None, False), (self.SHOW_AWS, ".", "AWS", True)])]
        sha = self.released(jobs, {"hosting.json": (ROOT / "hosting.json").read_text()})
        code, out = self.deploy(sha, jobs=jobs)
        self.assertEqual(code, 0, out)
        self.assertEqual(re.findall(r"^aws:\w+$", out, re.M), [self.aws_hash({}), self.aws_hash(self.ISSUED)])
        calls = self.aws_calls(log)
        self.assertEqual([call[:2] for call in calls], [["sts", "get-federation-token"]])
        asked = dict(zip(calls[0][2::2], calls[0][3::2]))
        self.assertEqual(json.loads(asked["--policy"])["Statement"], [
            {"Effect": "Allow", "Action": ["lambda:UpdateFunctionCode"],
             "Resource": "arn:aws:lambda:us-east-1:103156383756:function:evolvetech-monitor"}])
        self.assertEqual((asked["--name"], asked["--duration-seconds"]), ("evolvetech-monitor", "900"))
        for value in (*self.LONG_TERM.values(), *self.ISSUED.values()):
            self.assertNotIn(value, out)

    def test_status_says_plainly_when_every_expiry_read_failed(self):  # second review nit
        self.passed(self.main_renewing(self.RENEWAL))
        self.renew()
        expired = {name: "error: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: certificate has expired"
                   for name in self.SEEN}
        self.renew(seen=expired)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            release.status("origin")
        said = re.search(r"Expiry: (.*)", out.getvalue()).group(1)
        self.assertTrue(said.startswith("EVERY READ FAILED (2), as when a certificate has expired"), said)
        self.assertIn("certificate has expired; last read 2027-02-03T00:00:00+00:00", said)

    def test_a_failed_service_is_recorded_once_whether_release_py_ran_or_not(self):  # second review nits
        units = ROOT / "tools/systemd"
        self.assertIn("\nOnFailure=evolvetech-certificates-failed.service\n",
                      (units / "evolvetech-certificates.service").read_text())
        lines = (units / "evolvetech-certificates-failed.service").read_text().replace("\\\n", " ").splitlines()
        starts = [line.split("=", 1)[1] for line in lines if line.startswith("ExecStart=")]
        self.assertIn("notify-send", starts[1])
        records = self.state / "certificates.jsonl"

        def failed(invocation, status):  # as systemd starts it, the unit's own command line
            subprocess.run(shlex.split(starts[0].replace("%%", "%")), check=True, timeout=60, env={
                **os.environ, "RECORDS": str(records), "MONITOR_INVOCATION_ID": invocation,
                "MONITOR_SERVICE_RESULT": "exit-code", "MONITOR_EXIT_CODE": "exited", "MONITOR_EXIT_STATUS": status})

        release.private_dir(self.state)
        failed("a" * 32, "128")  # git could not fetch main: release.py never ran
        failed("a" * 32, "128")
        self.assertEqual(records.stat().st_mode & 0o777, 0o600)
        self.assertEqual([run["result"] for run in release.read_runs()], [
            "stopped: service result exit-code (exited 128) before release.py recorded the run; see journalctl "
            f"--user _SYSTEMD_INVOCATION_ID={'a' * 32}"])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            release.status("origin")
        self.assertIn("Certificates: last run", out.getvalue())
        self.assertIn("Expiry: the last run read none (it stopped first); never read", out.getvalue())
        failing = [("echo broken; exit 3", False, {}), self.RENEWAL[1]]
        self.passed(self.main_renewing(failing))
        with patch.dict(os.environ, {"INVOCATION_ID": "b" * 32}):
            self.assertEqual(self.renew(planned=failing)[0], 1)
        failed("b" * 32, "1")  # release.py recorded this run itself: no second record
        self.assertEqual([(run["invocation"], run["result"]) for run in release.read_runs()][1:],
                         [("b" * 32, "failed at: echo broken; exit 3")])

    def test_expiry_seen_reads_each_cdn_for_each_name_and_never_raises(self):
        config = {"hostname": "www.example.invalid", "netlify_target": "n.example.invalid",
                  "bunny_target": "b.example.invalid", "app_hosts": [
                      {"host": "drive.example.invalid", "kind": "static", "stage": "ready"},
                      {"host": "mail.example.invalid", "kind": "function", "stage": "live"},
                      {"host": "off.example.invalid", "kind": "static", "stage": "off"}]}
        (self.base / "copy").mkdir()
        (self.base / "copy/hosting.json").write_text(json.dumps(config))

        class Context:
            @staticmethod
            def wrap_socket(target, server_hostname):
                if target == "b.example.invalid" and server_hostname == "example.invalid":
                    raise ssl.SSLCertVerificationError(1, "certificate verify failed: certificate has expired")
                tls = MagicMock()
                tls.__enter__.return_value.getpeercert.return_value = {"notAfter": "Feb  3 12:00:00 2027 GMT"}
                return tls

        with patch.object(release.socket, "create_connection", lambda address, timeout: contextlib.nullcontext(
                address[0])), patch.object(release.ssl, "create_default_context", Context):
            seen = release.expiry_seen(self.base / "copy")
        expired = seen.pop("example.invalid via b.example.invalid")
        self.assertTrue(expired.startswith("error: ") and "certificate has expired" in expired, expired)
        until = "2027-02-03T12:00:00+00:00"
        self.assertEqual(seen, {**{f"{name}.example.invalid via n.example.invalid": until
                                   for name in ("www", "drive", "mail")},
                                "example.invalid via n.example.invalid": until,
                                "www.example.invalid via b.example.invalid": until,
                                "drive.example.invalid via b.example.invalid": until})  # mail is on Netlify only
        self.assertEqual(list(release.expiry_seen(self.base / "nowhere")), ["hosting.json"])

    @needs_bwrap
    def test_the_steps_of_one_renewal_share_tmp_and_hold_only_their_credentials_masked(self):  # as on a runner
        home = self.base / "home"
        (home / ".aws").mkdir(parents=True)
        (home / ".aws/credentials").write_text("AWS-FILE-0001\n")
        planned = [("test ! -e /tmp/lego && echo fresh; echo lego-binary > /tmp/lego; echo left > $TMPDIR/left; "
                    "echo install:${NETLIFY_AUTH_TOKEN:-none}:${AWS_ACCESS_KEY_ID:-none}", False, {}),
                   ('cat /tmp/lego; echo "renew:$NETLIFY_AUTH_TOKEN:$BUNNY_API_KEY:$ACME_EMAIL:$AWS_ACCESS_KEY_ID:'
                    '$AWS_SECRET_ACCESS_KEY:${AWS_PROFILE:-none}"; cat "$HOME/.aws/credentials" || true; '
                    # The keys: in TMPDIR, a tmpfs of this step's own (second review, keys on disk)
                    'python3 -I -c "import tempfile; open(tempfile.mkdtemp() + \'/acme.key\', \'w\').write(\'k\')"; '
                    'echo "keys:$(stat -f -c %T "$TMPDIR"):$(ls -A "$TMPDIR" | wc -l):'
                    '$(find /tmp -name acme.key | wc -l)"; '
                    'test "$(stat -c %d "$TMPDIR")" != "$(stat -c %d /tmp)" && echo own-filesystem', True,
                    {name: release.secret(name) for name in ("BUNNY_API_KEY", "NETLIFY_AUTH_TOKEN", "ACME_EMAIL")})]
        self.passed(self.main_renewing(planned))
        for _ in range(2):  # Each run starts from an empty /tmp.
            code, out = self.renew(planned=planned)
            self.assertEqual(code, 0, out)
            self.assertIn("fresh", out)
            self.assertIn("lego-binary", out)
            self.assertIn("install:none:none", out)
            self.assertIn("renew:***:***:***:***:***:none", out)
            # tmpfs; only the renewal's own key folder there (not the install step's file); no key in /tmp
            self.assertIn("keys:tmpfs:1:0\nown-filesystem", out)
        for value in (*self.ACME.values(), *self.AWS.values(), "AWS-FILE-0001"):
            if value not in ("site", "us-east-1"):
                self.assertNotIn(value, out)

    # The sandbox (M3)

    def test_check_never_gives_npm_the_network_with_an_npmrc_or_a_source_outside_the_registry(self):  # 1a
        dependency = "git+file:///nonexistent/dep.git#" + "a" * 40
        lock = {"name": "t", "version": "1.0.0", "lockfileVersion": 3, "requires": True,
                "packages": {"": {"name": "t", "version": "1.0.0", "dependencies": {"dep": dependency}},
                             "node_modules/dep": {"version": "1.0.0", "resolved": dependency}}}
        workflows(self.repo, "      - run: npm ci --ignore-scripts\n      - run: true\n")
        sha = self.commit({".npmrc": "git=./evil.sh\n", "evil.sh": "#!/bin/sh\necho EVIL-RAN >&2\nexit 1\n",
                           "package.json": json.dumps({"name": "t", "version": "1.0.0",
                                                       "dependencies": {"dep": dependency}}),
                           "package-lock.json": json.dumps(lock)})
        self.git("update-index", "--chmod=+x", "evil.sh")
        self.git("commit", "-qm", "executable")
        sha = self.git("rev-parse", "HEAD")
        with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaisesRegex(SystemExit, r"\.npmrc"):
            release.check(sha)
        self.assertNotIn("EVIL-RAN", out.getvalue())

    def test_networked_steps_are_refused_without_landlock_abi_6(self):  # 1b
        with patch.object(release, "landlock_abi", return_value=5), self.assertRaisesRegex(SystemExit, "Landlock"):
            release.need_sandbox()

    @needs_bwrap
    def test_networked_steps_reach_only_the_allowed_ports_and_no_outside_unix_socket(self):  # 1b
        self.assertEqual(release.NET_PORTS, (443, 80, 53))
        servers = [socket.socket() for _ in range(2)]
        for server in servers:
            server.bind(("127.0.0.1", 0))
            server.listen(5)
        allowed, other = (server.getsockname()[1] for server in servers)
        outside = socket.socket(socket.AF_UNIX)  # Stands in for X11's or D-Bus's abstract socket.
        name = f"evolvetech-test-{os.getpid()}"
        outside.bind("\0" + name)
        outside.listen(1)
        probe = f"""
import errno, socket
def tcp(port, bind=False):
    s = socket.socket()
    s.settimeout(3)
    try:
        s.bind(("127.0.0.1", port)) if bind else s.connect(("127.0.0.1", port))
        return "ok"
    except OSError as e:
        return errno.errorcode.get(e.errno, str(e.errno))
    finally:
        s.close()
for port in ({allowed}, {other}, 9334, 9335, 8800, 9050):
    print("tcp", port, tcp(port))
print("bind", tcp(0, bind=True))
u = socket.socket(socket.AF_UNIX)
try:
    u.connect("\\0{name}")
    print("unix ok")
except OSError as e:
    print("unix", errno.errorcode.get(e.errno, str(e.errno)))
"""
        try:
            with patch.object(release, "NET_PORTS", (allowed,)), tempfile.TemporaryDirectory() as folder, \
                    contextlib.redirect_stdout(io.StringIO()):
                code, output = release.run_step(f"python3 -I -c {shlex.quote(probe)}", Path(folder), ".", {},
                                                network=True)
        finally:
            for server in (*servers, outside):
                server.close()
        self.assertEqual(code, 0, output)
        denied = errno.errorcode[errno.EACCES]
        self.assertIn(f"tcp {allowed} ok", output)
        for port in (other, 9334, 9335, 8800, 9050):
            self.assertIn(f"tcp {port} {denied}", output)
        self.assertIn(f"bind {denied}", output)
        self.assertIn(f"unix {errno.errorcode[errno.EPERM]}", output)

    @needs_bwrap
    def test_check_steps_cannot_read_tokens_forge_records_see_other_processes_or_use_the_network(self):  # M3
        home = self.base / "home"
        release.SECRETS.parent.mkdir(parents=True)
        release.SECRETS.write_text(json.dumps({"NETLIFY_AUTH_TOKEN": "FILE-TOKEN-0001"}))
        release.SECRETS.chmod(0o600)
        (home / ".aws").mkdir()
        (home / ".aws/credentials").write_text("AWS-FILE-0001\n")
        forged = release.record_path("f" * 40)
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(5)
        port = server.getsockname()[1]
        other = subprocess.Popen(["sleep", "60"], env={"PATH": os.environ["PATH"], "SENTINEL": "PROC-SECRET-0001"})
        try:
            step = (f'cat "$HOME/.config/evolvetech/release.json" {release.SECRETS} "$HOME/.aws/credentials" || true; '
                    f'tr "\\0" " " < /proc/{other.pid}/environ || true; '
                    f'python3 -c "import socket; socket.create_connection((\'127.0.0.1\', {port}), 3); '
                    f'print(\'REACHED-\' + \'LOCAL\')" || true; '
                    f'mkdir -p {forged.parent} && echo forged > {forged} || true; '
                    f'echo done')
            workflows(self.repo, f"      - run: {step}\n")
            sha = self.commit({"x": "1"})
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(release.check(sha), 0)
        finally:
            other.kill()
            other.wait()
            server.close()
        printed = out.getvalue()
        self.assertIn("done", printed)
        for secret in ("FILE-TOKEN-0001", "AWS-FILE-0001", "PROC-SECRET-0001", "REACHED-LOCAL"):
            self.assertNotIn(secret, printed)
        self.assertFalse(forged.exists())
        record = json.loads(release.record_path(self.git("rev-parse", f"{sha}^{{tree}}")).read_text())
        self.assertEqual((record["sandbox"], record["tool"]), ("bwrap", self.digest))

    @needs_bwrap
    def test_deploy_steps_hold_only_their_credential_masked_and_never_see_aws_files_or_tokens(self):  # M3, S8
        home = self.base / "home"
        (home / ".aws").mkdir(parents=True)
        (home / ".aws/credentials").write_text("AWS-FILE-0001\n")
        jobs = [("netlify", 1, [('echo "token:$NETLIFY_AUTH_TOKEN other:${BUNNY_API_KEY:-none} '
                                 'aws:${AWS_ACCESS_KEY_ID:-none}"; cat "$HOME/.aws/credentials" || true', ".",
                                 "NETLIFY_AUTH_TOKEN", True)]),
                ("check", 1, [('echo "profile:${AWS_PROFILE:-none} key:$AWS_ACCESS_KEY_ID '
                               'secret:$AWS_SECRET_ACCESS_KEY other:${NETLIFY_AUTH_TOKEN:-none}"', ".", "AWS", True)])]
        sha = self.released(jobs)
        code, out = self.deploy(sha, jobs=jobs)
        self.assertEqual(code, 0, out)
        self.assertIn("token:*** other:none aws:none", out)
        self.assertIn("profile:none key:*** secret:*** other:none", out)
        for secret in (*self.TOKENS.values(), *self.AWS.values(), "AWS-FILE-0001"):
            if secret not in ("site", "us-east-1"):
                self.assertNotIn(secret, out)


if __name__ == "__main__":
    unittest.main()
