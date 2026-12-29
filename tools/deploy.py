"""Publish the same public files to independent Netlify and Bunny storage copies."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import mimetypes
import os
import re
import subprocess
from urllib.parse import quote
from urllib.request import Request, urlopen
from hosting import BUNNY_MAX_PATTERNS, BUNNY_MAX_RULES, BUNNY_MAX_TRIGGERS, CONFIG as C, ROOT, bunny, request
from jobs_csp import jobs_policy, make_rule
from hosting_csp import hosting_rules, wallet_setup_rule
from llm_csp import llm_rule, preview_rules
from case_law_csp import case_law_rule
from health_csp import health_rule
from drive_csp import drive_rule
from take_home_csp import take_home_rule
from offer_compare_csp import offer_compare_rule
from splatweave_csp import maker_rule, runtime_cors_rule, splatweave_rule
from header_parity import RULE_PREFIX as MIRROR_PREFIX, header_problems, parity_rules
import app_hosts

PUBLIC = ROOT / "public"
# Path prefixes the Bunny prune never removes (end folders with /). Nothing in this repository puts files on Bunny
# outside public/; Bunny's own error-page folder is kept in case a custom error page is added in its dashboard.
BUNNY_KEEP = ("bunnycdn_errors/",)
# Without --allow-large-prune, a prune that would remove more files than this, or this percentage of the zone, stops.
PRUNE_LIMIT, PRUNE_PERCENT = 25, 5
# Before deleting, a real prune saves the list here, and the files themselves (fetched from the CDN, so no storage
# key is needed) when they total at most PRUNE_COPY_BYTES. The workflow uploads the folder as an artifact.
PRUNE_SAVE, PRUNE_COPY_BYTES = ROOT / "bunny-prune", 20_000_000


def one(build):
    return lambda zone, headers: [build(zone, headers)]


# Each builder derives Bunny edge rules from public/_headers, which Bunny does not read. plan_bunny gives each the
# rules the builders before it create, so a new rule gets its own order index.
BUNNY_RULES = [
    (lambda zone, headers: [make_rule(zone, jobs_policy(headers))], "Evolve Jobs' scoped browser/WASM CSP"),
    (hosting_rules, "scoped Evolve Hosting CSP and public metadata CORS"),
    (one(wallet_setup_rule), "the wallet setup guide’s scoped read-only status policy"),
    (one(llm_rule), "Evolve LLM's WebGPU and Hugging Face download policy"),
    (preview_rules, "Evolve LLM's isolated HTML preview policy"),
    (one(case_law_rule), "Open Case Law's scoped public search policy"),
    (one(health_rule), "Evolve Health's scoped encrypted-records policy"),
    (one(drive_rule), "Evolve Drive's scoped encrypted-drive policy"),
    (one(take_home_rule), "Take-home check's scoped GitHub-read policy"),
    (one(offer_compare_rule), "the Offer comparator's same-origin policy"),
    (one(splatweave_rule), "Splatweave's scoped tools policy"),
    (one(maker_rule), "the Splatweave maker's runtime, model-download and pairing policy"),
    (one(runtime_cors_rule), "CORS for the Splatweave maker's runtime, which only Bunny serves"),
    (parity_rules, "HSTS, Referrer-Policy and Cache-Control to match _headers"),
    # Writes nothing while every app host in hosting.json is off.
    (app_hosts.bunny_rules, "the app hosts' routing (each Evolve app only on its own subdomain)"),
]
# Bunny refuses a pull zone's 51st edge rule (Dec 22: the deploy of 7f35913 stopped half-way when the app hosts' rules
# came on top of 49). A deploy stops before any write if the zone would end up with more than BUNNY_MAX_RULES minus
# RULE_HEADROOM rules: 5 stay free for a rule added by hand in the dashboard. tools/test_base_rules_first.py checks
# every stage of every app host against the same budget, so a stage change cannot reach the limit either.
RULE_HEADROOM = 5
RULE_BUDGET = BUNNY_MAX_RULES - RULE_HEADROOM
# The rules the deploy makes and may delete once nothing makes them any more: the _headers mirror rules and the app
# hosts' rules. Every other rule (the base rules, the scoped CSP rules, anything added by hand) is never deleted.
OURS = re.compile(re.escape(MIRROR_PREFIX) + r"[A-Za-z-]+( for |: )|" + re.escape(app_hosts.RULE_PREFIX)
                  + r"[a-z0-9-]+\." + re.escape(app_hosts.ZONE) + ": ")


# The base rules from the pull zone's setup (header_parity.MANUAL, plus the redirect and .mjs rules). Bunny applies
# edge rules in OrderIndex order and a later rule's header wins, so these generic rules must come first or they
# override every scoped rule that sets the same header (Dec 10: they sat after the scoped rules and Bunny served
# the generic CSP). Same order as in the zone, so a healthy zone needs no writes.
BASE_RULES = ["Canonical www redirect", "Security: Content-Security-Policy", "Serve JavaScript modules (.mjs) as JavaScript",
              "Security: Content-Security-Policy for Fairground", "Security: Content-Security-Policy for browser demos",
              "Security: X-Content-Type-Options", "Security: Referrer-Policy", "Security: X-Frame-Options"]


def out_of_place(rules):
    """Descriptions of the base rules that do not come strictly before every other rule (a tie counts as wrong)."""
    others = [rule.get("OrderIndex", 0) for rule in rules if rule.get("Description") not in BASE_RULES]
    return [rule.get("Description") for rule in rules
            if rule.get("Description") in BASE_RULES and others and rule.get("OrderIndex", 0) >= min(others)]


def base_rules_first(zone):
    """The rules to rewrite so BASE_RULES come before every other rule, keeping the relative order of each group.
    Indexes start at 1: Bunny treats OrderIndex 0 as "append". Empty when the order is already right; raises if a
    base rule is missing, since the scoped rules would then be undefined against it."""
    rules = sorted(zone.get("EdgeRules", []), key=lambda rule: rule.get("OrderIndex", 0))
    missing_base = [name for name in BASE_RULES if not any(rule.get("Description") == name for rule in rules)]
    if missing_base:
        raise RuntimeError(f"Bunny base edge rule(s) missing: {missing_base}. Not changing rule order.")
    if not out_of_place(rules):
        return []
    base = [rule for name in BASE_RULES for rule in rules if rule.get("Description") == name]
    ordered = base + [rule for rule in rules if rule not in base]
    return [{**rule, "OrderIndex": position} for position, rule in enumerate(ordered, 1) if rule.get("OrderIndex") != position]


def order_base_rules():
    """Puts the base rules first, then fails loudly if Bunny's own read-back does not show it. Writes the highest
    index first, so a rule that moves down never lets a broader rule briefly override a scoped one."""
    zone_path = f"/pullzone/{C['bunny_pull_zone']}"
    for rule in sorted(base_rules_first(bunny("GET", zone_path)), key=lambda rule: -rule["OrderIndex"]):
        bunny("POST", zone_path + "/edgerules/addOrUpdate", rule)
    wrong = out_of_place(bunny("GET", zone_path).get("EdgeRules", []))
    if wrong:
        raise SystemExit(f"Bunny: these base edge rules are not before every scoped rule: {wrong}. The whole Bunny "
                         "deploy stopped here (Netlify is unaffected); rerun the deploy to fix the order.")


def plan_bunny(zone, headers):
    """What the deploy will write, worked out before it writes anything: ([(configured, rules)] in BUNNY_RULES order,
    the rules of ours on the zone that no builder made (to delete), and why it must not: a broken Bunny limit, or a
    page that would get other headers than _headers gives it). Each builder sees the rules the ones before it would
    create, so a new rule gets its own order index, as when the zone was re-read after each builder's writes."""
    working = copy.deepcopy(zone)
    working.setdefault("EdgeRules", [])
    planned = []
    for build, configured in BUNNY_RULES:
        rules = list(build(copy.deepcopy(working), headers))
        working["EdgeRules"] += [{**rule, "Guid": f"planned-{len(working['EdgeRules'])}-{index}"}
                                 for index, rule in enumerate(rules) if "Guid" not in rule]
        planned.append((configured, rules))
    wanted = [rule for _, rules in planned for rule in rules]
    kept = {rule["Guid"] for rule in wanted if "Guid" in rule}
    # By identity, so a second rule with a wanted description (left by an interrupted deploy) goes too.
    deletes = [rule for rule in zone.get("EdgeRules", []) if OURS.match(rule.get("Description") or "")
               and rule.get("Guid") not in kept]
    gone = kept | {rule.get("Guid") for rule in deletes}
    final = [rule for rule in zone.get("EdgeRules", []) if rule.get("Guid") not in gone] + wanted
    return planned, deletes, limit_problems(zone, wanted, deletes) + header_problems(
        [rule for rule in final if rule.get("Description") not in BASE_RULES], headers)


def limit_problems(zone, wanted, deletes):
    """Why Bunny would refuse the planned rules, or the zone would end up with too few free: [] when it would not."""
    problems = []
    names = [rule.get("Description") for rule in wanted]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        problems.append(f"two planned rules share a description: {twice}")
    total = len(zone.get("EdgeRules", [])) - len(deletes) + sum("Guid" not in rule for rule in wanted)
    if total > RULE_BUDGET:
        problems.append(f"the zone would hold {total} edge rules, more than {RULE_BUDGET} (Bunny's limit is "
                        f"{BUNNY_MAX_RULES}; {RULE_HEADROOM} are kept free): share rules (header_parity.groups) or "
                        "delete unused ones in the dashboard")
    for rule in wanted:
        triggers = rule.get("Triggers") or []
        if len(triggers) > BUNNY_MAX_TRIGGERS:
            problems.append(f"{rule.get('Description')!r} has {len(triggers)} triggers (at most {BUNNY_MAX_TRIGGERS})")
        problems += [f"{rule.get('Description')!r} has a trigger with {len(trigger.get('PatternMatches') or [])} "
                     f"patterns (at most {BUNNY_MAX_PATTERNS})" for trigger in triggers
                     if len(trigger.get("PatternMatches") or []) > BUNNY_MAX_PATTERNS]
    return problems


def deploy_bunny():
    headers = (ROOT / "public/_headers").read_text()
    zone_path = f"/pullzone/{C['bunny_pull_zone']}"
    zone = bunny("GET", zone_path)
    base_rules_first(zone)  # stops here, before any write, if a base rule is missing
    planned, deletes, problems = plan_bunny(zone, headers)
    if problems:
        shown = problems[:12] + [f"and {len(problems) - 12} more"] * (len(problems) > 12)
        raise SystemExit("Bunny: nothing was changed: the planned edge rules would break Bunny's limits or serve other "
                         "headers than _headers:\n  " + "\n  ".join(shown))
    # Deletes first, so the zone never holds more rules than it will at the end. A deleted mirror rule's header falls
    # back to the base rule's until the rule replacing it is added, right after the deletes.
    for rule in deletes:
        bunny("DELETE", f"{zone_path}/edgerules/{rule['Guid']}")
        print(f"Bunny: deleted the edge rule {rule['Description']!r}, which this deploy no longer makes.")
    order_base_rules()
    zone = bunny("GET", zone_path)
    planned, deletes, problems = plan_bunny(zone, headers)  # from the zone as it is now, with the indexes Bunny holds
    if problems or deletes:
        raise SystemExit("Bunny: the edge rules changed while deploying (" + "; ".join(
            problems + [f"{rule['Description']!r} is back" for rule in deletes]) + "). Deploy again.")
    # New rules first, right after the deletes, so a shared rule replacing deleted ones is there again within seconds,
    # then the updates. Every rule carries its planned order index (new ones in BUNNY_RULES order, after every rule
    # already there), so the order on the zone, a shared rule after its site-wide one included, is the plan's.
    wanted = [rule for _, rules in planned for rule in rules]
    for rule in [rule for rule in wanted if "Guid" not in rule] + [rule for rule in wanted if "Guid" in rule]:
        bunny("POST", f"{zone_path}/edgerules/addOrUpdate", rule)
    for configured, _ in planned:
        print(f"Bunny: configured {configured}.")
    added = sum("Guid" not in rule for rule in wanted)
    print(f"Bunny: {len(zone.get('EdgeRules', [])) + added} edge rules on the zone (at most {RULE_BUDGET} of Bunny's "
          f"{BUNNY_MAX_RULES}).")
    order_base_rules()
    files = upload_bunny(bunny("GET", f"/storagezone/{C['bunny_storage_zone']}"))
    bunny("POST", f"/pullzone/{C['bunny_pull_zone']}/purgeCache")
    print(f"Bunny: published {len(files)} files and purged cache.")


def bunny_sources(public=PUBLIC):
    """{path: file} of what Bunny receives: public/ (names starting with _, Netlify's _headers and _redirects, are
    skipped) and the bunny-only/ folder beside it. bunny-only/ holds large page files that only Bunny serves, so
    Netlify's free plan never carries their traffic; pages fetch them from the Bunny host (bunny_target)."""
    sources = {}
    for root in (public, public.parent / "bunny-only"):
        if root.is_dir():
            sources.update({p.relative_to(root).as_posix(): p for p in root.rglob("*") if p.is_file() and not p.name.startswith("_")})
    return sources


def public_files(public=PUBLIC):
    """{path: size} of the files Bunny receives (see bunny_sources)."""
    return {path: file.stat().st_size for path, file in bunny_sources(public).items()}


def storage(zone, method, path, data=None, headers=None):
    """One Bunny Storage call. path is relative to the zone root; ending it with / lists that folder."""
    return request(method, f"https://{C['bunny_storage_region']}.storage.bunnycdn.com/{zone['Name']}/{quote(path)}",
                   data, {"AccessKey": zone["Password"], **(headers or {})})


def upload_bunny(zone, public=PUBLIC):
    files = bunny_sources(public)
    def upload(relative):
        storage(zone, "PUT", relative, files[relative].read_bytes(),
                {"Content-Type": "text/plain; charset=utf-8" if relative.endswith(".txt") else mimetypes.guess_type(relative)[0] or "application/octet-stream"})
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(upload, files))
    return files


def unsafe(path):
    """True for a path that is empty, ends in /, or has an empty, "." or ".." part: Bunny deletes a folder recursively."""
    return any(part in ("", ".", "..") for part in path.split("/"))


def list_bunny(zone):
    """{path: size} of every file in the storage zone, one listing call per folder. Stops on any entry whose name or
    folder is not what was asked for, since a wrong name could turn a file delete into a folder delete."""
    files, folders = {}, [""]
    with ThreadPoolExecutor(max_workers=4) as pool:
        while folders:
            listings = pool.map(lambda folder: storage(zone, "GET", folder, headers={"Accept": "application/json"}),
                                folders)
            found = []
            for folder, entries in zip(folders, listings):
                for entry in entries:
                    name = entry["ObjectName"]
                    if "/" in name or unsafe(name) or entry["Path"] != f"/{zone['Name']}/{folder}":
                        raise SystemExit(f"Bunny prune: unexpected entry {name!r} (Path {entry['Path']!r}) listing "
                                         f"/{folder}. Nothing was removed.")
                    if entry["IsDirectory"]:
                        found.append(folder + name + "/")
                    else:
                        files[folder + name] = entry["Length"]
            folders = found
    return files


def missing(expected, listed):
    """public/ files that Bunny lacks or holds at a different size."""
    return sorted(path for path, size in expected.items() if listed.get(path) != size)


def save_copies(stale, listed, folder):
    """Writes the list of files about to be removed and, if small enough, copies fetched from the CDN."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "removed.txt").write_text("".join(f"/{path}\n" for path in stale))
    if sum(listed[path] for path in stale) > PRUNE_COPY_BYTES:
        print(f"Bunny prune: the files total more than {PRUNE_COPY_BYTES // 1_000_000} MB; saved the list only.")
        return
    for path in stale:
        cdn_copy = Request(f"https://{C['bunny_target']}/{quote(path)}", headers={"User-Agent": "evolvetech-monitor"})
        with urlopen(cdn_copy, timeout=60) as response:
            body = response.read()
        if len(body) != listed[path]:
            raise SystemExit(f"Bunny prune: the CDN copy of /{path} is {len(body)} bytes but Bunny lists "
                             f"{listed[path]}, so it is not a usable copy. Nothing was removed.")
        (folder / "files" / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / "files" / path).write_bytes(body)


def prune_bunny(dry_run=False, allow_count=None, public=PUBLIC, save=PRUNE_SAVE):
    """Removes Bunny files that are not in public/, so Bunny serves what Netlify's whole-site deploy serves. Run it
    after the upload and delivery checks; it stops if Bunny lacks any public/ file or holds a different size of one.
    allow_count lets it remove more than the cap, but only exactly that many files."""
    # tools/release.py deploy sets EVOLVETECH_RELEASE to the full SHA, after checking that it is on main.
    released = re.fullmatch(r"[0-9a-f]{40}", os.environ.get("EVOLVETECH_RELEASE", ""))
    if not released and (os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("GITHUB_REF") != "refs/heads/main"):
        raise SystemExit("Bunny prune runs only in GitHub Actions on main or in tools/release.py deploy, right after "
                         "public/ was deployed.")
    zone = bunny("GET", f"/storagezone/{C['bunny_storage_zone']}")
    expected, listed = public_files(public), list_bunny(zone)
    unfinished = missing(expected, listed)
    if unfinished:
        raise SystemExit(f"Bunny prune: {len(unfinished)} public/ files are missing on Bunny or differ in size "
                         f"(first: /{unfinished[0]}), so the upload did not finish. Nothing was removed.")
    custom_404 = (zone.get("Custom404FilePath") or "").lstrip("/")
    keep = BUNNY_KEEP + ((custom_404,) if custom_404 else ())
    extra = sorted(set(listed) - set(expected))
    stale = [path for path in extra if not path.startswith(keep)]
    print(f"Bunny prune{' (dry run)' if dry_run else ''}: {len(listed)} files on Bunny, {len(expected)} in public/, "
          f"{len(stale)} to remove, {len(extra) - len(stale)} kept as protected.")
    for path in stale:
        print("  /" + path)
    limit = min(PRUNE_LIMIT, len(listed) * PRUNE_PERCENT // 100)
    problem = None
    if allow_count is not None and allow_count != len(stale):
        problem = f"--allow-large-prune expected {allow_count} files, but there are {len(stale)}."
    elif allow_count is None and len(stale) > limit:
        problem = (f"{len(stale)} files is more than {limit} ({PRUNE_LIMIT} at most, and at most {PRUNE_PERCENT}% "
                   f"of the zone). Check the list above, then rerun with --allow-large-prune {len(stale)}.")
    if problem and not dry_run:
        raise SystemExit("Bunny prune refused, nothing was removed: " + problem)
    if problem:
        print("A real prune would stop here: " + problem)
    if dry_run or not stale:
        return stale
    if any(unsafe(path) for path in stale):  # Never a folder delete, whatever the listing returned.
        raise SystemExit("Bunny prune refused, nothing was removed: a path to remove names a folder.")
    save_copies(stale, listed, save)
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda path: storage(zone, "DELETE", path), stale))
    finally:
        bunny("POST", f"/pullzone/{C['bunny_pull_zone']}/purgeCache")
    lost = missing(expected, list_bunny(zone))
    if lost:
        raise SystemExit(f"Bunny prune: after removing files, {len(lost)} public/ files are missing on Bunny "
                         f"(first: /{lost[0]}). Re-run the deploy to upload them again.")
    print(f"Bunny: removed {len(stale)} files, purged cache, and checked that every public/ file is still there.")
    return stale


# The Netlify CLI and its whole dependency tree (about a thousand npm packages) are pinned with hashes in
# tools/netlify-cli/package-lock.json and installed there with npm ci --ignore-scripts. The CLI process gets only these
# variables, so npm code never sees the Bunny key, AWS credentials or GitHub's OIDC token request variables, even in a
# manual run with all of them exported.
NETLIFY_CLI = ROOT / "tools/netlify-cli/node_modules/.bin/netlify"
NETLIFY_ENV = ("PATH", "HOME", "CI", "NETLIFY_AUTH_TOKEN")


def netlify_env(environ=None):
    environ = os.environ if environ is None else environ
    return {name: environ[name] for name in NETLIFY_ENV if name in environ}


def deploy_netlify():
    """Deploys public/ and the edge functions in netlify/edge-functions with the Netlify CLI, which bundles them."""
    if not NETLIFY_CLI.is_file():
        raise SystemExit("Netlify CLI missing: run npm ci --ignore-scripts in the repository root and in tools/netlify-cli.")
    result = subprocess.run(
        [str(NETLIFY_CLI), "deploy", "--prod", "--dir", "public", "--site", C["netlify_site"],
         "--message", (os.environ.get("GITHUB_SHA") or os.environ.get("EVOLVETECH_RELEASE") or "local")[:12],
         "--json"],
        cwd=ROOT, env=netlify_env(), capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        raise RuntimeError("Netlify deploy failed:\n" + (result.stderr or result.stdout)[-3000:])
    deploy = json.loads(result.stdout[result.stdout.index("{"):])
    print("Netlify: production deploy ready:", deploy.get("deploy_id"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prune-bunny", choices=["dry-run", "on"],
                        help="instead of deploying, list (dry-run) or remove (on) Bunny files that are not in public/")
    parser.add_argument("--allow-large-prune", type=int, metavar="COUNT",
                        help=f"with --prune-bunny: allow more than {PRUNE_LIMIT} files or {PRUNE_PERCENT}%% of the zone, "
                             "if exactly COUNT files are to be removed")
    parser.add_argument("--only", choices=["bunny", "netlify"],
                        help="deploy to one provider; the workflow runs each in its own job that holds only that key")
    args = parser.parse_args()
    if args.prune_bunny:
        if args.only:
            parser.error("--only does not apply with --prune-bunny")
        prune_bunny(args.prune_bunny == "dry-run", args.allow_large_prune)
        raise SystemExit
    if args.allow_large_prune is not None:
        parser.error("--allow-large-prune only applies with --prune-bunny")
    subprocess.run(["python3", str(ROOT / "tools/check_site.py")], check=True)
    targets = {"bunny": deploy_bunny, "netlify": deploy_netlify}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(deploy) for name, deploy in targets.items() if args.only in (None, name)]
        for result in results:
            result.result()
