"""Evolve apps on their own subdomains, so that each app is its own browser origin (storage, keys, scripts).

hosting.json's "app_hosts" lists them. Each entry names the host, the app, where its files are (`path`, kept the same
on the new host, so neither the app nor its service worker changes), its kind ("static": files in public/, mirrored on
Bunny; "function": a Netlify function, Netlify only), paths under it that www may send straight to the host once it
is live (`direct`, for pages that keep no browser data), and its stage:

  off    No routing rule, no Bunny routing rule, no certificate name. (The data-move pages and their header rules are
         published on www at every stage; while the host is off they only say the app has not moved.)
  ready  The host serves its app and nothing else (after the owner's DNS, Netlify alias and Bunny hostname steps),
         and the certificate covers it. The data-move page works when opened by hand; www is unchanged.
  live   www sends the app's old addresses to the host: a static app's entry page through the data-move page on
         www (/move/<app>/), which offers to move data kept in this browser first; the inbox in
         netlify/functions/mail.mjs. The inbound mail webhook keeps working on www.

Going back: live to ready gives www its old behaviour and keeps the host working. Set a host to off only after its
DNS records, Netlify alias and Bunny hostname are gone: an off host has no rules, so it would serve the whole site.

Each host answers only its own app's paths; any other path is sent to the same path on www, so another app's code
never runs on its origin. Netlify runs functions before _redirects, so netlify/lib/host-gate.mjs keeps the
functions off the other app hosts.

After editing the list run `python3 tools/app_hosts.py --write`: it regenerates the app-host block of
public/_redirects, netlify/lib/app-hosts.mjs and public/move/lib/config.mjs. tools/test_app_hosts.py fails when one
is stale.
"""
import argparse
import json
import re
from xml.etree import ElementTree
from hosting import CONFIG, ROOT, chunks

SITE = "https://" + CONFIG["hostname"]
ZONE = CONFIG["hostname"].split(".", 1)[1]
STAGES = ("off", "ready", "live")
KINDS = ("static", "function")
# Site files an app page loads from the site root: the stylesheet of the app bar that build_legal.py adds.
SHARED = ("/assets/v2/legal.css",)
MOVE_LIB = "/move/lib/"
REDIRECTS = ROOT / "public/_redirects"
BEGIN = "# App hosts: generated from hosting.json by tools/app_hosts.py --write. Edit hosting.json, not these lines."
END = "# End of app hosts."
JS_OUTPUTS = (ROOT / "netlify/lib/app-hosts.mjs", ROOT / "public/move/lib/config.mjs")
# Bunny edge-rule enums (api.bunny.net, AddOrUpdate edge rule).
REDIRECT, URL_TRIGGER, MATCH_ANY, MATCH_ALL, MATCH_NONE = 1, 0, 0, 1, 2
# Descriptions of the Bunny rules made here start with this; tools/deploy.py deletes such a rule once it is not wanted.
RULE_PREFIX = "App host "


def hosts(config=CONFIG):
    """The validated "app_hosts" list."""
    entries = config.get("app_hosts", [])
    for entry in entries:
        problems = entry_problems(entry)
        if problems:
            raise ValueError(f"hosting.json app_hosts {entry.get('host')!r}: " + "; ".join(problems))
    if len({e["host"] for e in entries}) != len(entries) or len({e["app"] for e in entries}) != len(entries):
        raise ValueError("hosting.json app_hosts: each host and each app may appear once")
    return entries


def entry_problems(entry):
    problems = []
    host, path, app = entry.get("host", ""), entry.get("path", ""), entry.get("app", "")
    if not re.fullmatch(r"[a-z0-9-]+\." + re.escape(ZONE), host) or host == CONFIG["hostname"]:
        problems.append(f"host must be a subdomain of {ZONE} other than {CONFIG['hostname']}")
    if not re.fullmatch(r"[a-z0-9-]+", app):
        problems.append("app must be a short lowercase name")
    if entry.get("stage") not in STAGES:
        problems.append(f"stage must be one of {STAGES}")
    if entry.get("kind") not in KINDS:
        problems.append(f"kind must be one of {KINDS}")
    if entry.get("kind") == "static" and path != f"/play/{app}/":
        problems.append(f"a static app's path is its folder, /play/{app}/")
    if not re.fullmatch(r"/([a-z0-9-]+/)+", path):
        problems.append("path must be a folder such as /play/name/")
    if any(not re.fullmatch(r"([a-z0-9-]+/)+", sub) for sub in entry.get("direct", [])):
        problems.append("direct lists sub-folders such as share/")
    if set(entry) - {"host", "app", "kind", "path", "stage", "direct"}:
        problems.append(f"unknown keys {sorted(set(entry) - {'host', 'app', 'kind', 'path', 'stage', 'direct'})}")
    return problems


def served(entry):
    """The paths an app host answers itself; everything else goes to www. A trailing * is a prefix."""
    if entry["kind"] == "function":
        return [entry["path"] + "*"]
    return [entry["path"] + "*", f"/move/{entry['app']}/*", MOVE_LIB + "*", *SHARED]


def redirect_lines(entries):
    """The app-host block of public/_redirects. Every rule names its host, so www only changes once a host is live."""
    lines = []
    for entry in entries:
        if entry["stage"] == "off":
            continue
        host, path = entry["host"], entry["path"]
        lines += [f"# {host} ({entry['stage']}): {path} only; every other path goes to www.",
                  f"http://{host}/*  https://{host}/:splat  301!",
                  f"https://{host}/  {path}  302!"]
        if entry["kind"] == "static":  # Functions answer before these rules, so a function host needs no pass-through.
            # A forced rewrite to the same path: serves the file there, whatever shadowing would decide.
            lines += [f"https://{host}{p[:-1]}*  {p[:-1]}:splat  200!" if p.endswith("*") else f"https://{host}{p}  {p}  200!"
                      for p in served(entry)]
        lines.append(f"https://{host}/*  {SITE}/:splat  301!")
    for entry in entries:
        if entry["stage"] == "live" and entry["kind"] == "static":
            host, path, app = entry["host"], entry["path"], entry["app"]
            lines += [f"# {host} is live: www's entry page goes through the data-move page, which forwards when nothing is to move.",
                      f"{SITE}{path}  /move/{app}/  302!", f"{SITE}{path}index.html  /move/{app}/  302!"]
            lines += [f"{SITE}{path}{sub}*  https://{host}{path}{sub}:splat  301!" for sub in entry.get("direct", [])]
    return lines


def redirects_text(current, entries):
    """public/_redirects with its app-host block replaced (added at the end the first time)."""
    block = "\n".join([BEGIN, *redirect_lines(entries), END]) + "\n"
    if BEGIN in current:
        before, rest = current.split(BEGIN, 1)
        if END not in rest:
            raise ValueError(f"{REDIRECTS} has the app-host start line but not {END!r}")
        return before + block + rest.split(END, 1)[1].lstrip("\n")
    return current.rstrip("\n") + "\n" + block


def js_module(entries):
    public = [{key: entry[key] for key in ("host", "app", "kind", "path", "stage", "direct") if key in entry}
              for entry in entries]
    body = ",\n".join("  " + json.dumps(entry) for entry in public)
    return ("// Generated from hosting.json by tools/app_hosts.py --write; do not edit by hand.\n"
            f"export const SITE = {json.dumps(SITE)};\n"
            f"export const APP_HOSTS = [\n{body}\n];\n")


def outputs(entries=None):
    """{path: text} of every generated file."""
    entries = hosts() if entries is None else entries
    texts = {REDIRECTS: redirects_text(REDIRECTS.read_text(), entries)}
    texts.update({path: js_module(entries) for path in JS_OUTPUTS})
    return texts


def stale(entries=None):
    return [path for path, text in outputs(entries).items() if not path.is_file() or path.read_text() != text]


def _rule(description, triggers, url, status, matching=MATCH_ANY):
    return {"Description": description, "ActionType": REDIRECT, "ActionParameter1": url, "ActionParameter2": str(status),
            "TriggerMatchingType": matching, "ExtraActions": [],
            "Triggers": [{"Type": URL_TRIGGER, "PatternMatches": patterns, "PatternMatchingType": how, "Parameter1": ""}
                         for patterns, how in triggers]}


def candidate_rules(entries):
    """(rule, wanted) for every Bunny rule an app host can have, wanted or not at the host's stage."""
    for entry in entries:
        if entry["kind"] != "static":  # Bunny has no functions; a function host points at Netlify only.
            continue
        host, path, app, stage = entry["host"], entry["path"], entry["app"], entry["stage"]
        origin = f"https://{host}"
        # Bunny may or may not count the query string in a URL trigger, so the exact pages also match with one.
        root = [origin + "/", origin + "/?*"]
        allowed = [*root, *(origin + p for p in served(entry))]
        yield _rule(f"{RULE_PREFIX}{host}: open the app", [(root, MATCH_ANY)], origin + path, 302), stage != "off"
        # Every path on the host, and none of the allowed ones. Bunny takes at most 5 patterns per trigger, so "none of"
        # is several triggers that each match none of a part of the list: all of them hold exactly when none matches.
        yield (_rule(f"{RULE_PREFIX}{host}: only its own app",
                     [([origin + "/*"], MATCH_ANY), *((part, MATCH_NONE) for part in chunks(allowed))],
                     SITE + "{{path}}", 301, MATCH_ALL), stage != "off")
        yield (_rule(f"{RULE_PREFIX}{host}: old address goes through the data move",
                     [([f"{SITE}{path}{page}{query}" for page in ("", "index.html") for query in ("", "?*")], MATCH_ANY)],
                     f"{SITE}/move/{app}/", 302),
               stage == "live")
        for sub in entry.get("direct", []):
            yield (_rule(f"{RULE_PREFIX}{host}: old {path}{sub} goes to the host", [([f"{SITE}{path}{sub}*"], MATCH_ANY)],
                         origin + "{{path}}", 301), stage == "live")


def bunny_rules(zone, headers=None, entries=None):
    """Edge rules to create or update: the ones wanted at each host's stage. tools/deploy.py deletes an app-host rule
    that is not wanted (a host moved back a stage), since a switched-off rule still counts toward Bunny's 50 per
    zone. Empty while every host is off. (headers is unused; tools/deploy.py passes it.)"""
    entries = hosts() if entries is None else entries
    existing = {rule.get("Description"): rule for rule in zone.get("EdgeRules", [])}
    order = max((rule.get("OrderIndex", 0) for rule in zone.get("EdgeRules", [])), default=0)
    rules = []
    for rule, wanted in candidate_rules(entries):
        if not wanted:
            continue
        old = existing.get(rule["Description"])
        if old:
            rule.update(Guid=old["Guid"], OrderIndex=old.get("OrderIndex", 0))
        else:
            order += 1
            rule["OrderIndex"] = order
        rule["Enabled"] = True
        rules.append(rule)
    return rules


def certificate_names(entries=None):
    """App hosts the certificate must cover, after www and the bare domain."""
    return [e["host"] for e in (hosts() if entries is None else entries) if e["stage"] != "off"]


def bunny_hostnames(entries=None):
    """App hosts on the Bunny pull zone (static ones), which each need the certificate installed."""
    return [e["host"] for e in (hosts() if entries is None else entries) if e["stage"] != "off" and e["kind"] == "static"]


def live_problems(entries=None, public=ROOT / "public"):
    """What a live static host still lacks on www's side: the sitemap and the app's canonical link must name the host."""
    entries = hosts() if entries is None else entries
    problems = []
    sitemap = (public / "sitemap.xml").read_text()
    locations = [loc.text for loc in ElementTree.fromstring(sitemap).iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
    for entry in entries:
        if entry["stage"] != "live" or entry["kind"] != "static":
            continue
        old, new = SITE + entry["path"], f"https://{entry['host']}{entry['path']}"
        if any(loc.startswith(old) for loc in locations):
            problems.append(f"sitemap.xml still lists {old}; list {new} instead")
        if new not in locations:
            problems.append(f"sitemap.xml does not list {new}")
        page = public / entry["path"].strip("/") / "index.html"
        canonical = re.search(r'<link rel="canonical" href="([^"]+)"', page.read_text()) if page.is_file() else None
        if not canonical or canonical.group(1) != new:
            problems.append(f"{entry['path']}index.html: the canonical link must be {new}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="regenerate the files made from hosting.json")
    args = parser.parse_args()
    if args.write:
        for path, text in outputs().items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        print("App hosts: wrote", ", ".join(str(p.relative_to(ROOT)) for p in outputs()))
        return
    problems = [f"{p.relative_to(ROOT)} is stale: run python3 tools/app_hosts.py --write" for p in stale()] + live_problems()
    if problems:
        raise SystemExit("\n".join(problems))
    for entry in hosts():
        print(f"{entry['host']}: {entry['stage']} ({entry['app']}, {entry['path']})")


if __name__ == "__main__":
    main()
