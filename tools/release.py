"""Check, merge and deploy the site from a machine you trust, without GitHub Actions or a paid service.

  check SHA                run the test steps of check.yml (job static) and hosting.yml (job verify) in a sandbox
                           on a clean copy of SHA's files; a pass is recorded for SHA's tree
  merge SHA --review TEXT  fast-forward main to SHA on GitHub (origin) and on this machine's authority (local)
  sync                     bring main and the ledger on the other one level with the authority, then back up
  deploy SHA               deploy a checked commit of main with hosting.yml's steps, under the release lock
  certificates             renew and install the TLS certificates with hosting.yml's steps, from main (daily timer)
  publish SHA              push a released commit to main on the public mirrors (by hand, after a release)
  status                   main on each remote, the lock and the last releases
  unlock COMMIT            remove the lock a stopped release left (only that exact lock)
  restore SOURCE           make a backup copy the local authority again, after checking it

Run it as `python3 -I tools/release.py` from a checkout of main. merge, sync, deploy, certificates and publish take
--dry-run: everything except pushes and the calls that change hosting. See docs/local-release.md.
"""
import os
import sys

if __name__ == "__main__" and not sys.flags.isolated:
    # Before any other import: a module planted beside this file (tools/uuid.py) or a PYTHON* variable must not
    # run before the reviewed-tool check. -I leaves this folder and those variables out of the import path.
    os.execv(sys.executable, [sys.executable, "-I", os.path.abspath(__file__), *sys.argv[1:]])

import argparse  # noqa: E402
from datetime import datetime, timezone  # noqa: E402
import fcntl  # noqa: E402
import ipaddress  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import re  # noqa: E402
import shlex  # noqa: E402
import shutil  # noqa: E402
import signal  # noqa: E402
import socket  # noqa: E402
import ssl  # noqa: E402
import stat  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from urllib.parse import unquote  # noqa: E402
import uuid  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CHECK_JOBS = [("check.yml", "static"), ("hosting.yml", "verify")]
STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "evolvetech-release"
SECRETS = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "evolvetech/release.json"
SECRET_NAMES = ("NETLIFY_AUTH_TOKEN", "BUNNY_API_KEY", "ACME_EMAIL")
MAIN, LOCK, LEDGER = "refs/heads/main", "refs/release/lock", "refs/release/ledger"
PASS_ENV = ("LANG", "LC_ALL", "TZ", "TERM", "USER", "LOGNAME")  # all a step gets from this process's environment
SYSTEM_PATH = ["/usr/local/bin", "/usr/bin", "/bin"]
# The only check step that gets the network and the npm cache, and only before any other step has run. It runs no
# code from the repository as long as npm_problems() finds no .npmrc it would read and no package from outside
# the registry.
NETWORK_STEPS = {"npm ci --ignore-scripts"}
REGISTRY = "https://registry.npmjs.org/"
SSH = ["ssh"]
# Remotes other than the local authority must be network URLs, and the backup an ssh destination (the tests use
# folders for both).
NETWORK_ONLY = True
# A step with the network may only make TCP connections to these ports (HTTPS; HTTP for the redirect checks; DNS)
# and bind none, enforced by Landlock inside its sandbox, with LANDLOCK below.
NET_PORTS = (443, 80, 53)
# A certificates step's TMPDIR, in memory (run_step memory_tmp): the renewal unpacks the ACME account key and the
# certificates' keys from the S3 state into a temporary folder, so they are never written to this machine's disk.
MEMORY_TMP = "/run/evolvetech-tmp"
# Run as the first program in a networked step's sandbox: `python3 -I -c LANDLOCK PORTS -- command...`. Landlock
# needs no root; ABI 6 (Linux 6.12) adds the scope that keeps the step off abstract unix sockets made outside it
# (X11, D-Bus). Adapted from the wrapper the second review tested.
LANDLOCK = """
import ctypes, os, struct, sys
libc = ctypes.CDLL(None, use_errno=True)
CREATE, ADD, RESTRICT = 444, 445, 446
BIND_TCP, CONNECT_TCP, NET_PORT_RULE, SCOPE_ABSTRACT_UNIX = 1, 2, 2, 1
ports, command = sys.argv[1], sys.argv[sys.argv.index("--") + 1:]
if libc.syscall(CREATE, None, 0, 1) < 6:
    sys.exit("Landlock ABI 6 or later is needed: refusing to run a networked step unconfined.")
attr = ctypes.create_string_buffer(struct.pack("QQQ", 0, BIND_TCP | CONNECT_TCP, SCOPE_ABSTRACT_UNIX), 24)
fd = libc.syscall(CREATE, attr, 24, 0)
if fd < 0:
    sys.exit("landlock_create_ruleset failed")
for port in map(int, ports.split(",")):
    rule = ctypes.create_string_buffer(struct.pack("QQ", CONNECT_TCP, port), 16)
    if libc.syscall(ADD, fd, NET_PORT_RULE, rule, 0):
        sys.exit("landlock_add_rule failed")
if libc.prctl(38, 1, 0, 0, 0) or libc.syscall(RESTRICT, fd, 0):
    sys.exit("landlock_restrict_self failed")
os.close(fd)
os.execvp(command[0], command)
"""
# What a restored backup of the local authority may hold: the top-level entries and config settings git init --bare
# and pushes write, on any filesystem. Anything else (a .git inside it, commondir, hooks, alternates) is refused.
BARE_ENTRIES = {"HEAD", "config", "description", "hooks", "info", "objects", "refs", "packed-refs", "branches", "logs"}
BARE_KEYS = {"core.repositoryformatversion", "core.filemode", "core.bare", "core.symlinks", "core.ignorecase",
             "core.precomposeunicode", "core.logallrefupdates", "extensions.objectformat"}
CHECK_MINUTES = 15
PRUNE = ('python3 tools/deploy.py --prune-bunny "${BUNNY_PRUNE:-on}" '
         '${LARGE_PRUNE_COUNT:+--allow-large-prune "$LARGE_PRUNE_COUNT"}')
# hosting.yml's deploy jobs: (job, timeout in minutes, [(command, folder, credential it holds, changes hosting)]).
# The prune changes hosting unless it runs as a dry run. plan_problems() holds every deployed commit's hosting.yml
# to exactly this, and tools/test_release.py holds this file's.
DEPLOY = [
    ("netlify", 15, [("npm ci --ignore-scripts", ".", None, False),
                     ("npm ci --ignore-scripts", "tools/netlify-cli", None, False),
                     ("python3 tools/deploy.py --only netlify", ".", "NETLIFY_AUTH_TOKEN", True)]),
    ("bunny", 15, [("python3 tools/deploy.py --only bunny", ".", "BUNNY_API_KEY", True)]),
    ("check", 10, [("python3 tools/check_delivery.py --live", ".", None, False),
                   ("python3 tools/deploy_monitor.py", ".", "AWS", True),
                   ("python3 tools/check_delivery.py --headers", ".", None, False)]),
    ("prune", 15, [(PRUNE, ".", "BUNNY_API_KEY", None)]),
]
RECHECK = "python3 tools/check_delivery.py --live --headers"  # the prune job's last step, after a real removal
secret = "${{{{ secrets.{} }}}}".format  # secret("X") is the workflow's ${{ secrets.X }}
FORCE = "${{ inputs.force_renewal && 'true' || 'false' }}"  # false on the daily schedule; true with --force-renewal
LEGO = "https://github.com/go-acme/lego/releases/download/v5.5.2/lego_v5.5.2_linux_amd64.tar.gz"
# The SHA-256 of that archive, pinned here and in hosting.yml: the v5.5.2 entry of
# https://github.com/go-acme/lego/releases/download/v5.5.2/lego_5.5.2_checksums.txt, which matched the archive's own
# hash and GitHub's asset digest (2026-12-22). Lego gets every credential of the job.
LEGO_SHA256 = "2a35505089e7772c92e1e9ac144df91151ef2eca8568630db0ff91fca06d9bef"
# hosting.yml's certificates job: (job, timeout in minutes, [(command, gets the AWS keys, env as the workflow writes
# it)]). The install step holds nothing; the renewal holds every credential of the job, AWS from the sign-in step
# before it. certificate_problems() holds main's hosting.yml to exactly this, and tools/test_release.py this file's.
CERTIFICATES = ("certificates", 30, [
    ("\n".join([f"curl -fsSL {LEGO} -o /tmp/lego.tar.gz",
                "cd /tmp",
                f'echo "{LEGO_SHA256}  lego.tar.gz" | sha256sum -c -',
                "tar -xzf lego.tar.gz lego"]), False, {}),
    ("python3 tools/renew_certificates.py", True, {
        **{name: secret(name) for name in ("BUNNY_API_KEY", "NETLIFY_AUTH_TOKEN", "ACME_EMAIL")},
        "LEGO_BINARY": "/tmp/lego", "EXEC_PROPAGATION_TIMEOUT": "1200", "EXEC_POLLING_INTERVAL": "15",
        "LEGO_RENEW_FORCE": FORCE, "LEGO_ARI_DISABLE": FORCE}),
])
JOB_KEYS = {"name", "runs-on", "timeout-minutes", "if", "needs", "permissions", "steps"}
STEP_KEYS = {"run", "uses", "with", "name", "working-directory", "continue-on-error", "env"}
ACTION_INPUTS = {"actions/checkout": {"persist-credentials"}, "actions/setup-node": {"node-version", "cache"}}


def stop(message):
    raise SystemExit(message)


def git(*args, ok=False, stdin=None, env=None, timeout=120, key=None):
    """git in this repository; hooks never run. With ok=True, returns whether it worked instead of stopping."""
    ssh = ["-c", f"core.sshCommand=ssh -o IdentitiesOnly=yes -o BatchMode=yes -i {shlex.quote(str(key))}"] * bool(key)
    command = ["git", "-c", "core.hooksPath=/dev/null", *ssh, "-C", str(ROOT), *args]
    try:
        result = subprocess.run(command, capture_output=True, text=True, input=stdin, timeout=timeout,
                                env={**os.environ, "GIT_TERMINAL_PROMPT": "0", **(env or {})})
    except subprocess.TimeoutExpired:
        if ok:
            return False
        stop(f"git {args[0]} {args[1] if len(args) > 1 else ''} did not answer within {timeout} s.")
    if ok:
        return result.returncode == 0
    if result.returncode:
        stop(f"git {' '.join(args[:2])} failed: {result.stderr.strip()[-500:]}")
    return result.stdout.strip()


def config_list(name):
    return git("config", "--get-all", name).splitlines() if git("config", "--get-all", name, ok=True) else []


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def workflow_steps(text, job):
    """The steps of one workflow job as [{key: value}]. Read strictly: anything outside the shapes these workflows
    use (another indentation, workflow- or job-level env:/defaults:, an unknown job key) stops, and every run: and
    uses: line of the job must belong to a parsed step, so no step is ever dropped."""
    lines = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if any("\t" in line[:len(line) - len(line.lstrip())] for line in lines):
        stop("A workflow indents with tabs; this tool cannot read it.")
    if any(re.match(r"(env|defaults)\s*:", line) for line in lines):
        stop("A workflow sets env: or defaults: for every job; this tool cannot run its steps the same way.")
    if "jobs:" not in lines or f"  {job}:" not in lines[lines.index("jobs:"):]:
        stop(f"The workflow has no job {job!r}.")
    start = lines.index(f"  {job}:", lines.index("jobs:")) + 1
    end = next((i for i in range(start, len(lines)) if re.match(r" {0,2}\S", lines[i])), len(lines))
    body, steps, step, key, in_steps = lines[start:end], [], None, None, False
    for line in body:
        indent = len(line) - len(line.lstrip(" "))
        if indent < 4:
            stop(f"Job {job}: unexpected line {line!r}.")
        elif indent == 4:
            name, _, value = line.strip().partition(":")
            if name not in JOB_KEYS or (name == "steps" and value.strip()):
                stop(f"Job {job} has {line.strip()!r}, which this tool cannot run the same way.")
            in_steps, step = name == "steps", None
        elif not in_steps:
            continue  # The value of another job key, such as permissions:; the count below still sees any step.
        elif indent == 6 and line.startswith("      - "):
            step = {}
            steps.append(step)
            key, _, value = line[8:].partition(":")
            step[key.strip()] = value.strip()
        elif indent == 8 and step is not None:
            key, _, value = line.strip().partition(":")
            if key.strip() in step:
                stop(f"Job {job}: a step repeats {key.strip()!r}.")
            step[key.strip()] = value.strip()
        elif indent >= 10 and step is not None:
            step[key.strip()] += "\n" + line.strip()
        else:
            stop(f"Job {job}: the steps use an indentation this tool does not read: {line!r}.")
    # Counted wherever they appear as keys, also in flow style ({run: x}) or quoted, so such a step stops here.
    counted = sum(len(re.findall(r"(?:^|[\s{,])(?:-\s+)?[\"']?(?:run|uses)[\"']?\s*:", line)) for line in body)
    if not steps or counted != sum(("run" in s) + ("uses" in s) for s in steps):
        stop(f"Job {job}: found {counted} run:/uses: lines but read {len(steps)} steps; refusing to guess.")
    return steps


def check_plan(root, jobs=CHECK_JOBS):
    """([(command, folder, warn only)], Node major version) for these jobs, each command once, in workflow order.
    A step this cannot run the way Actions does (an if:, a secret, another action or checkout input) stops."""
    plan, node = [], None
    for name, job in jobs:
        for step in workflow_steps((root / ".github/workflows" / name).read_text(), job):
            warn = step.get("continue-on-error") == "true"
            uses, run = step.get("uses", ""), step.get("run", "")
            action = uses.split("@")[0]
            inputs = {line.partition(":")[0].strip() for line in step.get("with", "").split("\n") if line.strip()}
            folder = step.get("working-directory", ".")
            if (set(step) - STEP_KEYS or bool(uses) == bool(run) or re.match(r"[|>'\"&*!]", run) or "\n" in run
                    or " #" in run
                    or ("env" in step and not warn) or (uses and action not in ACTION_INPUTS)
                    or inputs - ACTION_INPUTS.get(action, set()) or folder.startswith("/") or ".." in folder):
                stop(f"{name} job {job} has a step this tool cannot run the same way: {step}. "
                     "Update check_plan in tools/release.py.")
            if action == "actions/setup-node":
                node = re.search(r"node-version: (\d+)", step["with"]).group(1)
            if run and (run, folder, warn) not in plan:
                plan.append((run, folder, warn))
    if not plan:
        stop("The workflows list no check steps; refusing to record an empty check.")
    return plan, node


def plan_problems(text):
    """How a hosting.yml's deploy jobs differ from DEPLOY: commands, folders and which credentials each job
    holds. Empty when the tool deploys that commit exactly as the workflow does."""
    problems = []
    for job, _, planned in DEPLOY:
        try:
            steps = workflow_steps(text, job)
        except SystemExit as error:
            problems.append(str(error))
            continue
        runs = [(s["run"], s.get("working-directory", ".")) for s in steps if "run" in s]
        wanted = [(command, folder) for command, folder, _, _ in planned] + [(RECHECK, ".")] * (job == "prune")
        held = set(re.findall(r"secrets\.(\w+)", "\n".join(s.get("env", "") for s in steps)))
        if any(s.get("uses", "").startswith("aws-actions/configure-aws-credentials@") for s in steps):
            held.add("AWS")
        if runs != wanted:
            problems.append(f"job {job} runs {runs}, the tool {wanted}")
        if held != {holds for _, _, holds, _ in planned if holds}:
            problems.append(f"job {job} holds {sorted(held)}")
    return problems


def workflow_env(step):
    """A workflow step's env: as {name: value}, with YAML's quotes around a plain value removed."""
    env = {}
    for line in filter(None, step.get("env", "").split("\n")):
        name, _, value = (part.strip() for part in line.partition(":"))
        env[name] = value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"" else value
    return env


def certificate_problems(text):
    """How a hosting.yml's certificates job differs from CERTIFICATES: its run steps in order, each one's env (the
    credentials and settings it gets), and whether the AWS sign-in comes before the steps given AWS keys. Empty
    when the tool renews exactly as the workflow does."""
    job, _, planned = CERTIFICATES
    try:
        steps = workflow_steps(text, job)
    except SystemExit as error:
        return [str(error)]
    problems, found, aws = [], [], False
    for step in steps:
        action = step.get("uses", "").split("@")[0]
        inputs = dict(map(str.strip, line.partition(":")[::2]) for line in step.get("with", "").split("\n") if line)
        if set(step) - {"uses", "with", "run", "env", "name"}:
            problems.append(f"a step has {sorted(set(step) - {'uses', 'with', 'run', 'env', 'name'})}")
        if action == "actions/checkout" and inputs == {"persist-credentials": "false"}:
            continue
        if action == "aws-actions/configure-aws-credentials" and inputs.get("aws-region") == "us-east-1":
            aws = True
            continue
        run = step.get("run", "")
        if action or not run:
            problems.append(f"a step this tool cannot run the same way: {step}")
            continue
        if run.startswith(("|", ">")):  # Only a plain | block, each line at one indentation, as YAML reads it.
            head, _, run = run.partition("\n")
            lines = run.split("\n")
            if head != "|" or not re.search(r"run: \|\n( +)" + r"\n\1".join(map(re.escape, lines)) + r"\n(?!\1)",
                                            text):
                problems.append(f"the block {head} {lines[0][:40]!r}... is not one this tool reads with certainty")
        found.append((run, aws, workflow_env(step)))
    runs, wanted = [(run, env) for run, _, env in found], [(command, env) for command, _, env in planned]
    if len(runs) != len(wanted):
        problems.append(f"job {job} runs {len(runs)} steps, the tool {len(wanted)}: {[run for run, _ in runs]}")
    elif runs != wanted:
        problems += [f"job {job} step {i + 1} runs {ours!r}, the tool {theirs!r}"
                     for i, (ours, theirs) in enumerate(zip(runs, wanted)) if ours != theirs]
    elif any(keys and not signed for (_, keys, _), (_, signed, _) in zip(planned, found)):
        problems.append(f"job {job} gives a step AWS keys before signing in to AWS, or not at all")
    if aws != any(keys for _, keys, _ in planned):
        problems.append(f"job {job} {'signs' if aws else 'does not sign'} in to AWS; the tool differs")
    return problems


def npm_problems(copy, folder):
    """What could make `npm ci` in folder run something other than registry packages: an .npmrc npm would read
    (the folder's own, or one in a folder above it in the copy), a shrinkwrap, or a lockfile entry that is not a
    registry tarball with its integrity hash (a git, file, link, bundled or other source)."""
    here = copy / folder
    problems = [f"{d.relative_to(copy) / '.npmrc'}" for d in (here, *here.parents)
                if d.is_relative_to(copy) and os.path.lexists(d / ".npmrc")]
    if os.path.lexists(here / "npm-shrinkwrap.json"):
        problems.append(f"{folder}/npm-shrinkwrap.json")
    try:
        lock = json.loads((here / "package-lock.json").read_text())
        packages = lock["packages"] if lock.get("lockfileVersion", 1) >= 2 else None
    except (OSError, ValueError, KeyError):
        packages = None
    if not isinstance(packages, dict):
        return problems + [f"{folder}/package-lock.json is missing or not lockfile version 2 or later"]
    for name, entry in packages.items():
        entry = entry if isinstance(entry, dict) else {}
        resolved = entry.get("resolved")
        if name and not (isinstance(resolved, str) and resolved.startswith(REGISTRY) and not entry.get("link")
                         and not entry.get("inBundle") and str(entry.get("integrity", "")).startswith("sha512-")):
            problems.append(f"{name} comes from {resolved!r} (integrity {entry.get('integrity')!r})")
    return problems


def require_registry_only(copy, folder):
    problems = npm_problems(copy, folder)
    if problems:
        stop(f"npm ci in {folder} could run code from the repository or another source, so it does not get the "
             f"network: {problems[:5]}. Only packages from {REGISTRY} and no .npmrc are allowed.")


def mask(text, values):
    for value in filter(None, values):
        text = text.replace(value, "***")
    return text


def tool_mounts(names=("python3", "node", "npm", "aws")):
    """Read-only binds that keep these programs working when they are installed under the hidden home folder, and
    the folders to put on PATH. For an install laid out as PREFIX/bin, only the folders a program runs from
    (bin, lib, share, ssl, etc), not other environments or package caches beside them; otherwise the program's
    own folder."""
    found = [Path(path) for path in map(shutil.which, names) if path]
    prefixes = []
    for path in found:
        real = path.resolve()
        prefixes.append(real.parent.parent if real.parent.name == "bin" else real.parent)
    folders = []
    for path in found:
        folders.append(str(path.parent if any(path.parent.is_relative_to(p) for p in prefixes)
                           else path.resolve().parent))
    binds = []
    for prefix in dict.fromkeys(prefixes):
        parts = [prefix / name for name in ("bin", "lib", "lib64", "libexec", "share", "ssl", "etc")]
        for part in [part for part in parts if part.is_dir()] if (prefix / "bin").is_dir() else [prefix]:
            binds += ["--ro-bind", str(part), str(part)]
    return binds, list(dict.fromkeys(folders))


def sandbox(copy, folder, scratch, network, cache, memory_tmp=False):
    """bubblewrap: the system read-only; an empty home, /tmp and /var/tmp (from scratch, which the steps of one job
    share, as on a runner); every home folder, this tool's state and secrets, /run, /mnt and /media hidden (agent
    and docker sockets, mounted backups); its own process list; only the copy writable; the network only if asked.
    Without the network it cannot reach this machine's local services either. With memory_tmp, MEMORY_TMP too: a
    tmpfs of the step's own, which goes with the sandbox however the step ends (killed, or the power cut)."""
    binds, path = tool_mounts()
    for name in ("home", "tmp"):
        (scratch / name).mkdir(mode=0o700, exist_ok=True)
    args = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    hide = ["/home", "/run", "/mnt", "/media", str(STATE), str(SECRETS.parent)]
    args += [arg for hidden in hide if Path(hidden).is_dir() for arg in ("--tmpfs", hidden)]
    args += ["--bind", str(scratch / "tmp"), "/tmp", "--bind", str(scratch / "home"), str(Path.home()), *binds]
    args += ["--tmpfs", MEMORY_TMP] if memory_tmp else []
    if Path("/var/tmp").is_dir():
        args += ["--bind", str(scratch / "tmp"), "/var/tmp"]
    if cache:
        args += ["--bind", str(private_dir(STATE / f"npm-{cache}")), str(Path.home() / ".npm")]
    if network:
        resolver = Path("/etc/resolv.conf").resolve()
        if resolver.is_relative_to("/run"):
            args += ["--ro-bind-try", str(resolver.parent), str(resolver.parent)]
    else:
        args.append("--unshare-net")
    args += ["--bind", str(copy), str(copy), "--chdir", str(copy / folder), "--unshare-pid", "--unshare-ipc",
             "--unshare-uts", "--unshare-cgroup-try", "--new-session", "--die-with-parent"]
    return args, ":".join(path + SYSTEM_PATH)


def landlock_abi():
    import ctypes
    return ctypes.CDLL(None, use_errno=True).syscall(444, None, 0, 1)  # landlock_create_ruleset(VERSION)


def need_sandbox():
    try:
        works = subprocess.run(["bwrap", "--ro-bind", "/", "/", "--unshare-pid", "--unshare-net", "true"],
                               capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        works = False
    if not works:
        stop("bubblewrap (bwrap) is needed and must work here: every step runs in its sandbox.")
    if landlock_abi() < 6:
        stop(f"Landlock ABI 6 or later (Linux 6.12) is needed to confine steps that have the network; this kernel "
             f"offers {max(landlock_abi(), 0)}.")


def run_step(command, copy, folder, env, *, network=False, cache=None, minutes=CHECK_MINUTES, secrets=(),
             scratch=None, memory_tmp=False):
    """Runs one workflow command with Actions' shell in its own sandbox; prints its output as it comes, with
    every token value masked. Returns (exit code, masked output). Steps given the same scratch folder share /tmp
    and home, as the steps of one job do on a runner. With memory_tmp its TMPDIR is a tmpfs of its own (see
    sandbox), not the shared /tmp."""
    print(f"\n$ {command}" + (f"    (in {folder})" if folder != "." else ""), flush=True)
    lines = []
    with tempfile.TemporaryDirectory(prefix="evolvetech-step-") as own:
        args, path = sandbox(copy, folder, Path(scratch or own), network, cache, memory_tmp)
        env = {**env, "PATH": path, "HOME": str(Path.home()), "TMPDIR": MEMORY_TMP if memory_tmp else "/tmp",
               "CI": "true"}
        confine = ["python3", "-I", "-c", LANDLOCK, ",".join(map(str, NET_PORTS)), "--"] if network else []
        shell = [*confine, "bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", command]
        with subprocess.Popen([*args, *shell], env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace") as process:
            timer = threading.Timer(minutes * 60, process.kill)
            timer.start()
            try:
                for line in process.stdout:
                    line = mask(line, secrets)
                    sys.stdout.write(line)
                    lines.append(line)
            except BaseException:
                process.kill()  # Stopped (Ctrl-C, SIGTERM): the sandbox goes too (--die-with-parent).
                raise
            finally:
                timer.cancel()
    if process.returncode == -9:
        lines.append(f"(stopped after {minutes} minutes)\n")
    return process.returncode, "".join(lines)


def run_checks(plan, copy, cache, minutes=CHECK_MINUTES, secrets=()):
    """Runs check steps in order until a required one fails. Only a NETWORK_STEPS command that comes before every
    other step gets the network and the npm cache."""
    results, repository_code_ran = [], False
    for command, cwd, warn in plan:
        network = command in NETWORK_STEPS and not repository_code_ran
        repository_code_ran |= not network
        if network:
            require_registry_only(copy, cwd)
        code, _ = run_step(command, copy, cwd, base_env(), network=network, cache=cache if network else None,
                           minutes=minutes, secrets=secrets)
        results.append({"run": command, "folder": cwd, "code": code, "warn_only": warn, "network": network})
        if code and not warn:
            break
    return results


def base_env(**extra):
    return {**{name: os.environ[name] for name in PASS_ENV if name in os.environ}, **extra}


def export(sha, into):
    """SHA's files as a checkout writes them: read-tree and checkout-index into a fresh index, so export-subst and
    export-ignore do not apply and nothing untracked, ignored or uncommitted comes along."""
    index = into.parent / f".{into.name}.index"
    git("read-tree", sha, env={"GIT_INDEX_FILE": str(index)})
    git("checkout-index", "--all", f"--prefix={into}/", env={"GIT_INDEX_FILE": str(index)})
    index.unlink()


def commit_of(revision):
    if not git("rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}", ok=True):
        stop(f"Unknown commit {revision!r} (fetch it first).")
    return git("rev-parse", f"{revision}^{{commit}}")


def tree_of(sha):
    return git("rev-parse", f"{sha}^{{tree}}")


def private_dir(path):
    """A folder under STATE that only you can open, made private again if it already existed."""
    for folder in (STATE, path):
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        folder.chmod(0o700)
    return path


def write_private(path, text):
    """Writes a 0600 file in one step: a reader sees the old file or the new one, never part of one."""
    private_dir(path.parent)
    partial = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(partial, path)


def record_path(tree):
    return STATE / "checks" / f"{tree}.json"


def tool_digest():
    """Blob IDs of every file of this repository the running tool has loaded (with -I, this file alone)."""
    here = Path(__file__).resolve()
    loaded = {Path(module.__file__).resolve() for module in list(sys.modules.values())
              if isinstance(getattr(module, "__file__", None), str)}
    return {str(path.relative_to(here.parents[1])): git("hash-object", str(path))
            for path in sorted(loaded) if path.is_relative_to(here.parents[1])}


def reviewed(digest, authority):
    """Whether these files are exactly the ones on the authority's main."""
    main = f"refs/remotes/{authority}/main"
    return "tools/release.py" in digest and all(
        git("rev-parse", "--verify", "--quiet", f"{main}:{path}", ok=True)
        and git("rev-parse", f"{main}:{path}") == blob for path, blob in digest.items())


def require_reviewed_tool(authority, dry_run):
    if not reviewed(tool_digest(), authority):
        if not dry_run:
            stop(f"This release tool is not the one on {authority}/main; run it from a checkout of main.")
        print(f"Note: this release tool is not the one on {authority}/main; a real run would stop here.")


def check(sha):
    sha = commit_of(sha)
    tree = tree_of(sha)
    need_sandbox()
    started = now()
    with tempfile.TemporaryDirectory(prefix="evolvetech-check-") as folder:
        copy = Path(folder) / "copy"
        export(sha, copy)
        plan, node = check_plan(copy)  # The list the commit itself carries.
        local_node = same_node(node)
        results = run_checks(plan, copy, "check")
    failed = [r["run"] for r in results if r["code"] and not r["warn_only"]]
    if failed:
        print(f"\nCheck FAILED at: {failed[0]}. No record written.")
        return 1
    record = {"schema": 2, "tree": tree, "commit": sha, "started": started, "finished": now(), "passed": True,
              "node": local_node, "python": sys.version.split()[0], "sandbox": "bwrap", "tool": tool_digest(),
              "steps": results}
    write_private(record_path(tree), json.dumps(record, indent=1) + "\n")
    warned = [r["run"] for r in results if r["code"]]
    print(f"\nCheck passed: {len(results)} steps on commit {sha}, tree {tree}." +
          (f" Warn-only steps that failed: {warned}." if warned else "") + f"\nRecord: {record_path(tree)}")
    return 0


def same_node(node):
    local = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()
    if node and not local.startswith(f"v{node}."):
        stop(f"The workflows use Node {node}; this machine has {local or 'no node'}.")
    return local


def passing_record(sha, authority):
    """The passing check of SHA's tree, made by the release tool that is on the authority's main."""
    tree = tree_of(sha)
    try:
        record = json.loads(record_path(tree).read_text())
    except (OSError, ValueError):
        record = {}
    if record.get("tree") != tree or record.get("passed") is not True:
        stop(f"No passing check for {sha} (tree {tree}). Run: python3 -I tools/release.py check {sha}")
    if not reviewed(record.get("tool") or {}, authority):
        stop(f"The check of {sha[:12]} was made by a release tool other than the one on {authority}/main. "
             f"Check it again with main's tool.")
    return record


def local_repo():
    """The local authority: a bare repository in the tool's private state folder, made on first use. It follows
    the authority's main and ledger, and with --remote local it is the authority while GitHub is down. Git runs
    only here and on network remotes, never in a folder others can write (the Storage Box only gets copies)."""
    folder = private_dir(STATE / "authority.git")
    if not (folder / "HEAD").is_file():
        git("init", "--quiet", "--bare", "--template=", "-b", "main", str(folder))
    return folder


def remote_urls(name):
    """Every fetch and push URL of a remote, as git expands them (insteadOf applied)."""
    if name == "local":
        return [str(local_repo())]
    return [url for push in ([], ["--push"]) for url in git("remote", "get-url", *push, "--all", name).splitlines()]


def local_folder(url):
    """The folder a local git URL (a path or file://) names, or None for a network URL (scheme:// or host:path)."""
    if url.startswith("file://"):
        return ROOT / unquote(url[7:])
    if "://" in url or re.match(r"[^/]*:", url):
        return None
    return ROOT / Path(url).expanduser()


def ssh_hostname(host):
    """The host an ssh alias names (ssh -G reads ~/.ssh/config and connects to nothing)."""
    try:
        shown = subprocess.run([*SSH, "-G", "--", host], capture_output=True, text=True, timeout=10,
                               stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.TimeoutExpired):
        return host
    return next((line.split()[1] for line in shown.splitlines() if line.startswith("hostname ")), host)


def place(url):
    """Where a URL points, for comparing remotes: a local folder's real path, or host/path for a network URL
    (an ssh alias resolved to its host name; scheme, user, port and a trailing .git dropped), so ssh, https and
    alias forms of one repository match."""
    folder = local_folder(url)
    if folder is not None:
        return str(folder.resolve())
    ssh = not re.match(r"[A-Za-z0-9+.-]+://", url) or re.match(r"(git\+)?ssh://", url, re.I)
    rest = re.sub(r"^[^@/]*@", "", re.sub(r"^[A-Za-z0-9+.-]+://", "", url))
    host, path = re.match(r"([^/:]*):?(?:\d+(?=/))?/?(.*)", rest).groups()
    host = ssh_hostname(host) if ssh and host else host
    return re.sub(r"(\.git)?/*$", "", re.sub(r"/+", "/", f"{host}/{path}".lower()))


def remotes(authority):
    """The authority remote first, then the other private one (origin is GitHub; local is this machine's).
    Public mirrors (release.public) never get main this way, nor the lock or ledger: no private remote may point
    where a public mirror does, under any name or URL form."""
    names = list(dict.fromkeys([authority, "origin", "local"]))
    public = config_list("release.public")
    shared = set(public) & set(names) or ({place(url) for name in names for url in remote_urls(name)} &
                                          {place(url) for name in public for url in remote_urls(name)})
    if shared:
        stop(f"{sorted(shared)} is both a private remote and a public mirror; the lock, the ledger and private "
             "history must never go to a public mirror.")
    return names


def bare_problems(folder):
    """Why running git in this folder could run something other than git: anything beyond a plain bare
    repository (a .git or other extra entry, hooks, alternates or grafts, a config with more than git init --bare
    writes, a link or other special file). Checked on the private copy of a backup before git touches it."""
    if not ((folder / "HEAD").is_file() and (folder / "objects").is_dir() and (folder / "config").is_file()):
        return ["not a bare repository"]
    problems = [f"{entry.name}" for entry in folder.iterdir() if entry.name not in BARE_ENTRIES]
    hooks = sorted((folder / "hooks").iterdir()) if (folder / "hooks").is_dir() else []
    problems += [f"hooks/{hook.name}" for hook in hooks if not hook.name.endswith(".sample")]
    problems += [name for name in ("objects/info/alternates", "objects/info/http-alternates", "info/grafts")
                 if os.path.lexists(folder / name)]
    problems += [f"{path.relative_to(folder)}: not a plain file or folder" for path in folder.rglob("*")
                 if not (stat.S_ISREG(path.lstat().st_mode) or stat.S_ISDIR(path.lstat().st_mode))]
    keys = git("config", "--file", str(folder / "config"), "--list", "--name-only").splitlines()
    return problems + [f"config {key}" for key in keys if key.lower() not in BARE_KEYS]


def remote_git(command, remote, *args, options=(), **kwargs):
    """A git command that talks to a remote by name. Git talks only to network remotes and to the local authority
    ("local", in the tool's private state folder), never to a folder on this machine that others could write (the
    Storage Box's mount): git would run that folder's config, hooks or a .git planted inside it, here."""
    if remote == "local":
        return git(command, *options, str(local_repo()), *args, **kwargs)
    if NETWORK_ONLY and any(local_folder(url) for url in remote_urls(remote)):
        stop(f"Remote {remote} is a folder on this machine. The tool only talks to network remotes and to its "
             "local authority (--remote local); the Storage Box only gets copies (git config release.backup).")
    return git(command, *options, remote, *args, **kwargs)


def remote_ref(remote, ref, key=None):
    """The commit an exact ref names on a remote, or None. ls-remote also lists refs that merely end the same
    way (a branch a/refs/heads/main), so only the exact name counts."""
    listed = remote_git("ls-remote", remote, ref, timeout=60, key=key)
    found = [line.split("\t")[0] for line in listed.splitlines() if line.split("\t")[-1] == ref]
    return found[0] if found else None


def tracking(remote, ref):
    return f"refs/remotes/{remote}/main" if ref == MAIN else f"refs/release/remotes/{remote}/{ref.rsplit('/', 1)[1]}"


def tips(names, ref, authority):
    """{remote: its commit for ref, or None}, each fetched by its exact name. A remote other than the authority
    that cannot be reached in time is left out, with a warning."""
    found = {}
    for name in names:
        try:
            sha = remote_ref(name, ref)
            if sha:
                remote_git("fetch", name, f"+{ref}:{tracking(name, ref)}", options=("--quiet", "--no-tags"),
                           timeout=300)
                if git("rev-parse", tracking(name, ref)) != sha:
                    stop(f"{ref} on {name} moved while it was read; run again.")
        except SystemExit as error:
            if name == authority:
                raise
            print(f"Skipping {name} (not reachable): {str(error).splitlines()[0]}")
            continue
        found[name] = sha
    return found


def ancestor(older, newer):
    return git("merge-base", "--is-ancestor", older, newer, ok=True)


def push(name, sha, ref, dry_run, current, key=None):
    label = f"{name} {ref.rsplit('/', 1)[1]}"
    if current == sha:
        print(f"{label}: already {sha[:12]}.")
    elif dry_run:
        print(f"{label}: would fast-forward {(current or 'nothing')[:12]} -> {sha[:12]}.")
    else:  # No force: the remote refuses anything but a fast-forward, even if the ref moved since it was read.
        remote_git("push", name, f"{sha}:{ref}", options=("--quiet", "--no-verify", "--no-follow-tags"),
                   timeout=300, key=key)
        print(f"{label}: fast-forwarded {(current or 'nothing')[:12]} -> {sha[:12]}.")


def merge(sha, review, dry_run, authority):
    sha = commit_of(sha)
    if not review.strip():
        stop("Name the independent review with --review.")
    mains = tips(remotes(authority), MAIN, authority)
    record = passing_record(sha, authority)
    require_reviewed_tool(authority, dry_run)
    behind = [name for name, main in mains.items() if main and not ancestor(main, sha)]
    if behind:
        stop(f"{sha[:12]} is not a fast-forward of main on {behind} (or the remotes have diverged). Rebase the "
             "branch on main, then check and review it again. Nothing was pushed.")
    done = []
    try:
        for name, current in mains.items():
            push(name, sha, MAIN, dry_run, current)
            done.append(name)
    except SystemExit as error:
        stop(f"{error}\nmain is now {sha[:12]} on {done or 'no remote'} and unchanged on the rest. Once the cause "
             "is fixed, run: python3 -I tools/release.py sync")
    append_ledger({"kind": "merge", "sha": sha, "tree": record["tree"], "checked": record["finished"],
                   "review": review, "at": now()}, dry_run, authority)
    level(dry_run, authority)
    return 0


def level(dry_run, authority):
    """After a merge or a release: the other private remote follows the authority (as sync does), then the local
    authority is copied to the backup. A failure here only warns; sync repeats it."""
    if dry_run:
        return
    try:
        sync(False, authority)
    except SystemExit as error:
        print(f"WARNING: the remotes were not brought level ({str(error).splitlines()[0]}); run sync later.")


def backup_problem(destination):
    """Why rsync would not copy to this destination over ssh (HOST:PATH, HOST an ssh alias such as storagebox, or
    USER@HOST:PATH), or None. A folder on this machine is refused, the Storage Box's sshfs mount above all: rsync
    would resolve links planted in it here, on this machine, so whoever can write the box could steer the copy
    into this machine's files. Over ssh the box resolves them. So is ssh to this machine itself (the host, as ssh
    -G resolves an alias, is a loopback name, or resolves to an address of this machine), and so are rsync daemon
    URLs and anything that could read as an option (a user or host starting with -)."""
    found = re.fullmatch(r"(?:[A-Za-z0-9_][A-Za-z0-9._-]*@)?([A-Za-z0-9][A-Za-z0-9_.-]*):(?!:|//)\S.*", destination)
    if not found:
        return (f"release.backup {destination!r} is not an ssh destination HOST:PATH (such as "
                "storagebox:evolvetech-release); a folder on this machine, the Storage Box's mount included, is "
                "refused")
    host = ssh_hostname(found.group(1))
    if loopback(host):
        return f"release.backup {destination!r} reaches this machine itself over ssh ({host}); a backup goes elsewhere"
    try:
        addresses = {info[4] for info in socket.getaddrinfo(host, 22, type=socket.SOCK_STREAM)}
    except (OSError, UnicodeError):
        return f"release.backup {destination!r}: its host {host} does not resolve here, so it cannot be told elsewhere"
    local = sorted(address[0] for address in addresses if on_this_machine(address))
    if local:
        return f"release.backup {destination!r} reaches this machine itself over ssh ({host} is {local[0]} here)"
    return None


def on_this_machine(address):
    """Whether a resolved address (getaddrinfo's) is this machine's: a socket binds to it only if one of this
    machine's interfaces has it (or it is a loopback or wildcard address)."""
    try:
        with socket.socket(socket.AF_INET6 if len(address) == 4 else socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind((address[0], 0, *address[2:]))
        return True
    except OSError:
        return False


def loopback(host):
    """Whether a host name ssh would connect to is this machine: localhost or a .localhost name, this machine's own
    name, or a loopback or unspecified address in any form ssh takes (127.1 and 2130706433 are 127.0.0.1)."""
    host = host.lower().strip("[]").rstrip(".")
    if host in ("localhost", socket.gethostname().lower()) or host.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        try:
            address = ipaddress.IPv4Address(socket.inet_aton(host))
        except OSError:
            return False
    address = getattr(address, "ipv4_mapped", None) or address
    return address.is_loopback or address.is_unspecified


def back_up():
    """Copies the local authority repository to the backup (git config release.backup DEST, an rsync destination
    over ssh such as the Storage Box, see backup_problem), one way, into a new dated folder that hard-links files
    unchanged since the last copy. Nothing is deleted there, and git never runs there: the box only stores
    copies. See restore."""
    destination = config_list("release.backup")
    if not destination:
        return
    problem = NETWORK_ONLY and backup_problem(destination[0])
    if problem:
        print(f"WARNING: no backup made: {problem}.")
        return
    name, last = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"), STATE / "backup-last"
    link = [f"--link-dest=../{last.read_text().strip()}"] if last.is_file() else []
    command = ["rsync", "--archive", "--chmod=go-rwx", *link, "--", f"{local_repo()}/",
               f"{destination[0].rstrip('/')}/{name}/"]
    try:
        copied = subprocess.run(command, capture_output=True, text=True, timeout=1800, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        copied = subprocess.CompletedProcess(command, 1, "", str(error))
    if copied.returncode:
        print(f"WARNING: backup to {destination[0]} failed: {copied.stderr.strip()[-300:]}")
        return
    write_private(last, name + "\n")
    print(f"Backed up the local authority to {destination[0].rstrip('/')}/{name}/.")


def restore(source):
    """Makes a backup the local authority again, by hand (see docs/local-release.md). Copies it down into a new
    private folder; refuses it unless it is a plain bare repository (bare_problems); checks every object with
    git fsck --strict, using --git-dir so a .git inside is never entered; only then puts it in place. Git never
    runs on the backup itself, and the copy it checks is the copy it uses: no one else can change it in between."""
    target = STATE / "authority.git"
    if os.path.lexists(target):
        stop(f"{target} exists; move it aside first if you mean to replace it.")
    copy = private_dir(STATE / f"restore-{uuid.uuid4().hex}")
    copied = subprocess.run(["rsync", "--archive", "--chmod=go-rwx", "--", f"{source.rstrip('/')}/", f"{copy}/"],
                            capture_output=True, text=True, timeout=1800, stdin=subprocess.DEVNULL)
    if copied.returncode:
        stop(f"Could not copy {source}: {copied.stderr.strip()[-300:]}")
    problems = bare_problems(copy)
    if problems:
        stop(f"Refused: the backup holds more than a plain bare repository, so git will not run in it: "
             f"{problems[:8]}. The copy is in {copy} for a look; delete it after.")
    git(f"--git-dir={copy}", "fsck", "--strict", "--no-progress", "--no-dangling", timeout=1800)
    os.replace(copy, target)
    print(git(f"--git-dir={target}", "for-each-ref", "--format=%(refname) %(objectname)", MAIN, "refs/release/"))
    print(f"Restored {target} from {source}. Compare main above with what you last released, then use --remote local.")
    return 0


def merged(sha, authority):
    return any(entry.get("kind") == "merge" and entry.get("sha") == sha for entry in read_ledger(authority))


def sync(dry_run, authority):
    """The other private remote follows the authority's main and ledger, by fast-forward only; then the local
    authority is backed up. GitHub's main (origin) only ever gets a commit the authority's ledger shows as merged."""
    names, left = remotes(authority), 0
    for ref in (MAIN, LEDGER):
        found = tips(names, ref, authority)
        source = found.get(authority)
        for name, current in found.items():
            if name == authority or not source or current == source:
                continue
            if current and not ancestor(current, source):
                print(f"{name}: {ref} is ahead of or diverged from {authority}'s; left alone.")
                left += 1
            elif ref == MAIN and name == "origin" and not merged(source, authority):
                print(f"origin: not pushing {source[:12]} to GitHub's main: {authority}'s ledger has no merge of it.")
                left += 1
            else:
                push(name, source, ref, dry_run, current)
    if not dry_run:
        back_up()
    return 1 if left else 0


def note(message, parent=None):
    """A commit with no files whose message is the record, so the lock and ledger work on any git host."""
    empty = git("hash-object", "-t", "tree", "-w", "--stdin", stdin="")
    return git("commit-tree", empty, *(["-p", parent] if parent else []), "-m", message)


def note_text(remote, ref, commit):
    if not git("cat-file", "-e", f"{commit}^{{commit}}", ok=True):
        remote_git("fetch", remote, f"+{ref}:{tracking(remote, ref)}", options=("--quiet", "--no-tags"),
                   timeout=120)
    return git("log", "-1", "--format=%B", commit)


def take_lock(remote, sha):
    lock = note(json.dumps({"kind": "lock", "sha": sha, "owner": str(uuid.uuid4()), "at": now()}))
    # An empty lease means "only if there is no lock": two releases cannot both take it.
    lease = f"--force-with-lease={LOCK}:"
    if not remote_git("push", remote, f"{lock}:{LOCK}", options=("--quiet", "--no-verify", lease), ok=True,
                      timeout=120):
        held = remote_ref(remote, LOCK)
        if not held:
            stop(f"Could not create the release lock on {remote} (can you push to it?). Nothing changed.")
        stop(f"Another release holds the lock on {remote}: {note_text(remote, LOCK, held)}\nIf that release has "
             f"stopped, check the live site, then run: python3 -I tools/release.py unlock {held}")
    return lock


def drop_lock(remote, lock):
    """Removes the lock only if it is still this exact one. Never raises."""
    try:
        dropped = remote_git("push", remote, f":{LOCK}", ok=True, timeout=120,
                             options=("--quiet", "--no-verify", f"--force-with-lease={LOCK}:{lock}"))
    except SystemExit as error:
        print(error)
        dropped = False
    if not dropped:
        print(f"WARNING: could not remove the release lock {lock} on {remote}; remove it with unlock {lock}.")


def read_ledger(remote):
    """Ledger entries, newest first: the copy on the remote, or this machine's if the remote has none. An entry
    that is not a JSON object is skipped with a warning."""
    tip = tips([remote], LEDGER, remote).get(remote)
    if tip:
        texts = git("log", "--format=%B%x00", tip).split("\x00")
    else:
        path = STATE / "ledger.jsonl"
        texts = list(reversed(path.read_text().splitlines())) if path.is_file() else []
    entries = []
    for text in filter(str.strip, texts):
        try:
            entry = json.loads(text)
            if not (isinstance(entry, dict) and isinstance(entry.get("kind"), str)
                    and re.fullmatch(r"[0-9a-f]{40}", str(entry.get("sha")))):
                raise ValueError
            entries.append(entry)
        except ValueError:
            print(f"WARNING: skipping a malformed ledger entry: {text.strip()[:80]!r}")
    return entries


def append_private(path, entry):
    """Adds one JSON line to a 0600 file in the private state folder."""
    private_dir(path.parent)
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "a") as handle:
        handle.write(json.dumps(entry) + "\n")


def append_ledger(entry, dry_run, remote):
    entry = {"schema": 1, **entry}
    if dry_run:
        print("Would add to the ledger:", json.dumps(entry))
        return
    append_private(STATE / "ledger.jsonl", entry)
    for _ in range(3):  # A plain push only fast-forwards, so an entry another release added meanwhile stays.
        parent = remote_ref(remote, LEDGER)
        if parent:
            remote_git("fetch", remote, f"+{LEDGER}:{tracking(remote, LEDGER)}", options=("--quiet", "--no-tags"))
        if remote_git("push", remote, f"{note(json.dumps(entry), parent)}:{LEDGER}", options=("--quiet", "--no-verify"),
                      ok=True):
            return
    print(f"WARNING: the ledger entry is in {STATE / 'ledger.jsonl'} but not on {remote}.")


def load_secrets():
    """Tokens from a launcher's environment (such as Evolve Keys), removed from this process's environment so
    nothing it starts inherits them, or from a regular file that is yours with mode 0600. Never printed."""
    secrets = {name: os.environ.pop(name) for name in SECRET_NAMES if name in os.environ}
    settings = {}
    try:
        descriptor = os.open(SECRETS, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        descriptor = None
    except OSError:
        stop(f"{SECRETS} must be a regular file, not a link.")
    if descriptor is not None:
        with os.fdopen(descriptor) as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                stop(f"{SECRETS} must be a regular file that is yours with mode 0600 (chmod 600 {SECRETS}).")
            settings = json.load(handle)
    for name in SECRET_NAMES:
        if settings.get(name):
            secrets.setdefault(name, settings[name])
    secrets["AWS"] = os.environ.get("AWS_PROFILE") or settings.get("AWS_PROFILE")
    return {name: value for name, value in secrets.items() if value}


def masked(secrets, aws):
    """The values masked in every step's output: the tokens and the AWS keys."""
    return [value for name, value in [*secrets.items(), *aws.items()]
            if name in (*SECRET_NAMES, "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")]


def unattended():
    """Whether no one may be watching this run: systemd started it (INVOCATION_ID: the timer's service, or a shell
    inside some other service) or it has no terminal. When unsure, it says yes."""
    return bool(os.environ.get("INVOCATION_ID")) or not sys.stdin.isatty()


def aws_said(text, hidden=()):
    """What the AWS CLI said, fit for a message: its end, with every ARN and key value taken out."""
    return re.sub(r"arn:aws[\w-]*:\S*", "<arn>", mask((text or "").strip()[-300:], hidden))


def aws_credentials(profile):
    """The profile's keys, exported by the AWS CLI here, outside any sandbox; no step ever sees ~/.aws, and a step
    gets AWS only through aws_session. Refused before any step runs: the account's root user, however it signs in
    (no policy limits root, and the steps run code from elsewhere: Lego, the AWS CLI, npm packages), and, in an
    unattended run, a session, which a step could only get whole. Who the profile is stays unprinted: only
    "root" or "not root"."""
    try:
        who = subprocess.run(["aws", "sts", "get-caller-identity", "--profile", profile, "--output", "json"],
                             capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
        arn = json.loads(who.stdout).get("Arn") if who.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError):
        who, arn = None, None
    if not isinstance(arn, str) or not arn.startswith("arn:aws"):
        stop(f"The AWS CLI could not tell who profile {profile!r} is (aws sts get-caller-identity); sign in "
             f"(aws login --profile {profile}) and run it again. {aws_said(who.stderr) if who else ''}".strip())
    if arn.endswith(":root"):
        stop(f"AWS profile {profile!r} is the account's root user, which can do anything in the account and which "
             "no policy can limit; no step gets it. Use the evolvetech-release IAM user (docs/local-release.md, "
             "One-time setup, AWS).")
    print(f"AWS: profile {profile} is not root.")
    result = subprocess.run(["aws", "configure", "export-credentials", "--profile", profile, "--format", "process"],
                            capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    if result.returncode:
        stop(f"The AWS CLI could not sign in with profile {profile!r}; sign in (aws login --profile {profile}) "
             "and run it again.")
    keys = json.loads(result.stdout)
    env = {"AWS_ACCESS_KEY_ID": keys["AccessKeyId"], "AWS_SECRET_ACCESS_KEY": keys["SecretAccessKey"],
           "AWS_REGION": "us-east-1", "AWS_DEFAULT_REGION": "us-east-1"}
    if keys.get("SessionToken"):
        if unattended():
            stop(f"AWS profile {profile!r} signs in with a session (aws login, IAM Identity Center or a role), which "
                 "a step could only get whole, with all the profile may do. Unattended (the timer, or no terminal), "
                 "a step gets only a session limited to what it needs, which takes an IAM user's keys: set "
                 "AWS_PROFILE to evolvetech-release (docs/local-release.md, One-time setup, AWS).")
        env["AWS_SESSION_TOKEN"] = keys["SessionToken"]
        print(f"AWS: profile {profile} signs in with a session (IAM Identity Center or a role); the step that needs "
              "AWS gets it as it is, so it may do what the profile may.")
    else:
        print(f"AWS: profile {profile} holds long-term keys, which no step gets: each step that needs AWS gets a "
              "session allowed only what it needs.")
    return env


def hosting_config(sha):
    """The commit's hosting.json as git holds it (not a copy a step could have written), with every value an AWS
    policy is made from held to a plain name or the GitHub role's ARN, and each app host to a plain subdomain of
    the site's domain."""
    try:
        config = json.loads(git("show", f"{sha}:hosting.json"))
        plain = [config[name] for name in ("certificate_bucket", "route53_zone", "monitor_function", "hostname")]
        role = re.fullmatch(r"arn:aws:iam::\d{12}:role/[A-Za-z0-9+=,.@_-]+", config["certificate_role"])
        host = re.compile(r"[a-z0-9-]+\." + re.escape(config["hostname"].split(".", 1)[1]))
        hosts_plain = all(isinstance(entry["host"], str) and host.fullmatch(entry["host"])
                          and entry["stage"] in ("off", "ready", "live") for entry in config.get("app_hosts", []))
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        plain, role, hosts_plain = [], None, False
    if not role or not plain or not hosts_plain or not all(
            isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._-]+", value) for value in plain):
        stop(f"{sha[:12]}'s hosting.json does not give plain names for the AWS policies (certificate_bucket, "
             "route53_zone, monitor_function, hostname, the app_hosts' host) and an IAM role ARN (certificate_role).")
    return config


def certificate_names(config, every_host=False):
    """The names the certificate covers: the site's host, its domain and the app hosts past "off" (as
    tools/app_hosts.py certificate_names gives them), or with every_host each app host listed, whatever its stage."""
    return [config["hostname"], config["hostname"].split(".", 1)[1],
            *(entry["host"] for entry in config.get("app_hosts", []) if every_host or entry["stage"] != "off")]


def aws_policy(config, need, every_host=False):
    """The AWS a step needs, as a session policy, from hosting_config (the account is the GitHub role's): the
    renewal reads and writes the ACME state object (tools/renew_certificates.py) and upserts or deletes the
    _acme-challenge TXT record of each name the certificate covers in the site's Route 53 zone (tools/acme_dns.py;
    Lego runs that hook and calls AWS itself for nothing); the monitor update replaces the monitor function's code.
    Nothing else. every_host names every app host, as the IAM user's policy does (aws_user_policy)."""
    account, names = config["certificate_role"].split(":")[4], certificate_names(config, every_host)
    statements = {"certificates": [
        {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject"],
         "Resource": f"arn:aws:s3:::{config['certificate_bucket']}/acme-state.tar.gz"},
        {"Effect": "Allow", "Action": ["route53:ChangeResourceRecordSets"],
         "Resource": f"arn:aws:route53:::hostedzone/{config['route53_zone']}",
         "Condition": {"ForAllValues:StringEquals": {
             "route53:ChangeResourceRecordSetsNormalizedRecordNames": [f"_acme-challenge.{name}" for name in names],
             "route53:ChangeResourceRecordSetsRecordTypes": ["TXT"],
             "route53:ChangeResourceRecordSetsActions": ["UPSERT", "DELETE"]}}}],
        "monitor": [{"Effect": "Allow", "Action": ["lambda:UpdateFunctionCode"],
                     "Resource": f"arn:aws:lambda:us-east-1:{account}:function:{config['monitor_function']}"}]}[need]
    return {"Version": "2012-10-17", "Statement": statements}


def aws_user_policy(config):
    """The evolvetech-release IAM user's policy (docs/aws-iam-evolvetech-release.json; a test keeps the two equal):
    what the two steps need, and asking STS for their sessions, under the names aws_session gives them. It names
    every app host in hosting.json whatever its stage, so moving a host past "off" needs no IAM change; each
    session is still allowed only the hosts past "off"."""
    account = config["certificate_role"].split(":")[4]
    needs = ("certificates", "monitor")
    return {"Version": "2012-10-17", "Statement": [
        *(statement for need in needs for statement in aws_policy(config, need, every_host=True)["Statement"]),
        {"Effect": "Allow", "Action": ["sts:GetFederationToken"],
         "Resource": [f"arn:aws:sts::{account}:federated-user/evolvetech-{need}" for need in needs]}]}


def aws_session(keys, profile, need, sha, minutes):
    """The AWS keys the step that needs them gets. A session the profile signed in with is passed on as it is (its
    reach is the profile's; aws_credentials allows that only when someone is watching). Long-term keys (an IAM
    user) never reach a step: here, outside the sandbox, they ask STS for a session (GetFederationToken) allowed
    only aws_policy's actions, from SHA's hosting.json, and lasting as long as the job may (15 minutes at least,
    STS's shortest), and the step gets that."""
    if not keys or keys.get("AWS_SESSION_TOKEN"):
        return keys
    policy, seconds = aws_policy(hosting_config(sha), need), max(900, int(minutes * 60))
    command = ["aws", "sts", "get-federation-token", "--profile", profile, "--name", f"evolvetech-{need}",
               "--duration-seconds", str(seconds), "--policy", json.dumps(policy, separators=(",", ":")),
               "--output", "json"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
        issued = json.loads(result.stdout)["Credentials"] if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        result, issued = None, None
    if not isinstance(issued, dict) or not all(isinstance(issued.get(name), str) and issued[name]
                                               for name in ("AccessKeyId", "SecretAccessKey", "SessionToken")):
        why = aws_said(result.stderr, masked({}, keys)) if result else "no answer"
        stop(f"AWS STS gave profile {profile!r} no session for the {need} step (it needs sts:GetFederationToken): "
             f"{why}")
    print(f"AWS: a {seconds // 60}-minute session for the {need} step, allowed only " + "; ".join(
        f"{', '.join(statement['Action'])} on {statement['Resource']}" for statement in policy["Statement"]))
    return {**keys, "AWS_ACCESS_KEY_ID": issued["AccessKeyId"], "AWS_SECRET_ACCESS_KEY": issued["SecretAccessKey"],
            "AWS_SESSION_TOKEN": issued["SessionToken"]}


def step_env(command, holds, secrets, sha, prune, allow_count, aws):
    """A deploy step's environment: the commit, and only the credential its workflow job holds. The prune gets
    BUNNY_PRUNE only from --prune; unset, the command's own default applies, as in the workflow."""
    env = base_env(EVOLVETECH_RELEASE=sha)
    if holds == "AWS":
        env.update(aws)
    elif holds:
        env[holds] = secrets[holds]
    if command == PRUNE:
        env.update({"BUNNY_PRUNE": prune} if prune else {})
        env.update({"LARGE_PRUNE_COUNT": str(allow_count)} if allow_count else {})
    return env


def gh(args, owner):
    """Runs gh as owner, the account that owns the repository, never as gh's active account (which it leaves as it
    is): owner's token is read here, outside any sandbox, and given to this one gh process as GH_TOKEN. It is never
    put in this process's environment, printed or recorded, and is masked in what gh returns. Stops if gh holds no
    token for owner: the tool does not fall back to another account."""
    try:
        read = subprocess.run(["gh", "auth", "token", "--hostname", "github.com", "--user", owner],
                              capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
        token = read.stdout.strip() if read.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        token = ""
    if not token:
        stop(f"gh holds no token for {owner}, who owns the repository on GitHub, and the tool asks GitHub as no other "
             f"account. Sign in once with gh auth login (gh auth switch makes your usual account active again).")
    try:
        done = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
                              env={**os.environ, "GH_TOKEN": token})
    except (OSError, subprocess.TimeoutExpired) as error:
        done = subprocess.CompletedProcess(["gh", *args], 1, "", str(error))
    return subprocess.CompletedProcess(done.args, done.returncode, mask(done.stdout, [token]), mask(done.stderr, [token]))


def actions_busy():
    """True or False: whether GitHub Actions is running a hosting workflow now; None if it cannot be told (origin is
    not on GitHub, gh is missing, GitHub does not answer). Asks as the repository's owner; stops if gh holds no
    token for that account (see gh)."""
    url = git("remote", "get-url", "origin")
    slug = re.sub(r"^.*github\.com[:/]|\.git$", "", url)
    if "github.com" not in url or not shutil.which("gh") or not re.fullmatch(r"[A-Za-z0-9-]+/[\w.-]+", slug):
        return None
    result = gh(["run", "list", "-R", slug, "--workflow", "hosting.yml", "--limit", "10", "--json", "status"],
                slug.split("/")[0])
    try:
        runs = json.loads(result.stdout) if result.returncode == 0 else None
    except ValueError:
        runs = None
    if not isinstance(runs, list):
        return None
    waiting = ("queued", "in_progress", "waiting", "pending", "requested")
    return any(isinstance(run, dict) and run.get("status") in waiting for run in runs)


def save_prune(copy, sha):
    """Keeps the prune's list and copies whenever it wrote them, even if it failed partway (as the workflow's
    always() upload does)."""
    if (copy / "bunny-prune/removed.txt").is_file():
        saved = private_dir(STATE / "bunny-prune") / f"{now()}-{sha[:12]}"
        shutil.copytree(copy / "bunny-prune", saved, symlinks=True)
        print(f"Saved the list (and copies) of the pruned files to {saved}.")


def deploy(sha, dry_run, rollback, prune, allow_count, authority, actions_check=True):
    mains = tips(remotes(authority), MAIN, authority)
    sha = commit_of(sha)
    if not mains.get(authority) or not ancestor(sha, mains[authority]):
        stop(f"{sha} is not on {authority}/main. Only merged, reviewed commits deploy.")
    lagging = [name for name, main in mains.items() if not main or not ancestor(sha, main)]
    if lagging:
        print(f"Note: main on {lagging} does not have {sha[:12]} yet; run: python3 -I tools/release.py sync")
    record = passing_record(sha, authority)
    if not git("cat-file", "-e", f"{sha}:tools/release.py", ok=True):
        stop(f"{sha[:12]} predates release.py deploys (PR 88); its deploy.py cannot run the prune here. Roll back "
             "below it by hand: README, Rolling back a deploy.")
    problems = plan_problems(git("show", f"{sha}:.github/workflows/hosting.yml"))
    if problems:
        stop(f"{sha[:12]}'s hosting.yml deploys differently from this tool: {problems}. Deploy it with the tool "
             "from that commit, or by hand (README, Rolling back a deploy).")
    seen = remote_ref(authority, LEDGER)
    releases = [entry for entry in read_ledger(authority) if entry.get("kind") == "release"
                and entry.get("result") == "ok" and entry.get("sha") != sha]
    previous = releases[0] if releases else None
    if previous and ancestor(sha, previous["sha"]) and not rollback:
        stop(f"{sha[:12]} is older than the last release {previous['sha'][:12]}. Add --rollback if you mean to go "
             "back to it.")
    require_reviewed_tool(authority, dry_run)
    secrets = load_secrets()
    missing = sorted({holds for _, _, planned in DEPLOY for _, _, holds, _ in planned if holds} - set(secrets))
    if missing and not dry_run:
        stop(f"Missing {missing}: see docs/local-release.md for {SECRETS}.")
    try:
        busy = actions_busy()
    except SystemExit as error:  # No token for the repository's owner: it cannot be told, so stop unless told not to.
        if actions_check:
            raise
        print(f"Note: {error}")
        busy = None
    if busy:
        stop("A hosting workflow is running in GitHub Actions; wait for it to finish.")
    if busy is None and actions_check:
        stop("Could not tell whether GitHub Actions is deploying (gh must be signed in and see the repository). "
             "Check by hand, then add --no-actions-check; the ledger records that you did.")
    actions = "no hosting run" if busy is False else "not checked (--no-actions-check)"
    print("GitHub Actions:", actions)
    need_sandbox()
    aws = aws_credentials(secrets["AWS"]) if not dry_run else {}
    hidden = masked(secrets, aws)
    lock, result, steps, deploy_id = None, "dry-run" if dry_run else "ok", [], None
    if dry_run:
        held = remote_ref(authority, LOCK)
        print(f"Release lock on {authority}:", f"held: {note_text(authority, LOCK, held)}" if held else
              "free (a dry run does not take it).")
    else:
        lock = take_lock(authority, sha)
        if remote_ref(authority, LEDGER) != seen:
            drop_lock(authority, lock)
            stop("Another release was recorded meanwhile; run the deploy again.")
    try:
        # Like the workflow's jobs, the tests and each deploy job get a fresh copy, so nothing one job writes is
        # published by another.
        with tempfile.TemporaryDirectory(prefix="evolvetech-verify-") as folder:
            copy = Path(folder) / "copy"
            export(sha, copy)
            verify, node = check_plan(copy, [("hosting.yml", "verify")])
            same_node(node)
            required = [(command, cwd, False) for command, cwd, _ in verify]
            for done in run_checks(required, copy, "deploy", 10, hidden):
                steps.append({"run": done["run"], "code": done["code"]})
                if done["code"]:
                    stop(f"Verify failed at: {done['run']}. Nothing was deployed.")
        for job, minutes, planned in DEPLOY:
            with tempfile.TemporaryDirectory(prefix=f"evolvetech-{job}-") as folder:
                copy = Path(folder) / "copy"
                export(sha, copy)
                code = 0
                try:
                    for command, cwd, holds, changes in planned:
                        mode = prune
                        if changes is None:  # The prune: a dry run lists what it would remove, read-only.
                            changes, mode = (prune or "on") == "on" and not dry_run, "dry-run" if dry_run else prune
                        if (dry_run and changes) or (holds and holds not in secrets) or (dry_run and holds == "AWS"):
                            why = "changes hosting" if changes else f"no {holds}"
                            print(f"\n(dry run: {why}) would run: {command}")
                            steps.append({"run": command, "code": None})
                            continue
                        if command in NETWORK_STEPS:
                            require_registry_only(copy, cwd)
                        session = aws_session(aws, secrets.get("AWS"), "monitor", sha, minutes) if holds == "AWS" else {}
                        hidden = [*hidden, *masked({}, session)]
                        env = step_env(command, holds, secrets, sha, mode, allow_count, session)
                        code, output = run_step(command, copy, cwd, env, network=True, minutes=minutes, secrets=hidden,
                                                cache="deploy" if command in NETWORK_STEPS else None)
                        steps.append({"run": command, "code": code})
                        found = re.search(r"Netlify: production deploy ready: (\S+)", output)
                        deploy_id = found.group(1) if found else deploy_id
                        if code:
                            result = f"failed at: {command}"
                            break
                finally:
                    if job == "prune":
                        save_prune(copy, sha)
                if job == "prune" and code == 0 and (copy / "bunny-prune/removed.txt").is_file():
                    code, _ = run_step(RECHECK, copy, ".", base_env(), network=True, minutes=minutes)
                    steps.append({"run": RECHECK, "code": code})
                    result = f"failed at: {RECHECK}" if code else result
            if result not in ("ok", "dry-run"):
                break
    except BaseException as error:
        result = f"stopped: {error}" if isinstance(error, SystemExit) else f"stopped: {type(error).__name__}"
        raise
    finally:
        if not dry_run:
            try:
                append_ledger({"kind": "release", "sha": sha, "tree": record["tree"], "at": now(), "result": result,
                               "previous": previous and previous["sha"], "netlify_deploy": deploy_id,
                               "prune": prune or "on", "actions": actions, "lock": lock, "steps": steps},
                              False, authority)
            except BaseException as error:
                print(f"WARNING: the release was not recorded on {authority} ({error}); it is in "
                      f"{STATE / 'ledger.jsonl'} if that write worked.")
            drop_lock(authority, lock)
        print(f"\nRelease {sha[:12]}: {result}.")
        print(f"Rollback: python3 -I tools/release.py deploy {previous['sha']} --rollback" +
              (f"\n  Netlify alone, at once: publish deploy {previous['netlify_deploy']} in the Netlify dashboard."
               if previous.get("netlify_deploy") else "") if previous else
              "Rollback: no earlier release in the ledger; see README, Rolling back a deploy.")
    level(dry_run, authority)
    if result == "ok" and config_list("release.public"):
        print(f"Public mirrors: check the new commits for personal information, then run: python3 -I "
              f"tools/release.py publish {sha} (--dry-run lists the commits that would become public).")
    return 0 if result in ("ok", "dry-run") else 1


def expiry_seen(copy):
    """When the certificate each CDN serves for each site name expires, read here over TLS as any visitor would,
    the monitor's way (the CDN's address, the site name for SNI, the certificate verified):
    {"NAME via CDN": ISO time, or "error: ..." if it cannot be read or does not verify, as when expired}. The names
    are the certificate's: on Netlify every one, on Bunny all but a function app host (Netlify only)."""
    try:
        config = json.loads((copy / "hosting.json").read_text())
        functions = {entry["host"] for entry in config.get("app_hosts", []) if entry["kind"] == "function"}
        names = certificate_names(config)
        targets = {config["netlify_target"]: names, config["bunny_target"]: [n for n in names if n not in functions]}
    except (OSError, ValueError, KeyError, IndexError, AttributeError, TypeError) as error:
        return {"hosting.json": f"error: {error}"}
    seen = {}
    for target, names in targets.items():
        for name in names:
            try:
                with socket.create_connection((target, 443), timeout=15) as raw, \
                        ssl.create_default_context().wrap_socket(raw, server_hostname=name) as tls:
                    until = ssl.cert_time_to_seconds(tls.getpeercert()["notAfter"])
                seen[f"{name} via {target}"] = datetime.fromtimestamp(until, timezone.utc).isoformat()
            except (OSError, ValueError, KeyError, TypeError) as error:
                seen[f"{name} via {target}"] = f"error: {error}"
    return seen


def read_runs():
    """The certificates runs recorded on this machine, oldest first; a line that cannot be read is skipped."""
    path, runs = STATE / "certificates.jsonl", []
    for line in path.read_text().splitlines() if path.is_file() else []:
        try:
            run = json.loads(line)
        except ValueError:
            continue
        if isinstance(run, dict) and isinstance(run.get("expiry"), dict):
            runs.append({**run, "expiry": {k: v for k, v in run["expiry"].items() if isinstance(v, str)}})
    return runs


def renew(run, dry_run, authority, force):
    """The steps of hosting.yml's certificates job on a fresh copy of the authority's main; fills in run."""
    main = tips([authority], MAIN, authority).get(authority)
    if not main:
        stop(f"{authority} has no main.")
    run["commit"] = main
    require_reviewed_tool(authority, dry_run)
    try:  # As for a deploy: main gets every hosting credential only once main's tool has checked it.
        passing_record(main, authority)
    except SystemExit as error:
        again = f"python3 -I tools/release.py{' --remote local' * (authority == 'local')} certificates"
        unchecked = (f"{str(error).split(' Run:')[0]} The renewal holds every hosting credential, so it waits until "
                     f"main's release tool has checked {authority}/main. In a checkout of {main[:12]}, run "
                     f"`python3 -I tools/release.py check {main}`, then `{again}` (or wait for the timer).")
        if not dry_run:
            stop(unchecked)
        print(f"Note: {unchecked} A real run would stop here.")
    problems = certificate_problems(git("show", f"{main}:.github/workflows/hosting.yml"))
    if problems:
        stop(f"{main[:12]}'s hosting.yml renews differently from this tool: {problems}. Renew with the tool from "
             "that commit, or from GitHub Actions.")
    _, minutes, planned = CERTIFICATES
    holds = [["AWS"] * keys + [name for name, value in env.items() if value == secret(name)]
             for _, keys, env in planned]
    secrets = load_secrets()
    missing = sorted({name for names in holds for name in names} - set(secrets))
    if missing and not dry_run:
        stop(f"Missing {missing}: see docs/local-release.md for {SECRETS}.")
    need_sandbox()
    aws = aws_credentials(secrets["AWS"]) if not dry_run else {}
    hidden, deadline = masked(secrets, aws), time.monotonic() + minutes * 60
    with tempfile.TemporaryDirectory(prefix="evolvetech-certificates-") as folder:
        copy, scratch = Path(folder) / "copy", Path(folder) / "job"
        export(main, copy)
        # The job's /tmp and home, which its steps share, as on a runner: Lego goes from the install step to the
        # renewal. It stays on disk; the keys are only ever in the renewal's TMPDIR, in memory (MEMORY_TMP).
        scratch.mkdir(mode=0o700)
        for (command, keys, settings), names in zip(planned, holds):
            if dry_run and names:  # Only the renewal holds credentials, and it changes hosting.
                print(f"\n(dry run: changes hosting, holds {', '.join(names)}) would run: {command}")
                run["steps"].append({"run": command, "code": None})
                continue
            minutes_left = max(deadline - time.monotonic(), 1) / 60
            session = aws_session(aws, secrets.get("AWS"), "certificates", main, minutes_left) if keys else {}
            hidden = [*hidden, *masked({}, session)]
            env = base_env(**session)
            for name, value in settings.items():
                env[name] = secrets[name] if value == secret(name) else (
                    ("true" if force else "false") if value == FORCE else value)
            code, output = run_step(command, copy, ".", env, network=True, secrets=hidden, scratch=scratch,
                                    minutes=minutes_left, memory_tmp=True)
            run["steps"].append({"run": command, "code": code})
            found = re.search(r"Certificates installed on both CDNs; (renewed|not yet due)", output)
            run["renewed"] = found.group(1) == "renewed" if found else run["renewed"]
            if code:
                run["result"] = f"failed at: {command.splitlines()[0]}"
                break
        run["expiry"] = expiry_seen(copy)


def certificates(dry_run, authority, force=False):
    """hosting.yml's certificates job, run here from the authority's main (tools/systemd runs it daily): Lego renews
    when Let's Encrypt says the certificate is due (now, with --force-renewal, as the workflow's input), and the
    certificate in the S3 state is installed on both CDNs every run. As deploy runs its jobs: main's tool only,
    the steps held to main's hosting.yml, each sandboxed with the network under Landlock and only the credentials
    its workflow step gets. No release lock: it writes nothing a deploy writes (docs/local-release.md); a lock in
    the state folder keeps two renewals on this machine apart, and one that overlaps a renewal elsewhere does no
    harm: each installs a valid certificate, and the next run installs the one in the S3 state on both CDNs. Each
    run is recorded in the state folder's certificates.jsonl, with the expiry dates the CDNs serve afterwards."""
    previous = signal.signal(signal.SIGTERM, lambda *_: sys.exit("stopped by SIGTERM"))  # systemd stops it cleanly
    private_dir(STATE)
    lock = os.open(STATE / "certificates.lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            stop("Another certificates run is in progress on this machine.")
        # invocation: systemd's ID for the service's run, so evolvetech-certificates-failed.service records a run
        # only when release.py did not (the fetch of main failed, or it was killed).
        run = {"schema": 1, "at": now(), "invocation": os.environ.get("INVOCATION_ID"), "authority": authority,
               "commit": None, "dry_run": dry_run, "force_renewal": force, "result": "dry-run" if dry_run else "ok",
               "renewed": None, "expiry": {}, "steps": []}
        try:
            renew(run, dry_run, authority, force)
        except BaseException as error:
            run["result"] = f"stopped: {error}" if isinstance(error, SystemExit) else f"stopped: {type(error).__name__}"
            raise
        finally:
            run["finished"] = now()
            append_private(STATE / "certificates.jsonl", run)
            renewed = {True: "renewed", False: "not due, installed again", None: "nothing installed"}[run["renewed"]]
            print(f"\nCertificates: {run['result']} ({renewed}). Expiry seen:" +
                  "".join(f"\n  {name}: {until}" for name, until in run["expiry"].items()) +
                  ("" if run["expiry"] else " none") + f"\nRecorded in {STATE / 'certificates.jsonl'}.")
    finally:
        os.close(lock)
        signal.signal(signal.SIGTERM, previous)
    return 0 if run["result"] in ("ok", "dry-run") else 1


def publish(sha, dry_run, authority):
    """Pushes the live release to main on each public mirror (git config --add release.public NAME), as the
    public evolvetech-site repository has always received main, with that mirror's own key
    (git config remote.NAME.releaseKey PATH). Only main: no other branch, no tag, no lock, no ledger. Manual only:
    everything it pushes becomes public for good, so check those commits for personal information first (a dry
    run lists them)."""
    sha = commit_of(sha)
    main = tips(remotes(authority), MAIN, authority).get(authority)
    if not main or not ancestor(sha, main):
        stop(f"{sha[:12]} is not on {authority}/main; only released commits of main are published.")
    last = [e for e in read_ledger(authority) if e.get("kind") == "release" and e.get("result") == "ok"]
    if not last or last[0]["sha"] != sha:
        stop(f"{sha[:12]} is not the last successful release; publish only what is live.")
    problems = 0
    for name in config_list("release.public"):
        key = config_list(f"remote.{name}.releaseKey")
        key = Path(key[0]).expanduser() if key else None
        try:
            current = remote_ref(name, MAIN, key=key)
            if current and not git("cat-file", "-e", f"{current}^{{commit}}", ok=True):
                stop(f"its main {current[:12]} is not in this repository")
            if current and not ancestor(current, sha):
                print(f"Public mirror {name}: main {current[:12]} is not behind {sha[:12]}; left alone.")
                continue
            span = f"{current}..{sha}" if current else sha
            count = git("rev-list", "--count", span)
            print(f"Public mirror {name}: {count} commits become public; check them with: git log -p {span}")
            push(name, sha, MAIN, dry_run, current, key=key)
        except SystemExit as error:
            print(f"WARNING: public mirror {name} not updated: {str(error).splitlines()[0]}")
            problems += 1
    return 1 if problems else 0


def status(authority):
    names = remotes(authority)
    for ref in (MAIN, LEDGER):
        for name, sha in tips(names, ref, authority).items():
            print(f"{name:>10} {ref.rsplit('/', 1)[1]:<6} {sha or '-'}")
    held = remote_ref(authority, LOCK)
    print(f"Release lock on {authority}:", f"held: {note_text(authority, LOCK, held)} ({held})" if held else "free")
    if git("rev-parse", "--verify", "--quiet", f"refs/remotes/{authority}/main", ok=True):
        main = git("rev-parse", f"refs/remotes/{authority}/main")
        found = "yes" if record_path(tree_of(main)).is_file() else "none"
        print(f"Check record for {authority}/main ({main[:12]}): {found}")
    for entry in read_ledger(authority)[:8]:
        review = f" review: {entry['review']}" if entry.get("review") else ""
        print(f"  {entry.get('at')} {entry['kind']:>7} {entry['sha'][:12]} {entry.get('result', '')}{review}")
    print("Public mirrors:", ", ".join(config_list("release.public")) or "none")
    last, backup = STATE / "backup-last", config_list("release.backup")
    shown = [*backup] or ["none (git config release.backup HOST:PATH)"]
    if last.is_file():
        shown.append(f"(last copy {last.read_text().strip()})")
    problem = NETWORK_ONLY and backup and backup_problem(backup[0])
    if problem:
        shown.append(f"REFUSED: {problem}")
    print("Backup:", *shown)
    runs = read_runs()
    if runs:
        print(f"Certificates: last run {runs[-1]['at']}: {runs[-1]['result']}")
        print("  Expiry:", certificate_expiry(runs))
    return 0


def certificate_expiry(runs):
    """What status says of the certificates' expiry: the earliest date the last run read from the CDNs, or plainly
    that it read none, and then the last date any run read."""
    def read(run):
        return sorted(value for value in run["expiry"].values() if value[:1].isdigit())

    def left(date):
        return f"{date} ({(datetime.fromisoformat(date) - datetime.now(timezone.utc)).days} days)"
    last = runs[-1]["expiry"]
    if read(runs[-1]):
        failed = len(last) - len(read(runs[-1]))
        return f"earliest seen {left(read(runs[-1])[0])}" + (f"; {failed} of {len(last)} reads failed" if failed else "")
    before = next((run for run in reversed(runs) if read(run)), None)
    said = (f"EVERY READ FAILED ({len(last)}), as when a certificate has expired or a CDN serves the wrong one: "
            f"{next(iter(last.values()))}" if last else "the last run read none (it stopped first)")
    return said + (f"; last read {left(read(before)[0])} on {before['at']}" if before else "; never read")


def unlock(commit, authority):
    held = remote_ref(authority, LOCK)
    if held != commit:
        stop(f"The lock on {authority} is {held or 'not held'}, not {commit}; nothing removed.")
    drop_lock(authority, commit)
    print("Lock removed.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--remote", default="origin", choices=["origin", "local"],
                        help="whose main decides what may merge and deploy, and which holds the lock and ledger: "
                        "origin (GitHub), or local (this machine's authority, while GitHub is down)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check").add_argument("sha")
    merging = commands.add_parser("merge")
    merging.add_argument("sha")
    merging.add_argument("--review", required=True, help="who reviewed it and where, such as the PR review's URL")
    merging.add_argument("--dry-run", action="store_true")
    commands.add_parser("sync").add_argument("--dry-run", action="store_true")
    deploying = commands.add_parser("deploy")
    deploying.add_argument("sha")
    deploying.add_argument("--dry-run", action="store_true")
    deploying.add_argument("--rollback", action="store_true", help="allow a commit older than the last release")
    deploying.add_argument("--prune", choices=["dry-run", "on"],
                           help="the Bunny prune; default on, as in hosting.yml (dry-run only lists the files)")
    deploying.add_argument("--allow-large-prune", type=int, metavar="COUNT")
    deploying.add_argument("--no-actions-check", action="store_true",
                           help="deploy even if it cannot be told whether GitHub Actions is deploying (recorded)")
    publishing = commands.add_parser("publish")
    publishing.add_argument("sha")
    publishing.add_argument("--dry-run", action="store_true")
    renewing = commands.add_parser("certificates", help="renew and install the TLS certificates (hosting.yml)")
    renewing.add_argument("--dry-run", action="store_true")
    renewing.add_argument("--force-renewal", action="store_true",
                          help="renew even if not due, as the workflow's force_renewal input (Let's Encrypt allows "
                          "5 a week)")
    commands.add_parser("status")
    commands.add_parser("unlock").add_argument("commit")
    commands.add_parser("restore", help="make a backup the local authority again").add_argument("source")
    args = parser.parse_args(argv)
    if args.command == "check":
        return check(args.sha)
    if args.command == "merge":
        return merge(args.sha, args.review, args.dry_run, args.remote)
    if args.command == "sync":
        return sync(args.dry_run, args.remote)
    if args.command == "deploy":
        return deploy(args.sha, args.dry_run, args.rollback, args.prune, args.allow_large_prune, args.remote,
                      not args.no_actions_check)
    if args.command == "publish":
        return publish(args.sha, args.dry_run, args.remote)
    if args.command == "certificates":
        return certificates(args.dry_run, args.remote, args.force_renewal)
    if args.command == "status":
        return status(args.remote)
    if args.command == "restore":
        return restore(args.source)
    return unlock(args.commit, args.remote)


if __name__ == "__main__":
    sys.exit(main())
