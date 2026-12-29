"""Every site page carries the one header and footer from shell.py, and links Work to /projects/."""
from pathlib import Path
import re
import unittest
import shell

ROOT = Path(__file__).resolve().parents[1]/'public'


class Shell(unittest.TestCase):
    def test_site_pages_share_one_header_and_footer(self):
        pages = {p.relative_to(ROOT).as_posix(): p.read_text() for p in ROOT.rglob('*.html')
                 if p.relative_to(ROOT).as_posix().startswith(shell.PAGES)}
        self.assertLessEqual({'index.html', '404.html', 'resume/index.html', 'projects/index.html',
                              'projects/campaign-data/index.html', 'developers/index.html'}, set(pages))
        headers = set()
        for rel, text in pages.items():
            self.assertEqual(shell.HEADER_RE.findall(text), [shell.header('/'+rel.removesuffix('index.html'))], rel)
            self.assertEqual(shell.FOOTER_RE.findall(text), [shell.FOOTER], rel)
            self.assertNotIn('href="/#work"', text, rel)  # "Work" and "← All work" go to the Work index
            self.assertEqual(len(re.findall(r'<main id="main"[ >]', text)), 1, rel)  # the skip link's target
            self.assertIn('<a class="skip" href="#main">', text, rel)
            self.assertIn('src="/assets/v2/main.js"', text, rel)  # turns the fixed header solid on scroll
            headers.add(re.sub(r' aria-current="[^"]*"', '', shell.HEADER_RE.search(text).group(0)))
        self.assertEqual(len(headers), 1)
        self.assertIn('<a href="/projects/" aria-current="page">Work</a>', pages['projects/index.html'])


if __name__ == '__main__':
    unittest.main()
