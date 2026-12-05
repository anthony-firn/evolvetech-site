"""Publish the same public files to independent Netlify and Bunny storage copies."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import mimetypes
import os
import subprocess
from urllib.parse import quote
from urllib.request import Request, urlopen
from hosting import CONFIG as C, ROOT, bunny, request
from jobs_csp import jobs_policy, make_rule
from hosting_csp import hosting_rules, wallet_setup_rule
from llm_csp import llm_rule, preview_rules
from case_law_csp import case_law_rule
from health_csp import health_rule
from take_home_csp import take_home_rule
from offer_compare_csp import offer_compare_rule
from header_parity import parity_rules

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


# Each builder derives Bunny edge rules from public/_headers, which Bunny does not read. The zone is re-read
# before each, so a rule created by an earlier builder gets its own order index.
BUNNY_RULES = [
    (lambda zone, headers: [make_rule(zone, jobs_policy(headers))], "Evolve Jobs' scoped browser/WASM CSP"),
    (hosting_rules, "scoped Evolve Hosting CSP and public metadata CORS"),
    (one(wallet_setup_rule), "the wallet setup guide’s scoped read-only status policy"),
    (one(llm_rule), "Evolve LLM's WebGPU and Hugging Face download policy"),
    (preview_rules, "Evolve LLM's isolated HTML preview policy"),
    (one(case_law_rule), "Open Case Law's scoped public search policy"),
    (one(health_rule), "Evolve Health's scoped encrypted-records policy"),
    (one(take_home_rule), "Take-home check's scoped GitHub-read policy"),
    (one(offer_compare_rule), "the Offer comparator's same-origin policy"),
    (parity_rules, "HSTS, Referrer-Policy and Cache-Control to match _headers"),
]


def deploy_bunny():
    headers = (ROOT / "public/_headers").read_text()
    for build, configured in BUNNY_RULES:
        zone_config = bunny("GET", f"/pullzone/{C['bunny_pull_zone']}")
        for rule in build(zone_config, headers):
            bunny("POST", f"/pullzone/{C['bunny_pull_zone']}/edgerules/addOrUpdate", rule)
        print(f"Bunny: configured {configured}.")
    files = upload_bunny(bunny("GET", f"/storagezone/{C['bunny_storage_zone']}"))
    bunny("POST", f"/pullzone/{C['bunny_pull_zone']}/purgeCache")
    print(f"Bunny: published {len(files)} files and purged cache.")


def public_files(public=PUBLIC):
    """{path: size} of the files Bunny receives. Names starting with _ (Netlify's _headers, _redirects) are skipped."""
    return {p.relative_to(public).as_posix(): p.stat().st_size
            for p in public.rglob("*") if p.is_file() and not p.name.startswith("_")}


def storage(zone, method, path, data=None, headers=None):
    """One Bunny Storage call. path is relative to the zone root; ending it with / lists that folder."""
    return request(method, f"https://{C['bunny_storage_region']}.storage.bunnycdn.com/{zone['Name']}/{quote(path)}",
                   data, {"AccessKey": zone["Password"], **(headers or {})})


def upload_bunny(zone, public=PUBLIC):
    files = public_files(public)
    def upload(relative):
        storage(zone, "PUT", relative, (public / relative).read_bytes(),
                {"Content-Type": mimetypes.guess_type(relative)[0] or "application/octet-stream"})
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
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise SystemExit("Bunny prune runs only in GitHub Actions on main, right after public/ was deployed.")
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


def deploy_netlify():
    """Deploys public/ and the edge functions in netlify/edge-functions with the Netlify CLI, which bundles them."""
    result = subprocess.run(
        ["npx", "--yes", "netlify-cli@27.14.1", "deploy", "--prod", "--dir", "public", "--site", C["netlify_site"],
         "--message", os.environ.get("GITHUB_SHA", "local")[:12], "--json"],
        cwd=ROOT, capture_output=True, text=True, timeout=600)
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
    args = parser.parse_args()
    if args.prune_bunny:
        prune_bunny(args.prune_bunny == "dry-run", args.allow_large_prune)
        raise SystemExit
    if args.allow_large_prune is not None:
        parser.error("--allow-large-prune only applies with --prune-bunny")
    subprocess.run(["python3", str(ROOT / "tools/check_site.py")], check=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(deploy_bunny), pool.submit(deploy_netlify)]
        for result in results:
            result.result()
