"""Warn, never fail, when a /play/ demo is more than 14 days behind its repo.

Reads public/status/builds.json (written by build_legal.py). Each app built from a GitHub repo is compared with the
repo's latest release, or with its default branch when it has no release; archived repos are skipped. A demo is
stale when the oldest commit it lacks is more than 14 days old. Findings are GitHub Actions warnings and the exit
code is always 0, so a GitHub outage or rate limit never blocks a deploy. GITHUB_TOKEN raises the API limit.
"""
import datetime as dt
import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.request

BUILDS = Path(__file__).resolve().parents[1] / 'public/status/builds.json'
MAX_AGE = dt.timedelta(days=14)
REPO_RE = re.compile(r'^https://github\.com/(anthony-firn/[\w.-]+?)(?:\.git)?$')


def github(path):
    """GET an API path as JSON; None when it is not found."""
    req = urllib.request.Request('https://api.github.com/' + path,
                                 headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'evolvetech-demo-freshness'})
    if os.environ.get('GITHUB_TOKEN'):
        req.add_header('Authorization', 'Bearer ' + os.environ['GITHUB_TOKEN'])
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def stale(demo, build, get, now):
    """A warning for one demo, or None when it is current, archived or not built from a GitHub commit."""
    repo = (REPO_RE.match(build.get('source', '')) or [None, None])[1]
    if not repo or 'commit' not in build:
        return None
    info = get(f'repos/{repo}')
    if info.get('archived'):
        return None
    release = get(f'repos/{repo}/releases/latest')
    ref = release['tag_name'] if release else info['default_branch']
    diff = get(f'repos/{repo}/compare/{build["commit"]}...{ref}')
    if not diff.get('ahead_by'):
        return None
    oldest = dt.datetime.fromisoformat(diff['commits'][0]['commit']['committer']['date'].replace('Z', '+00:00'))
    if now - oldest <= MAX_AGE:
        return None
    return f'{demo} is {diff["ahead_by"]} commits behind {repo} {ref}; the oldest is from {oldest:%Y-%m-%d}. Rebuild it from {ref}.'


def main():
    builds = json.loads(BUILDS.read_text())
    now = dt.datetime.now(dt.timezone.utc)
    found = 0
    for demo, build in sorted(builds.items()):
        try:
            message = stale(demo, build, github, now)
        except Exception as e:  # warn-only: an API problem is reported, never fatal
            print(f'::warning title=Demo freshness::Could not check {demo}: {e}')
            continue
        if message:
            found += 1
            print(f'::warning title=Stale demo::{message}')
    print(f'Demo freshness: {len(builds)} apps, {found} more than {MAX_AGE.days} days behind.')


if __name__ == '__main__':
    main()
