# Releasing without GitHub Actions

`tools/release.py` checks, merges and deploys the site from a machine you trust, with no GitHub Actions minutes
and no paid service. It runs the same steps as `.github/workflows/check.yml` and `hosting.yml`, so the two paths
cannot drift: it reads the test steps from the workflows themselves, and refuses to deploy a commit whose
`hosting.yml` deploys differently from the tool.

Always run it with `python3 -I` from a checkout of `main` (it restarts itself with `-I` if you forget, before it
imports anything): `-I` keeps a file planted next to it, such as `tools/uuid.py`, and `PYTHON*` variables out of
its imports.

```sh
python3 -I tools/release.py check SHA                 # every check.yml and hosting.yml verify test, sandboxed
python3 -I tools/release.py merge SHA --review "PR 90, reviewed by ..." [--dry-run]
python3 -I tools/release.py deploy SHA [--dry-run]    # hosting.yml's deploy, under the release lock
python3 -I tools/release.py certificates [--dry-run]  # hosting.yml's certificate renewal, from main (daily timer)
python3 -I tools/release.py sync [--dry-run]          # origin and local level with the authority, then a backup
python3 -I tools/release.py publish SHA [--dry-run]   # by hand: the live release to the public mirrors
python3 -I tools/release.py status
python3 -I tools/release.py restore SOURCE            # by hand: a backup becomes the local authority again
```

Add `--remote local` (before the command) while GitHub is down; see below.

## What each command does

- `check SHA` writes the commit's files into a temporary folder the way a checkout does (a fresh index, so
  `.gitattributes` export rules do not apply and nothing uncommitted comes along) and runs every `run:` step of
  the `static` job in `check.yml` and the `verify` job in `hosting.yml`, each once, with Actions' shell. A step
  the tool cannot run the way Actions would (an `if:`, a secret, an unknown action or checkout input, job- or
  workflow-level `env:` or `defaults:`, a layout it cannot read with certainty) stops the check; so does a
  workflow with no steps.
- Every step runs in a bubblewrap sandbox (`bwrap`, required): the system read-only, an empty home folder,
  `/tmp` and `/var/tmp`; all of `/home`, `/run` (agent, keyring and docker sockets), `/mnt`, `/media`, the tool's
  state folder and `~/.config/evolvetech` hidden; its own process list, so it cannot read another process's
  environment; only the copy writable. From the tool a step gets only locale and terminal settings, your user
  name, `PATH`, `HOME`, `TMPDIR` and `CI=true`. Check steps have no network, so they cannot reach this
  machine's local services either. Only the first `npm ci --ignore-scripts` gets the network and a package cache,
  and only if the commit gives npm nothing to run: no `.npmrc` npm would read (in that folder or one above it), no
  shrinkwrap, and in `package-lock.json` only `https://registry.npmjs.org/` tarballs with a `sha512` integrity
  hash and none marked as bundled; otherwise the check stops. No step can read what you type into the tool.
- A step that has the network (that `npm ci`, and every deploy step) also runs under Landlock, set up as the
  first thing in its sandbox: TCP connections only to ports 443, 80 and 53, no listening port, and no abstract
  unix socket made outside the sandbox (X11, D-Bus). So the Chrome debugging ports and other local services stay
  out of reach. This needs Linux 6.12 or later (Landlock ABI 6); the tool refuses to run without it. Landlock
  limits ports, not hosts, and does not cover UDP (DNS). The first real deploy is also the first time the Netlify
  CLI runs under Landlock: if it needs another port, its connection is refused and the deploy stops before
  anything changes for visitors. Add that port to `NET_PORTS` and to this paragraph, then deploy again.
- The tool, outside the sandbox, saves a pass as `~/.local/state/evolvetech-release/checks/<tree>.json` with the
  blob IDs of the release tool that ran it. It is tied to the commit's tree, so the same files merged by
  fast-forward keep their record.
- `merge SHA --review TEXT` needs that passing record, made by the release tool that is on the authority's
  `main`, and an independent review, which you name in TEXT. It fast-forwards `main` to SHA on `origin` and on
  the local authority (whichever it can reach besides the authority), records the merge in the ledger, brings
  the other one's ledger level and backs up. It never forces: if a remote's `main` is not an ancestor of SHA, or
  the remotes have diverged, it stops before pushing anything.
- `deploy SHA` deploys only a commit that is on the authority's `main`, has such a record, contains
  `tools/release.py` and whose `hosting.yml` runs exactly the tool's deploy steps. It refuses a commit older than
  the last release unless you add `--rollback`, and a real deploy refuses to run a release tool that differs from
  the one on `main`. It stops if it cannot tell whether GitHub Actions is deploying (`gh` signed out or GitHub
  unreachable) unless you add `--no-actions-check`, which the ledger records. It asks GitHub as the account that
  owns the repository, whichever account `gh` has active (it never switches it): the tool reads that account's
  token with `gh auth token --user OWNER` and gives it to that one `gh` call as `GH_TOKEN`, masked and never
  printed or kept. If `gh` holds no token for the owner, it stops rather than ask as another account. It takes
  the release lock, runs
  `hosting.yml`'s `verify` steps, then each deploy job on its own fresh copy, in order: Netlify, Bunny,
  `check_delivery.py --live`, the monitor Lambda update, `check_delivery.py --headers`, then the Bunny prune,
  which removes files gone from `public/` exactly as the workflow does. The repository variable `BUNNY_PRUNE`
  in GitHub does not reach this tool; to pause pruning here, deploy with `--prune dry-run`, which only lists the
  files. Each
  step holds only the credential its workflow job holds, and token values are masked in its output. For the
  Lambda update the tool asks AWS, outside the sandbox, for a session allowed only that update (see One-time
  setup, AWS) and gives it to that step alone; no step sees `~/.aws`. If the prune saved files and then failed, the saved list and
  copies are still kept under the state folder's `bunny-prune/`. Whatever happens, the release goes into the
  ledger, the lock is removed and the rollback command is printed. Each job has the workflow's time limit.
- `--dry-run` does all of that except pushes and the calls that change hosting (uploads, edge rules, purges,
  the Lambda update, a real prune). The live checks and a dry-run prune still run, read-only.
- `certificates` runs `hosting.yml`'s `certificates` job on a fresh copy of the authority's `main`; see
  [Renewing the certificates](#renewing-the-certificates).

## The lock, the ledger, the local authority and the backup

The lock and the ledger are plain git refs on the authority remote (`origin`, GitHub, by default), so they need
no server:

- `refs/release/lock` exists only while a release runs. It is created with an empty lease, so two releases can
  never both take it. If a release stops without removing it, `status` shows it; check the live site, then
  `python3 -I tools/release.py unlock COMMIT` removes that exact lock and no other.
- `refs/release/ledger` is a chain of commits with no files, one per merge or release; the message is the JSON
  record (commit, tree, result, steps, Netlify deploy ID, the previous release). New entries are pushed without
  force, so an entry is never lost. A copy is kept in `~/.local/state/evolvetech-release/ledger.jsonl`. An entry
  that cannot be read is skipped with a warning.
- Only exact ref names count: a branch named `x/refs/heads/main` is never taken for `main`, the lock or the
  ledger.

Git talks to exactly two private repositories: `origin` (GitHub, over the network) and the local authority, a
bare repository the tool keeps in its own state folder, `~/.local/state/evolvetech-release/authority.git`
(only you can open it). It follows the authority's `main` and ledger, by fast-forward only, after every merge,
sync and release. The tool refuses any other remote that is a folder on this machine: git run against a folder
uses that folder's config and hooks, and enters a `.git` inside it first, so a folder someone else can write,
such as the Storage Box's sshfs mount, could run commands here.

While GitHub is down, `--remote local` makes the local authority decide: merges, the lock and the ledger go
there, and `origin` is skipped after a timeout. When GitHub is back, `sync --remote local` brings GitHub's `main`
level, but only to a commit the ledger shows as merged, and pushes the ledger; then go back to the default
(`--remote origin`). Release from one machine at a time: with `--remote local` the lock only covers this one.

The Storage Box is only a backup, never a git remote. After every merge, sync and release the tool copies the
local authority there with rsync, one way, into a new dated folder (`YYYYMMDDTHHMMSS...Z/`) that hard-links the
files unchanged since the last copy (`--link-dest`), so each copy is whole and older copies are never changed or
deleted. Git never runs on the box. A failed copy only warns; the next merge, sync or release copies again.

The public source mirrors (`evolvetech-site` on GitHub, and Codeberg if you add it) are not private mirrors.
`publish SHA` gives them `main` and nothing else (no other branch, tag, lock or ledger), each with its own deploy
key. It publishes only the live release, and only a commit on the authority's `main`. It never runs by itself:
everything it pushes is public for good, so after a release `deploy` prints the command. First check the new
commits for personal information; `publish SHA --dry-run` lists them, and `git log -p` shows them. No private
remote may point where a public mirror does, under any name or URL form (ssh or https, a path or `file://`).

## Reconciling with GitHub Actions

A deploy from the tool and a deploy from Actions of the same commit run the same scripts on the same files:
Netlify makes a new deploy of the same files (it uploads only changed ones), Bunny receives the same bytes, edge
rules and purge, and the monitor Lambda gets the same code. A later Actions run on that commit therefore changes
nothing a visitor sees. The tool refuses to start while a hosting workflow run is queued or in progress. Actions
does not yet take the release lock; until it does, do not deploy from both at once. The Netlify deploy message is
the commit for both paths, so the Netlify dashboard shows which commit is live whichever path deployed it.

## Renewing the certificates

Both CDNs serve Let's Encrypt certificates that last 90 days. GitHub Actions renewed them daily (`hosting.yml`, job
`certificates`); without Actions, a systemd timer on this laptop runs the same job every day it is on:

```sh
python3 -I tools/release.py certificates --dry-run          # everything that changes nothing
python3 -I tools/release.py certificates                    # Lego renews if due; both CDNs get the certificate
python3 -I tools/release.py certificates --force-renewal    # renew now, as the workflow's force_renewal input
```

- It runs exactly the job's steps, with the gates of `deploy`: the tool must be the one on the authority's `main`,
  and `main` must have a passing check made by that tool, so a commit pushed straight to `main` (GitHub cannot
  protect it in this private repository, and anyone holding the token can push) never runs with the hosting
  credentials. If it has none, the run stops before any step and says what to run: in a checkout of that commit,
  `python3 -I tools/release.py check <sha>`, then `certificates` again (or wait for the timer). A dry run only
  notes either. It also stops unless `main`'s `hosting.yml` runs the steps the tool holds (`CERTIFICATES` in
  `tools/release.py`): the same commands, the same settings, each credential in the same step, the AWS sign-in
  before the renewal. `tools/test_release.py` fails when the two drift apart, so a change to the job needs the
  same change in the tool.
- The steps run on a fresh copy of `main`, each in the sandbox with the network under Landlock, sharing one `/tmp`
  and home as the steps of a job share a runner: the first, with no credential, downloads Lego and unpacks it
  only if the archive's SHA-256 is the one pinned in `hosting.yml` and the tool (`LEGO_SHA256`), not a checksum
  list from the same release, since Lego gets every credential of the job; the second,
  `tools/renew_certificates.py`, gets `BUNNY_API_KEY`, `NETLIFY_AUTH_TOKEN`, `ACME_EMAIL` and an AWS session (see
  One-time setup), and nothing else. The job's 30-minute limit applies. A new Lego version needs its new SHA-256
  in both places: check the release's checksum list against the hash of the downloaded archive.
- The keys never touch the disk: each step's `TMPDIR` is a tmpfs of its own (`MEMORY_TMP`), where the renewal
  unpacks the ACME account key and the certificates' keys from the S3 state, and it is gone when the step ends,
  however it ends (`SIGKILL`, the memory limit, a power cut). Only Lego, which is public, stays in the shared
  `/tmp` on disk, so the 21 MB download and the unpacked program take no memory.
- `--dry-run` downloads and checks Lego (so the sandbox, Landlock and the network are tested) and skips the
  renewal, which holds the credentials and changes hosting. It needs no tokens.
- Every run is recorded, also a failed or stopped one, as a line in
  `~/.local/state/evolvetech-release/certificates.jsonl`: when, the commit, the result, whether it renewed, and
  the expiry date each CDN serves for each name the certificate covers afterwards (www, the bare domain and the app
  hosts past `off`; Bunny skips a function host, which only Netlify serves), read over TLS the monitor's way (the
  CDN's address, the site name, the certificate verified; an expired one shows as an error). `status` prints the last run and
  the earliest expiry it read, or says plainly that every read failed (as when a certificate has expired) and
  when one last succeeded.
- No release lock. `deploy` takes it because two deploys write the same things: site files, edge rules, purges,
  the Netlify deploy, the monitor Lambda and the prune. The certificates job writes none of those. It writes the
  ACME state object in S3, the `_acme-challenge` TXT records in both DNS zones and each CDN's certificate, which
  no deploy touches, so a renewal and a deploy cannot undo each other's work. Taking the lock would only make
  renewals depend on GitHub (where the lock is) and wait on a lock a stopped deploy left. Two renewals do share
  the S3 state, so a lock in the state folder (`certificates.lock`) keeps two on this machine from overlapping.
  One that overlaps a renewal elsewhere (GitHub Actions, another machine) does no harm: each installs a valid
  certificate, and the next run installs the one in the S3 state on both CDNs.

### Every day, with the systemd timer

`tools/systemd/` holds a user service, its timer and the service that reports a failure. The service never runs
your checkout's files: it fetches the authority's `main`, adds a worktree of it (hooks off) in its runtime folder,
in memory, holding only `tools/release.py`, runs `certificates` from there and removes the worktree; `release.py`
exports the copy the steps run on itself. The
timer starts it daily (`OnCalendar=daily`, a random delay of up to an hour) and, as `Persistent=true`, at the next
start after a day the laptop was off. It renews when the laptop is on during the weeks before expiry: Lego renews
once Let's Encrypt's renewal window opens, about 30 days before a 90-day certificate expires, so there are many
chances.

Install from a checkout of `main`, copying the units so they do not change when the checkout switches branches:

```sh
install -D -m 644 -t ~/.config/systemd/user tools/systemd/evolvetech-certificates.{service,timer} \
  tools/systemd/evolvetech-certificates-failed.service
systemctl --user daemon-reload
systemctl --user enable --now evolvetech-certificates.timer
```

- If the clone is not at `~/Dev/evolvetech.dev`, `systemctl --user edit evolvetech-certificates.service` and add
  these lines, since the service sees only that clone's git data:

  ```ini
  [Service]
  Environment=EVOLVETECH_REPO=/path/to/clone
  BindPaths=/path/to/clone/.git
  BindReadOnlyPaths=/path/to/clone/.git/config /path/to/clone/.git/hooks
  ```
- It needs the `evolvetech-release` IAM user's profile (One-time setup, AWS): run by the timer, the tool refuses
  any AWS session, `aws login` included, since a step could only get it whole.
- It runs while you are logged in: the GitHub token (`gh`) it uses is unlocked then. A failed run is recorded, and
  the next day it tries again. When `status` shows fewer than 30 days left and no renewal, look at why and start
  it: `systemctl --user start evolvetech-certificates.service`.
- While GitHub is down, switch it to the local authority (`systemctl --user edit evolvetech-certificates.service`):

  ```ini
  [Service]
  Environment=EVOLVETECH_AUTHORITY=local
  Environment=EVOLVETECH_FETCH=%h/.local/state/evolvetech-release/authority.git
  ```

  and remove those lines (`systemctl --user revert evolvetech-certificates.service`) when it is back.
- A failed run (`OnFailure=`) starts `evolvetech-certificates-failed.service`: a desktop notification, and a
  record in `certificates.jsonl` when `release.py` made none for that run (the fetch of `main` failed, or the
  service was killed or timed out), so `status` shows every failure.
- Check it: `systemctl --user list-timers evolvetech-certificates.timer`, `journalctl --user -u
  evolvetech-certificates.service`, and `python3 -I tools/release.py status`.
- The service runs in a user namespace with the system read-only and an empty home that holds only what
  `release.py` needs: the clone's `.git` (its config and hooks read-only), the state folder, and, read-only, the
  AWS CLI with its config and keys, gh's sign-in and `release.json`. Its `/tmp` is its own, removed when it stops.
  The unit lists the hardening it has (`systemd-analyze --user security` rates it 3.0, OK) and what it leaves out
  because bubblewrap would fail. It runs at low priority (`Nice=10`, `CPUWeight=20`, `MemoryMax=2G`). On a stop or
  timeout, `release.py` alone gets `SIGTERM` first, so it ends the step and records the run.
- Remove it: `systemctl --user disable --now evolvetech-certificates.timer`, then delete the three files from
  `~/.config/systemd/user` and run `systemctl --user daemon-reload`.

If GitHub Actions runs again, keep one of the two daily renewals: disable the timer, or the workflow's schedule.

## One-time setup

1. Tokens, in a regular file (not a link) only you can read; the tool refuses it otherwise:

   ```sh
   umask 077
   $EDITOR ~/.config/evolvetech/release.json
   ```

   ```json
   {"NETLIFY_AUTH_TOKEN": "...", "BUNNY_API_KEY": "...", "ACME_EMAIL": "...", "AWS_PROFILE": "..."}
   ```

   - Netlify: a new personal access token (User settings, Applications) with an expiration date. Netlify tokens
     cannot be limited to one site.
   - Bunny: a scoped API key limited to this site's pull zone and storage zone, with an expiry date, if the
     deploy's calls work with it (a `--dry-run` exercises the read calls); otherwise the account API key.
   - `ACME_EMAIL`: the address of the Let's Encrypt account (the repository secret of the same name); only the
     certificates job uses it.
   - AWS: `evolvetech-release`, the profile of an IAM user of that name that may do only what the steps need.
     Never the account's root user: root can do anything in the account, close it included, and no policy can
     limit it, while the steps that get AWS run code from elsewhere (Lego, the AWS CLI, npm packages), every
     day, with no one watching. The tool asks who the profile is before any step gets AWS
     (`aws sts get-caller-identity`, outside the sandbox) and stops if it is root, however it signs in.
     Create the user yourself, signed in as an administrator (in bash):

     ```sh
     aws iam create-user --user-name evolvetech-release
     aws iam put-user-policy --user-name evolvetech-release --policy-name evolvetech-release \
       --policy-document file://docs/aws-iam-evolvetech-release.json
     aws iam create-access-key --user-name evolvetech-release \
       --query 'AccessKey.[AccessKeyId,SecretAccessKey]' --output text |
       { read -r id secret
         aws configure set aws_access_key_id "$id" --profile evolvetech-release
         aws configure set aws_secret_access_key "$secret" --profile evolvetech-release; }
     aws configure set region us-east-1 --profile evolvetech-release
     ```

     and set `"AWS_PROFILE": "evolvetech-release"` in `release.json`. `docs/aws-iam-evolvetech-release.json` is
     made from `hosting.json` (`aws_user_policy` in `tools/release.py`; a test keeps the two equal): it allows
     reading and writing the ACME state object, upserting and deleting the `_acme-challenge` TXT records of www,
     the bare domain and every app host in `hosting.json` (whatever its stage, so moving a host past `off` needs
     no IAM change) in the Route 53 zone and nothing else there, updating the monitor function's code, and asking
     STS for the two steps' sessions. Those keys never reach a step: for each step the tool asks STS for a session
     (`GetFederationToken`) that lasts as long as the job may (15 minutes at least) and allows only that step's
     part of the policy (for the renewal, only the app hosts past `off`), and the step gets that session.
     - Run by hand from a terminal, a profile that signs in with a session (IAM Identity Center, a role, not
       root) is passed on as it is, so the step may do what the profile may; the tool says so. Unattended (the
       timer, or no terminal) it is refused.

   Instead of the file, the tool also accepts `NETLIFY_AUTH_TOKEN`, `BUNNY_API_KEY` and `ACME_EMAIL` from the
   environment of a launcher that injects them; it never passes its own environment on to a step.
2. Linux 6.12 or later (for Landlock ABI 6), bubblewrap (`sudo apt install bubblewrap`), Node 22 (the version the
   workflows use), Python 3, git and the AWS CLI.
3. The backup: the Storage Box over ssh, `HOST:PATH`, in a folder made once. The tool refuses anything else,
   above all a folder on this machine such as the Storage Box's sshfs mount: rsync would follow links planted
   in it here, on this machine, so whoever can write the box could steer a copy into this machine's files. Over
   ssh, links resolve on the box. So it also refuses ssh to this machine itself (a host that `ssh -G` resolves to
   `localhost`, this machine's name, a loopback address, or a name that resolves to an address of this machine),
   a host that does not resolve, and a user or host that rsync could read as an option (only letters, digits,
   `.`, `_` and `-`, not first). An ssh alias keeps the details in one place; add it to
   `~/.ssh/config`, with
   your Storage Box's user and host (Hetzner's Storage Box takes ssh and rsync on port 23):

   ```
   Host storagebox
     HostName uNNNNNN.your-storagebox.de
     User uNNNNNN
     Port 23
     IdentityFile ~/.ssh/YOUR_STORAGE_BOX_KEY
     IdentitiesOnly yes
   ```

   Then check it, and point the tool at it. The local authority itself needs no setup; the first command makes
   it. If you set up the earlier `storagebox` git remote, remove it.

   ```sh
   ssh storagebox mkdir -p evolvetech-release
   git config release.backup storagebox:evolvetech-release
   git remote remove storagebox 2>/dev/null; git config --unset-all release.mirror
   python3 -I tools/release.py sync
   ```

4. Optional, a public mirror with its own deploy key (write access to that one repository only):

   ```sh
   git remote add codeberg git@codeberg.org:OWNER/evolvetech-site.git
   git config --add release.public codeberg
   git config remote.codeberg.releaseKey ~/.ssh/codeberg_evolvetech_site
   ```

## Restoring the local authority from the backup

Only if this machine's copy is lost (a new laptop, a wiped disk) while GitHub is down; otherwise the next sync
refills it from GitHub. Run it by hand, with the newest copy:

```sh
ssh storagebox ls evolvetech-release                       # pick the newest dated folder
python3 -I tools/release.py restore storagebox:evolvetech-release/NEWEST
```

`restore` copies the backup down into a new private folder and checks that copy, never the box: it refuses
anything beyond a plain bare repository (a `.git` or other extra entry, hooks, alternates, grafts, a config
with more than `git init --bare` writes, a link or other special file), then runs `git fsck --strict` with
`--git-dir`, and only then moves it into place. Anything refused stays in the state folder for a look. It prints
`main` and the release refs: compare `main` with the commit you last released (`deploy` printed it), since a
backup can be changed by whoever can write the box. Then use `--remote local`.

## Rolling back

`deploy` prints `python3 -I tools/release.py deploy PREVIOUS_SHA --rollback`, which deploys the last good commit
again through the same steps. A commit from before `tools/release.py` existed cannot be deployed by the tool; roll
back to it by hand as the README's "Rolling back a deploy" describes. For Netlify alone, publishing the earlier
deploy in the Netlify dashboard (its ID is printed too) is instant; the next deploy replaces it. The rest of
"Rolling back a deploy" in the README applies unchanged.
