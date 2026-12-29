"""check_demo_freshness.py on recorded-style API answers: release, default branch, archived, fresh and other sources."""
import datetime as dt
import unittest
from check_demo_freshness import stale

NOW = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)
SHA = 'a' * 40


def api(archived=False, release='v1.0.0', ahead=3, oldest='2026-11-01T00:00:00Z'):
    answers = {
        'repos/anthony-firn/app': {'archived': archived, 'default_branch': 'main'},
        'repos/anthony-firn/app/releases/latest': {'tag_name': release} if release else None,
        f'repos/anthony-firn/app/compare/{SHA}...{release or "main"}':
            {'ahead_by': ahead, 'commits': [{'commit': {'committer': {'date': oldest}}}] if ahead else []},
    }
    return answers.__getitem__


class Freshness(unittest.TestCase):
    build = {'source': 'https://github.com/anthony-firn/app.git', 'commit': SHA}

    def test_behind_an_old_release_warns(self):
        self.assertIn('3 commits behind anthony-firn/app v1.0.0; the oldest is from 2026-11-01', stale('/play/app/', self.build, api(), NOW))

    def test_without_a_release_uses_the_default_branch(self):
        self.assertIn('behind anthony-firn/app main', stale('/play/app/', self.build, api(release=None), NOW))

    def test_recent_or_current_or_archived_is_quiet(self):
        self.assertIsNone(stale('/play/app/', self.build, api(oldest='2026-12-01T00:00:00Z'), NOW))
        self.assertIsNone(stale('/play/app/', self.build, api(ahead=0), NOW))
        self.assertIsNone(stale('/play/app/', self.build, api(archived=True), NOW))

    def test_apps_not_built_from_a_github_commit_are_skipped(self):
        self.assertIsNone(stale('/play/x/', {'source': 'demos/probate/web'}, api(), NOW))
        self.assertIsNone(stale('/play/x/', {'source': self.build['source']}, api(), NOW))


if __name__ == '__main__':
    unittest.main()
