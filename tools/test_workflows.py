"""Workflow rules that a review could miss: actions pinned to commits, production jobs only from main."""
import re
import unittest
from pathlib import Path

WORKFLOWS = sorted((Path(__file__).resolve().parents[1] / ".github/workflows").glob("*.yml"))


class Workflows(unittest.TestCase):
    def test_every_action_is_pinned_to_a_commit_with_its_version(self):
        self.assertTrue(WORKFLOWS)
        for path in WORKFLOWS:
            for line in path.read_text().splitlines():
                if re.match(r"\s*(- )?uses:", line):
                    with self.subTest(file=path.name, line=line.strip()):
                        # A tag can be moved to other code; a full commit SHA cannot. Keep the release in the comment.
                        self.assertRegex(line, r"uses: [\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$")

    def test_every_hosting_job_with_production_keys_runs_only_from_main(self):
        # deploy jobs inherit the check through needs: verify (tools/test_netlify_deploy.py checks that chain).
        text = (WORKFLOWS[0].parent / "hosting.yml").read_text()
        for job in ("verify", "monitor", "certificates"):
            with self.subTest(job=job):
                condition = re.search(rf"^  {job}:\n(?:    #.*\n)*    if: (.*)$", text, re.M).group(1)
                self.assertTrue(condition.startswith("github.ref == 'refs/heads/main' && ("), condition)
                self.assertEqual(condition.count("("), condition.count(")"))


if __name__ == "__main__":
    unittest.main()
