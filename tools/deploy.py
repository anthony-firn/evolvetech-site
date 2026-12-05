"""Publish the same public files to independent Netlify and Bunny storage copies."""
from concurrent.futures import ThreadPoolExecutor
import json
import mimetypes
import os
import subprocess
from urllib.parse import quote
from hosting import CONFIG as C, ROOT, bunny, request
from jobs_csp import jobs_policy, make_rule
from hosting_csp import hosting_rules, wallet_setup_rule
from llm_csp import llm_rule, preview_rules
from case_law_csp import case_law_rule
from health_csp import health_rule
from take_home_csp import take_home_rule
from offer_compare_csp import offer_compare_rule
from header_parity import parity_rules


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
    zone = bunny("GET", f"/storagezone/{C['bunny_storage_zone']}")
    files = [p for p in (ROOT / "public").rglob("*") if p.is_file() and not p.name.startswith("_")]
    def upload(path):
        relative = path.relative_to(ROOT / "public").as_posix()
        request("PUT", f"https://{C['bunny_storage_region']}.storage.bunnycdn.com/{zone['Name']}/{quote(relative)}",
                path.read_bytes(), {"AccessKey": zone["Password"],
                "Content-Type": mimetypes.guess_type(relative)[0] or "application/octet-stream"})
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(upload, files))
    bunny("POST", f"/pullzone/{C['bunny_pull_zone']}/purgeCache")
    print(f"Bunny: published {len(files)} files and purged cache.")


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
    subprocess.run(["python3", str(ROOT / "tools/check_site.py")], check=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(deploy_bunny), pool.submit(deploy_netlify)]
        for result in results:
            result.result()
