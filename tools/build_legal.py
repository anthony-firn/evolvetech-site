"""Publish factual legal/safety information and consistent navigation; no tracking or consent wall.

Portfolio pages (home, resume, project write-ups, developer guides, the Take-home check) link only to a short
note about this site. Fairground, the other apps under /play/ and /wallet-setup/ keep the full privacy, use, reporting and
security notices. Signed hosting examples and the sandboxed generated-page preview are excluded:
editing a signed example would invalidate its integrity manifest. The same pass gives the hand-written site pages
(home, /projects/, /experiments/, /resume/, 404) the shared header and footer from shell.py.

Each app under /play/ also gets an app bar from public/projects.json: the project's name, its write-up, its source
and a link back to all projects, just above the legal links. Full-screen apps ("dock": true) get both in a small
corner menu instead, so nothing sits on top of the app.

/legal/third-party/ lists the license and notice files every /play/ app serves, and those apps' bars link to their entry.
A demo's notices are THIRD-PARTY-LICENSES.txt (or the NOTICE.txt its build already writes) in its served folder;
tools/third_party.py writes the ones the site maintains.
"""
from html import escape
from pathlib import Path
import hashlib
import json
import re
from hosting import CONFIG
import shell

ROOT = Path(__file__).resolve().parents[1] / 'public'
# The app bar's home link is absolute: on an app's own host (tools/app_hosts.py), "/" opens the app itself again.
HOME = f'https://{CONFIG["hostname"]}/'
NAV = '<nav class="evolve-legal-nav" aria-label="Legal and safety information"><a href="/privacy/">Privacy</a><a href="/terms/">Use &amp; support</a><a href="/report/">Report a problem</a><a href="/security/">Security limits</a></nav>'
SITE_NAV = '<nav class="evolve-legal-nav" aria-label="Site privacy"><a href="/site-privacy/">Privacy</a></nav>'
PORTFOLIO = ('index.html', '404.html', 'resume/', 'projects/', 'experiments/', 'developers/', 'site-privacy/', 'play/take-home-check/', 'status/')
APP_PAGES = ('projects/fairground/',)  # Fairground keeps its full notices wherever it appears.
EXCLUDED = ('play/evolve-hosting/example/', 'play/evolve-llm/preview/')  # signed examples and the sandboxed preview
NOTICE_NAMES = ('THIRD-PARTY-LICENSES.txt', 'NOTICE.txt')
# /play/ folders that ship WebAssembly or a minified bundle without a THIRD-PARTY-LICENSES.txt or NOTICE.txt yet, as
# {folder: what needs a notice}; empty since every app has its notice (tools/third_party.py). tools/test_legal.py fails
# for any other folder that ships such code without a notice, and /legal/third-party/ says the apps listed here still
# have notices being added.
MISSING_NOTICES = {}
OWN_NOTICE_LINK = re.compile(r'<a [^>]*href="[^"]*(?:THIRD-PARTY-LICENSES|NOTICE)\.txt"')  # an app's own link to its notice
LICENSE_NAME = re.compile(r'licen[cs]e|notice|copyright|copying|(?:^|[-_.])ofl(?:[-_.]|$)', re.I)
SHARED_NOTICES = {'proof': ['play/symmetry-forge/pyodide/NOTICE.txt']}  # Proof runs Symmetry Forge's copy of Pyodide
NAV_RE = re.compile(r'<nav class="evolve-legal-nav"[^>]*>.*?</nav>')
BAR_RE = re.compile(r'<nav class="evolve-app-bar".*?</nav>\n?')
DOCK_RE = re.compile(r'<details class="evolve-app-dock">.*?</summary>(.*?)</details>', re.S)
PROJECTS = json.loads((ROOT/'projects.json').read_text())['projects']
STYLE = '<link rel="stylesheet" href="/assets/v2/legal.css">'
PAGES = {
'site-privacy': ('Privacy on this site', '''
<p class="lede">This note covers the portfolio pages: the home page, resume, project write-ups, developer guides and the Take-home check. Send questions to <a href="mailto:anthony@evolvetech.dev?subject=Privacy%20question">anthony@evolvetech.dev</a>.</p>
<h2>No analytics scripts or cookies</h2><p>These pages have no analytics or tracking scripts, ads or cookies. Fonts, scripts and images all come from this site, and its Content-Security-Policy blocks anything loaded from elsewhere. The one exception is the Take-home check: when you scan a GitHub repository, your browser fetches it from api.github.com and raw.githubusercontent.com, so GitHub sees that request, and nothing you scan is uploaded to this site. If you switch between the light and dark theme, your choice is saved in your browser's local storage and is not sent anywhere.</p>
<h2>Hosting</h2><p>Netlify and Bunny serve the site. Like any web host, they receive information such as your IP address, the page you asked for and your browser's user agent. They keep logs under their own policies, and their dashboards show me aggregate traffic counts.</p>
<h2>Email</h2><p>Mail you send to anthony@evolvetech.dev goes through the Forward Email service to my private inbox on Netlify, and I may keep copies on my own computer. Ask and I'll delete what you sent, unless I need to keep it for a legal or security reason.</p>
<h2>Apps and demos</h2><p>The other apps under <code>/play/</code>, such as Evolve Health, Evolve LLM and Fairground, keep data in your browser, and some of them contact other services. Their <a href="/legal/">privacy and use notices</a> describe each one.</p>
<h2>Who runs this site</h2><p>This site is run by Anthony Firn in California. Nothing here tracks you, so Do Not Track signals change nothing, and I don't sell or share information about visitors; if this note changes, the date below changes with it.</p>
<p>Updated December 5, 2026.</p>'''),
'privacy': ('Privacy', '''
<p class="lede">EvolveTech is Anthony Firn's independent software project in California. This notice explains the public website and the apps hosted here. Contact <a href="mailto:anthony@evolvetech.dev?subject=Privacy%20request">anthony@evolvetech.dev</a> about privacy or your information. Do not email passwords, wallet keys, medical records or identity documents.</p>
<h2>Visiting this site</h2><p>Netlify and Bunny provide public hosting. They receive connection information such as IP addresses, requested URLs and device/browser information when serving requests. DNS and operational monitoring use additional infrastructure, including AWS. We do not add advertising trackers or analytics to the portfolio. Hosting security and access logs can still exist. Provider retention and backups vary; we do not promise immediate deletion or a fixed retention period that has not been verified.</p>
<h2>What each app does</h2><ul>
<li><strong>Fairground:</strong> account and recovery material is kept on your device. Posts, profiles and signed public events go to the relays you use; messages and media contact their respective services. Recipients can retain what you send. Wallet queries and transactions contact public blockchain services and swap providers. Blockchain addresses, amounts and transaction notes are public and cannot be erased by deleting your account. In-app card and bank checkout is not currently available on this deployment.</li>
<li><strong>Evolve Health:</strong> records are encrypted locally. Optional sync nodes hold encrypted copies and see metadata: who belongs to each profile, padded sizes, when records change and the network address of whoever connects. Shared recipients can read the information you authorize and may keep copies. Removing a node or local vault does not delete every remote copy. Unencrypted exports and recovery material need private storage. The website operator does not run a central health-record store for this deployment.</li>
<li><strong>Evolve Inbox:</strong> the demonstration uses fictional messages. Email sent to this domain is different: the live private inbox stores message contents, sender/recipient information and attachments using Netlify Blobs and forwarding services. Authentication and security events can be logged. Authorized inbox access is private, not a public message board. Mail may be kept for correspondence, security and legal needs; request deletion of information you sent us by email.</li>
<li><strong>Open Case Law:</strong> saved cases and notes stay in browser storage. Search queries are sent through EvolveTech to CourtListener. Queries can appear in hosting logs. Do not put confidential client or case facts into a public search.</li>
<li><strong>Evolve LLM:</strong> inference runs locally and model downloads contact their hosts. If you enable web access, search terms and requested pages go to the named search/page providers. A search can disclose words from your question. Optional service keys are stored in your browser and sent to their provider.</li>
<li><strong>Splatweave maker:</strong> photos, words and what it makes stay on your device; nothing is uploaded. Pressing Make it fetches ONNX Runtime Web from this site's CDN and the models you agree to from Hugging Face, which see your IP address. Pairing a phone with your own computer uses public Nostr relays and STUN servers, which see both devices' IP addresses but not the photo or the result. Everything it makes is AI-generated and says so inside each file (Content Credentials and a watermark in pictures, header comments and a signed sidecar for the .ply).</li>
<li><strong>Evolve Jobs:</strong> search rules and applicant information are kept locally until you choose external services or enable application submission. Job discovery contacts employer/provider endpoints; a submitted application discloses its contents to the employer and its systems.</li>
<li><strong>Probate, retirement, games and engineering tools:</strong> answers, settings or drafts may be stored in your browser. Downloads save files to your device. Engineering peer sharing, mirror checks and external links contact the services or peers you select; network discovery can expose connection information.</li></ul>
<h2>Your choices and copies</h2><p>Apps use browser storage for accounts, settings, backups and drafts. Use their export, deletion, sign-out or reset controls where available, and back up anything you need before clearing site data. Browser deletion cannot retract public posts, payments, delivered email, recipient exports or independent node/relay copies. The independent operator's policies apply to its services. Contact us to request access, correction or deletion of information under our control or to raise a privacy complaint. We may need proportionate verification; do not send secrets. Applicable law may permit or require retention.</p>
<h2>Advertising and legal requests</h2><p>Fairground supports creator advertising and sponsorships; this notice does not claim that every relay, creator or external provider has identical practices. We do not sell information from the portfolio or private inbox. Information may be disclosed when you request it, to provide the described services, to protect against abuse, or when legally required. Encryption does not make a system immune to a breach or legal process.</p>
<h2>Children and tracking signals</h2><p>These experimental services are not directed to children under 13. Children under 13 should not create accounts, post or enter personal information here. If you believe a child has provided information to us, contact us. Adult-content controls are not verified age assurance. The portfolio does not use cross-site behavioral advertising and does not change its operation in response to Do Not Track signals. That statement does not describe every third-party service or settle every app's legal obligations.</p>
<h2>Changes</h2><p>Updated November 18, 2026. Changes to this notice will be posted here with an updated date. Contact us if an app's behavior differs from this description.</p>'''),
'terms': ('Using EvolveTech and supporting its projects', '''
<p class="lede">EvolveTech is an independent project operated by Anthony Firn in California. It is not being presented as a registered company or charity. These tools are experimental. Read the limits before using real money, private records or documents you intend to file.</p>
<h2>Keep control of your information</h2><p>Save account recovery material privately before funding a wallet or relying on browser storage. We cannot reset self-custody keys or recover every lost file. Never give anyone your wallet signing key or recovery code. Sharing a document or publishing an event may give other people copies you cannot retract.</p>
<h2>Voluntary project support</h2><p>Support for the development fund goes to Anthony Firn for development and operating costs. It is voluntary project support, not an investment or a promise of returns, ownership, employment, services or future access. EvolveTech is not representing it as a tax-deductible charitable contribution. If you choose a relay split, part goes directly to independent relay operators; their status and responsibilities may differ.</p>
<p>Review the recipient, split, amount, asset, network and fees before signing. Payments use native USDC on Algorand; a small ALGO reserve pays network costs. USDC can depart from its target value or be restricted by issuer controls. Blockchain payments are public even when you hide a social receipt. Confirmed transactions cannot simply be reversed by this website.</p>
<p>Contact <a href="mailto:anthony@evolvetech.dev?subject=Project%20support%20question">anthony@evolvetech.dev</a> with the transaction ID if you sent development support in error. Do not include private keys. A refund requires a separate transfer and verification; we cannot promise recovery of wrong-network payments or funds sent to another recipient. Nothing here removes rights you have under applicable law.</p>
<h2>Payments between users</h2><p>Creator deals, marketplace orders and relay support are between their identified participants. Review the actual offer, payment conditions and counterparty before agreeing. EvolveTech does not guarantee delivery, content rights, counterparty identity, legal eligibility or returns. This description is not a determination that every financial feature is exempt from regulation.</p>
<h2>Use limits</h2><p>Do not upload or distribute unlawful content, infringe others' rights, impersonate people, exploit children, share intimate images without consent, misuse someone else's credentials or equipment, or interfere with the service. Only record people after obtaining the consent required where the recording occurs. Use only files, accounts and systems you are authorized to access. Real-money and sensitive-record use is intended for adults able to understand the risks and consent to the activity.</p>
<h2>Professional and safety decisions</h2><p>Health tools organize information; they do not diagnose, treat or replace a clinician. Legal helpers supply drafting and research assistance, not representation or a guarantee of court acceptance. Retirement figures are simulations, not personalized investment or tax advice. AI output can be false. Engineering exports are prototypes, not certified construction, medical or fabrication instructions. Verify important results independently.</p>
<h2>Software rights and responsibility</h2><p>Each project's source license governs its software. Third-party code, models, fonts and media retain their own <a href="/legal/third-party/">licenses</a>. Public availability does not grant rights in someone else's content. Services may change or be unavailable; keep your own backups and do not depend on them for emergencies. These notices do not replace product-specific agreements or limit non-waivable consumer rights. No claim of enforceable click-through acceptance is made merely because this page exists.</p>
<p>Updated November 18, 2026. For privacy requests or content problems, use the links below.</p>'''),
'report': ('Report a privacy, security or content problem', '''
<p class="lede">Email <a href="mailto:anthony@evolvetech.dev?subject=EvolveTech%20report">anthony@evolvetech.dev</a>. You do not need a Fairground account. This is a human-operated reporting channel, not an emergency service. Reporting does not require a donation or payment.</p>
<h2>Tell us what needs attention</h2><p>Include the app or page URL, an event ID or transaction ID when relevant, a description of the issue and a safe way to reply. Use a clear subject such as "Privacy request", "Security report", "Copyright report", or "Intimate image removal". Share the minimum information needed. Do not attach exploitative images of children, private keys, identity documents or medical records.</p>
<h2>Intimate images shared without consent</h2><p>You or your authorized representative can request removal without creating an account. Identify the image or video by URL or event ID, provide contact information, and state in good faith that you are the person depicted (or authorized to act for them) and that it was shared without consent. Avoid attaching the image itself. Applicable US law requires covered platforms to remove content and known identical copies within 48 hours of a valid request. This channel accepts requests; publishing it does not establish that every operational compliance requirement has been completed.</p>
<p>We can act on surfaces under our control, including this app and gateway. Independent media hosts and relays may hold separate copies, and a local hide/block action is not universal deletion. Include known copies so we can identify the relevant operators and scope.</p>
<h2>Copyright</h2><p>Identify the copyrighted work, the allegedly infringing material and its location, your contact information, your authority to act, and the basis for your complaint. Do not send misleading or knowingly false notices. This is a general copyright contact, not a representation that a designated DMCA agent has been registered or that a statutory safe harbor has been established. Appropriate notice, counter-notice and legal-process handling will depend on the activity and law.</p>
<h2>Security</h2><p>Describe the affected URL, impact and safe reproduction steps. Do not access other people's records, publish secrets, disrupt service, move funds, or send a live exploit to another user. No bug bounty or broad authorization to test other people's systems is offered. Security claims and privacy requests are handled according to the actual facts and applicable law.</p>
<p>Updated November 18, 2026.</p>'''),
'security': ('Security and verification limits', '''
<p class="lede">Security depends on the whole system: your device, recovery material, application code, signing keys, service providers and network. No EvolveTech app is represented as completely quantum secure or formally verified end to end.</p>
<h2>Wallet and stablecoin</h2><p>The built-in Fairground wallet uses Ed25519 spending signatures. A sufficiently capable future quantum attacker could break that scheme. Holding USDC stabilizes the asset's target value; it does not change the wallet's signer. Contract signatures use ML-DSA where supported, but authentic identity-key bindings still matter.</p>
<p>Algorand documents native Falcon-1024 account authorization. Changing an existing account's authority requires compatible signing, network support and tested independent recovery. The present wallet has not been migrated to Falcon. Even after a migration, payments would still depend on the Algorand network and on USDC's issuer, which can restrict funds.</p>
<h2>Health records and HTTPS</h2><p>Evolve Health uses AES-GCM encryption with classical Ed25519 and X25519 keys. Its sharing and identity system is not post-quantum secure. Encrypted records can still be exposed by device, key or recipient compromise. HTTPS protects connections under its negotiated cryptography; we have not established post-quantum TLS across every host, browser, relay and provider.</p>
<h2>Browser storage and shared origins</h2><p>The built-in Fairground account stores signing secrets in this browser. Apps hosted under the same website origin share a security boundary, even when their URL paths differ. A compromised script on that origin could access stored secrets. Rust or encrypted backups do not remove this risk. Keep substantial funds in a separate wallet. Moving sensitive apps to separate origins and requiring secure unlock would need tested account migration and recovery, and has not been implemented here.</p>
<h2>Rust and proofs</h2><p>Some projects already use Rust and WebAssembly. Rust can prevent classes of memory errors in safe code; it does not prove business rules, browser code, external cryptography or legal compliance. The fund-safety work separately models reserve preservation and spending restrictions with Bend proofs. A proof covers its stated model and assumptions. Testing Rust against a model is useful evidence, but is not a machine-checked proof that the two implementations are equivalent.</p>
<p>For the exact proof scope and reproduction commands, see <a href="https://github.com/anthony-firn/fairground/tree/main/proofs/fund-policy">the fund-policy sources</a>. A deployed revision's build metadata identifies its source; do not infer that every later source change is deployed.</p>
<h2>Keep risk small</h2><p>Use small amounts while the software matures, keep private backups, confirm payment details, and resume an uncertain conversion rather than creating a replacement. Heuristic content filters can miss harmful material; use <a href="/report/">the reporting channel</a> to raise a problem.</p>
<p>Sources: <a href="https://dev.algorand.co/concepts/accounts/post-quantum/">Algorand post-quantum accounts</a>, <a href="https://www.circle.com/legal/usdc-terms">USDC terms</a>, and <a href="https://bend-lang.com/">Bend</a>. Updated December 19, 2026.</p>'''),
'legal': ('Legal and safety information', '''
<p class="lede">EvolveTech is Anthony Firn's independent software project in California. It is not presented as an incorporated business or registered charity.</p><ul><li><a href="/privacy/">Privacy and data flows</a></li><li><a href="/terms/">Using the tools and supporting projects</a></li><li><a href="/report/">Report a privacy, security or content problem</a></li><li><a href="/security/">Security and verification limits</a></li><li><a href="/site-privacy/">Privacy on the portfolio pages</a></li><li><a href="/legal/third-party/">Third-party licenses in the apps</a></li></ul><p>These notices describe current practices and limits. They do not certify compliance, independent audit, nonprofit status, complete post-quantum protection or formal verification of every system.</p>''')}

def nav_for(rel):
    """Which footer a page gets, from its path under public/."""
    return SITE_NAV if rel.startswith(PORTFOLIO) and not rel.startswith(APP_PAGES) else NAV

def project_for(rel):
    """The project whose /play/ folder holds this page (longest matching folder), or None."""
    folder = '/' + rel.rsplit('/', 1)[0] + '/'
    found = []
    for p in PROJECTS:
        if any(folder.startswith(x) for x in p.get('no_bar', ())):
            continue
        found += [(len(x), p) for x in p.get('paths') or [p['demo']] if x and folder.startswith(x)]
    return max(found, key=lambda f: f[0])[1] if found else None

def licence_files():
    """The license and notice files the /play/ apps serve, by project: [(project, [path under public/])]."""
    found = {}
    for f in sorted((ROOT/'play').rglob('*')):
        rel = f.relative_to(ROOT).as_posix()
        if f.is_file() and f.suffix.lower() in ('', '.txt', '.md', '.license') and LICENSE_NAME.search(f.name) and not rel.startswith(EXCLUDED):
            p = project_for(rel) or {'id': rel.split('/')[1], 'name': rel.split('/')[1]}
            found.setdefault(p['id'], (p, []))[1].append(rel)
    for p in PROJECTS:
        if SHARED_NOTICES.get(p['id']):
            found.setdefault(p['id'], (p, []))[1].extend(SHARED_NOTICES[p['id']])
    return [(p, sorted(files, key=lambda f: (f.rsplit('/', 1)[1] not in NOTICE_NAMES, f)))
            for p, files in sorted(found.values(), key=lambda e: e[0]['name'].lower())]

def third_party_page():
    names = sorted(next((p['name'] for p in PROJECTS if p.get('demo') == f'/play/{app}/'), app) for app in MISSING_NOTICES)
    pending = (f'<p>The license notices of {", ".join(names[:-1])} and {names[-1]} are still being added.</p>' if len(names) > 1
               else f'<p>The license notices of {names[0]} are still being added.</p>' if names else '')
    apps = ''.join(f'<h2 id="{escape(p["id"])}">{escape(p["name"])}</h2><ul>'
                   + ''.join(f'<li><a href="/{escape(f)}">/{escape(f)}</a></li>' for f in files) + '</ul>'
                   for p, files in licence_files())
    return ('<p class="lede">The apps under <code>/play/</code> include code, fonts and other material from other projects, '
            "under those projects' licenses. These are the license and notice files each app serves; the Licenses link in "
            f"an app's bar leads to its entry.</p>{pending}{apps}<p>The fonts of the site's own pages have "
            '<a href="/assets/fonts/LICENSES.txt">their own license file</a>.</p><p>Updated December 19, 2026.</p>')

PAGES['legal/third-party'] = ('Third-party licenses', third_party_page)

def app_bar(p, licensed=()):
    links = [('Write-up', p.get('writeup')), ('Source', p.get('repo') or p.get('source')),
             ('Licenses', f'/legal/third-party/#{p["id"]}' if p['id'] in licensed else None), ('All projects', '/projects/')]
    return (f'<nav class="evolve-app-bar" aria-label="About this app"><a class="evolve-app-home" href="{HOME}">evolvetech.dev</a>'
            f'<span aria-hidden="true">/</span><strong>{escape(p["name"])}</strong>'
            + ''.join(f'<a href="{escape(href)}">{text}</a>' for text, href in links if href) + '</nav>')

def with_app_bar(s, rel, licensed=()):
    """Put the project's app bar before the legal links (or both in a corner menu); idempotent."""
    s = BAR_RE.sub('', DOCK_RE.sub(lambda m: m.group(1), s))
    p = project_for(rel) if rel.startswith('play/') else None
    m = NAV_RE.search(s)
    if not p or not m:
        return s
    if OWN_NOTICE_LINK.search(s):  # the app links its own notice (Evolve Hosting's footer): no second Licenses link
        licensed = ()
    if p.get('dock'):
        menu = f'<details class="evolve-app-dock"><summary>{escape(p["name"])} on evolvetech.dev</summary>{app_bar(p, licensed)}{m.group(0)}</details>'
        return s[:m.start()] + menu + s[m.end():]
    return s[:m.start()] + app_bar(p, licensed) + '\n' + s[m.start():]

def builds():
    """What each /play/ app was built from, for /status/: its BUILD.json, or the sync manifest tools/<id>-source.json."""
    out = {}
    for p in PROJECTS:
        demo = p.get('demo') or ''
        found = [f for f in (ROOT/demo.strip('/')/'BUILD.json', ROOT.parent/'tools'/f"{p['id']}-source.json") if f.exists()]
        if demo.startswith('/play/') and found:
            d = json.loads(found[0].read_text())
            out[demo] = {k: d[k] for k in ('source', 'commit', 'tag', 'modified') if k in d}
    return out

def build():
    licensed = {p['id'] for p, _ in licence_files()}
    for slug, (title, body) in PAGES.items():
        body = body() if callable(body) else body
        out = ROOT/slug/'index.html'
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)} - EvolveTech</title><meta name="description" content="{escape(title)} for EvolveTech's independent software projects."><link rel="canonical" href="https://www.evolvetech.dev/{slug}/"><link rel="stylesheet" href="/assets/v2/style.css"><script src="/assets/v2/theme.js"></script></head><body><a class="skip" href="#main">Skip to content</a><header class="site-header"><div class="shell"><a class="brand" href="/">EvolveTech</a></div></header><main class="shell prose legal-page" id="main"><h1>{escape(title)}</h1>{body}</main></body></html>''')
    for page in ROOT.rglob('*.html'):
        rel = page.relative_to(ROOT).as_posix()
        if rel.startswith(EXCLUDED):
            continue
        s = page.read_text()
        if '</body>' not in s or '</head>' not in s:
            continue
        if rel.startswith(shell.PAGES):
            s = shell.apply(s, rel)
        nav = nav_for(rel)
        s = NAV_RE.sub(lambda _: nav, s, count=1) if NAV_RE.search(s) else s.replace('</body>', nav+'\n</body>', 1)
        s = with_app_bar(s, rel, licensed)
        if STYLE not in s:
            s = s.replace('</head>', STYLE+'\n</head>', 1)
        page.write_text(s)
        # Disclose the site-specific overlay and keep published file hashes accurate.
        manifest = page.parent/'BUILD.json'
        if manifest.exists():
            data = json.loads(manifest.read_text())
            data['site_overlay'] = {'tool': 'tools/build_legal.py', 'purpose': 'Privacy, use, reporting and security navigation'}
            if isinstance(data.get('files_sha256'), dict) and page.name in data['files_sha256']:
                data['files_sha256'][page.name] = hashlib.sha256(page.read_bytes()).hexdigest()
            manifest.write_text(json.dumps(data, indent=2)+'\n')
    (ROOT/'status/builds.json').write_text(json.dumps(builds(), indent=1)+'\n')

if __name__ == '__main__':
    build()
