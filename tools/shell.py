"""The one header and footer for the site's own pages: home, /projects/, /experiments/, /developers/, /resume/ and the 404 page.

The page generators build from it, and tools/build_legal.py applies it to the hand-written pages, so every page in
PAGES carries the same header apart from aria-current. Notice pages keep their EvolveTech header; demo and app pages
under /play/ keep their own until they move over.
"""
import re

SOURCE = 'https://github.com/anthony-firn/evolvetech-site'  # public source mirror (main only)
PAGES = ('index.html', '404.html', 'resume/', 'projects/', 'experiments/', 'developers/', 'support/', 'status/')  # paths under public/
NAV = (('Work', '/projects/'), ('Resume', '/resume/'))  # "Tools" (/play/) joins once that page exists.
THEME_TOGGLE = '<button class="theme-toggle" type="button" data-theme-toggle aria-label="Switch color theme"><svg class="moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg><svg class="sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg></button>'
HEADER = '''<a class="skip" href="#main">Skip to content</a>
  <header class="site-header">
    <div class="shell">
      <a class="brand" href="/" aria-label="Anthony Firn, home"><span class="monogram" aria-hidden="true">AF</span><span><strong>Anthony Firn</strong><small>Lead Software Engineer</small></span></a>
      <nav class="nav site-nav" aria-label="Main">LINKS<a class="nav-cta" href="/#contact">Contact</a>''' + THEME_TOGGLE + '''</nav>
    </div>
  </header>'''
FOOTER = ('<footer class="site-footer"><div class="shell"><span>© 2026 Anthony Firn</span><nav aria-label="Footer">'
          '<a href="/projects/">Work</a><a href="/experiments/">Experiments</a><a href="/resume/">Resume</a><a href="/#how-i-build">How I build</a>'
          '<a href="https://github.com/anthony-firn">GitHub</a><a href="' + SOURCE + '">Site source</a><a href="/status/">Status</a>'
          '<a href="/assets/fonts/LICENSES.txt">Font licenses</a></nav></div></footer>')
HEADER_RE = re.compile(r'(?:<a class="skip"[^>]*>[^<]*</a>\s*)?<header class="site-header">.*?</header>', re.S)
FOOTER_RE = re.compile(r'<footer class="site-footer">.*?</footer>', re.S)


def header(path):
    """The header for the page served at path ("/projects/x/"), with aria-current on its nav item."""
    def link(text, href):
        current = ' aria-current="page"' if path == href else ' aria-current="true"' if path.startswith(href) else ''
        return f'<a href="{href}"{current}>{text}</a>'
    return HEADER.replace('LINKS', ''.join(link(*item) for item in NAV))


def apply(page, rel):
    """Give a page (rel: its path under public/) the shared header and footer, replacing any it has."""
    head = header('/' + rel.removesuffix('index.html'))
    page = HEADER_RE.sub(lambda _: head, page, count=1) if HEADER_RE.search(page) else page.replace('<body>\n', '<body>\n  ' + head + '\n', 1)
    return FOOTER_RE.sub(lambda _: FOOTER, page, count=1) if FOOTER_RE.search(page) else page.replace('</main>\n', '</main>\n  ' + FOOTER + '\n', 1)
