# evolvetech.dev

Anthony Firn's portfolio and the home of EvolveTech, his open-source studio. Each project page links to its own public
repository; live demos are under `/play/`.

Public source mirror: [github.com/anthony-firn/evolvetech-site](https://github.com/anthony-firn/evolvetech-site) (`main` only,
synced after merges). The deploying repository, not the mirror, runs the workflows described below.

The site itself is buildless HTML, CSS and a little JavaScript: no framework, runtime backend, analytics or external fonts.
Demos are prebuilt static files committed under `public/play/`, so deploys never depend on a project build.

- `public/assets/v2/` holds the design system (`style.css`), the hero hypercube (`hero.js`), page behaviour (`main.js`),
  the light/dark theme switch (`theme.js`, loaded blocking so a saved choice applies before first paint; otherwise the
  device setting decides), and the resume print layout.
- `public/assets/media/` holds demo videos (WebM + MP4), posters and the social-share image.
- `tools/build_pages.py` generates the project case-study pages; edit it rather than the generated HTML.
- `tools/shell.py` holds the one site header and footer. The page generators use it, `tools/build_legal.py` applies it
  to the hand-written pages (home, `/projects/`, `/resume/`, 404), and `tools/test_shell.py` checks that they match.
- The resume PDF is printed from `/resume/` in Chrome with print media emulation: `python3 tools/resume_pdf.py` prints
  it and checks that PDF text extractors read it in order (static print fonts come from `tools/build_print_fonts.py`).
- Fonts are self-hosted (OFL); see `public/assets/fonts/LICENSES.txt`.

## Preview and check

```sh
python3 tools/check_site.py
python3 -m http.server 8080 --directory public
```

Open http://localhost:8080. Public assets are all under `public/`.

`tools/voice_check.py` lints the homepage, resume and the two production case studies for stock phrases and the
hedging register coding agents write in (`verify_portfolio.py` runs it strictly). Pass it any text, HTML or JSON
file, such as a cover letter, to check that too. After changing the resume, re-print the PDF so the download matches.

## Hosting and recovery

The canonical website is **https://www.evolvetech.dev**. The bare domain redirects to it on both providers, preserving paths and query strings.

- **Namecheap** remains the registrar; **Bunny** and **Route 53** are both authoritative DNS.
- **Netlify** is the primary CDN with its own deployed files, on the Free plan (credit limits apply).
- **Bunny CDN + Bunny Storage** holds an independently uploaded copy.
- `hosting.json` contains resource identifiers and DNS targets, never credentials.
- **Cloudflare Pages** remains an optional provider-address mirror; it is outside the failover path.

Pushes to `main` run `tools/deploy.py`, uploading the same static directory to both providers. No Node dependencies or application build are needed.
GitHub Actions holds encrypted provider credentials. Pull request checks do not receive them. A failed deployment is visible in Actions; uploads to two different providers are not atomic.
The Bunny storage origin is independent of Netlify. Other private apps are hosted separately.

A Netlify deploy replaces the whole site, so a file removed from `public/` disappears there; Bunny Storage only
receives uploads. After the upload and both delivery checks pass, the deploy job runs `python3 tools/deploy.py
--prune-bunny "$BUNNY_PRUNE"`, which lists the storage zone and finds the files that are not in `public/`. With the
repository variable `BUNNY_PRUNE` unset or `dry-run`, it only prints them. With `on` (exactly; any other value fails
the job), it first saves the list to `bunny-prune/`, with copies fetched from the CDN when they total 20 MB or less,
and the job uploads that folder as an Actions artifact. It then deletes the files (never a folder), purges the Bunny
cache, lists the zone again, and runs `tools/check_delivery.py` again. It deletes nothing if any `public/` file is
missing on Bunny or has a different size there, if a listing entry has an unexpected name or folder, or if it runs
anywhere but GitHub Actions on `main`. It never deletes under the prefixes in `BUNNY_KEEP` (Bunny's `bunnycdn_errors/`
folder) or the zone's custom 404 file. It stops without deleting when more than 25 files or 5% of the zone would go,
unless given `--allow-large-prune COUNT` (the `large_prune_count` input of a manual deploy) and exactly COUNT files
are to go.

Security headers live in `public/_headers`. Bunny does not read that file, so `tools/deploy.py` mirrors it as Bunny edge
rules: scoped CSPs through the `tools/*_csp.py` modules, and HSTS, Referrer-Policy, Cache-Control and the unlisted
offer comparator's `X-Robots-Tag: noindex` through `tools/header_parity.py`. The base rules created with the pull zone (site-wide nosniff, X-Frame-Options, Referrer-Policy
and CSP, and the `/play/*` and Fairground CSPs) are listed in `header_parity.MANUAL`; change those in the Bunny dashboard
as well. The pull-request check `tools/test_header_parity.py` fails when a `_headers` line has neither. After each deploy,
`python3 tools/check_delivery.py --headers` fetches one page per `_headers` block from both CDNs and fails if a security
header differs from `_headers` or between them, or if plain HTTP does not redirect to `https://www.`. It needs no
credentials and can be run by hand.

Bunny forces HTTPS in the pull zone; Netlify uses the `http://` rules in `public/_redirects`. Netlify runs functions and
edge functions before redirect rules, so `/mail/`, `/api/case-law/search` and `/fairground/*` still answer plain HTTP
there. Browsers never send it, because `.dev` is on the HSTS preload list.

### Automatic failover

`tools/monitor.py --apply` runs from two independent schedulers: the hosting workflow, nominally every five minutes, and an AWS Lambda function (`monitor_function` in `hosting.json`) started every minute by EventBridge Scheduler. Both run the same code; the deploy job updates the Lambda package through `tools/deploy_monitor.py`. The monitor checks both CDN endpoints directly using the real website hostname for TLS/SNI and certificate validation, plus the homepage and an uncached health file. It never follows public DNS to accidentally check only the active provider.

Three primary failures within a run cause a switch to Bunny only if Bunny passes its checks. Both failures preserve the last DNS target and fail the workflow. Recovery requires ten minutes of observed primary health; a failure resets that period. A monitoring gap longer than fifteen minutes also resets recovery. A failed backup permits immediate return to a healthy primary.

Only the `www` CNAME changes; the apex CNAME follows it through Bunny's flattening. TTL is 60 seconds. A compact recovery timestamp is stored in the Bunny record comment so the monitor needs no server or database; the Route 53 `www` record is then set to the same CDN. Unknown/manual DNS targets are preserved in both zones. In November 2026 Bunny took over five minutes to serve changed records from its nameservers, which adds to every switch.

**Timing limits:** GitHub scheduled jobs can be delayed or dropped (in practice this one has run every two to three hours), and some resolvers retain DNS answers beyond TTL. GitHub also automatically disables scheduled workflows in public repositories after 60 days without repository activity. The Lambda schedule covers both gaps, but it runs from one AWS region; neither scheduler is multi-region consensus monitoring. Switching has no guaranteed recovery time, and this low-cost arrangement can leave visitors affected for minutes.

**Route 53** (`route53_zone` in `hosting.json`, $0.50 a month) has been the second authoritative provider since November 2026; Namecheap delegates to Bunny's two nameservers and Route 53's four. Its zone mirrors the Bunny records, and the monitor keeps its `www` record on the same CDN as Bunny's. Any other record change must be made in both zones. Route 53 health checks were removed as too costly for this site (about $4.75 a month with HTTPS and text matching). Route 53 cannot flatten the apex to a non-AWS host, so its apex is an A record for Netlify's load balancer (75.2.60.5) and does not fail over.

Switching still depends on Bunny's API: the monitor reads the recovery state there and does not change Route 53 when it cannot. Bunny does not allow NS records at a zone's root, so Bunny's own NS answer lists only its two nameservers (Route 53's and the `.dev` delegation list all six); a resolver that caches Bunny's answer uses only Bunny for up to its two-day TTL.

### HTTPS renewal while on standby

Both CDNs receive custom Let's Encrypt certificates issued through **DNS-01**, independently of traffic routing; `tools/acme_dns.py` publishes each challenge in both authoritative zones. The daily certificate job uses the pinned Lego ACME client, keeps the account and private keys in a private, encrypted S3 object, renews when due, then installs on both providers. Private keys are never uploaded as GitHub artifacts or caches or placed in website storage.

AWS holds this small private certificate-state object, the Route 53 zone and the Lambda monitor. GitHub assumes a role restricted to this repository's `main` branch using OIDC; no long-lived AWS keys are stored in GitHub. CloudFront account verification blocked the original hosting design, so CloudFront and its unused resources were removed. In November 2026 the certificate state moved to a new AWS account with a freshly issued certificate and ACME account.

The private state bucket is not a website origin and is not exposed by either CDN. An AWS or GitHub outage can delay renewal, though an already installed unexpired certificate continues working. Check failed daily jobs and certificate expiration alerts. DNS-01 validation and provider installation have been exercised; future unattended renewal still needs continued observation.

### Checks and operations

```sh
python3 tools/check_site.py
python3 tools/test_monitor.py
# Credentials supplied through environment, not command-line arguments (BUNNY_API_KEY plus AWS credentials,
# e.g. eval "$(aws configure export-credentials --profile evolvetech --format env)"):
python3 tools/monitor.py                       # read-only probe and decision
python3 tools/monitor.py --apply               # persist routing decision
python3 tools/monitor.py --simulate-primary-failure --apply  # controlled drill
```

The controlled drill sends real visitors to the backup and resets recovery. Run only when both copies pass HTTPS checks. Later normal monitor runs restore the primary after the recovery interval. Disable the hosting workflow and the `evolvetech-monitor` EventBridge schedule before a manual DNS override that must remain in place.

Deploy, monitor, and certificate jobs can also be run from **GitHub Actions → Deploy and monitor hosting → Run workflow**. GitHub workflow notifications report failed checks; configure your account's notification preferences to receive them. No independent paging service is configured.

To reproduce this hosting arrangement in another account, create a Netlify site, Bunny Storage/Pull Zone and DNS zone; add both hostnames to both CDNs; issue DNS-validated certificates; configure the equivalent redirect, security header, HTTPS and health-cache rules; update `hosting.json`; set `BUNNY_API_KEY`, `NETLIFY_AUTH_TOKEN`, and `ACME_EMAIL` as GitHub secrets; create a private S3 certificate-state object and repository-restricted OIDC role. Update the role in the certificate workflow. Bootstrap certificates before changing website DNS.

## Browser demos

| Path | Source | Built with |
|---|---|---|
| `/play/evolve-health/` | [evolve-health](https://github.com/anthony-firn/evolve-health) | Buildless web app; Argon2id compiled from Rust to WebAssembly; tests run before publishing |
| `/play/evolve-hosting/` | [evolve-hosting](https://github.com/anthony-firn/evolve-hosting) | Signed release workspace, static example mirror and Fairground support rail |
| `/play/evolve-llm/` | [evolve-llm](https://github.com/anthony-firn/evolve-llm) | Rust engine compiled to WebAssembly, WGSL kernels on WebGPU; models download from Hugging Face |
| `/play/evolve-inbox/` | [evolve-inbox](https://github.com/anthony-firn/evolve-inbox) | Shared inbox reader with fictional messages; no live mailbox API |
| `/play/emergence/` | emergence `web/` and Rust model crates | Rust `wasm32-unknown-unknown`, no JS runtime dependencies |
| `/play/emergence/cad/` | emergence `web/cad/` + native engineering graph and CAD kernel | Local revisions, WebRTC peer sync, Rust checks and STL export |
| `/play/retirement/` | retirement-research `results/printer_validate.json` | `demos/retirement/` + extracted `data.json` |
| `/play/emberwake/` | emberwake | Godot 4.7.2 web export, no threads |
| `/play/pulse-pop/` | pulse-pop | Expo web export |
| `/play/symmetry-forge/` | symmetry-forge `src/symforge` | `demos/symmetry-forge/` + Pyodide 314.0.7 |
| `/play/proof/` | this repository, `public/play/proof/` | Buildless; Python exercises run in Symmetry Forge's Pyodide copy; optional coach through the Evolve LLM SDK |
| `/play/fairground/` | fairground `app/` | Vite build of the React app (same code as its iOS and Android apps) |

`python3 tools/build_demos.py [name ...]` clones each project's current `main`, builds it, and records the commit in
`public/play/<name>/BUILD.json`. It needs git, Node.js and `godot4` with the web export templates.
The Emergence lab additionally needs Rust and `rustup target add wasm32-unknown-unknown`.
Its source UI and model adapters live in the public `emergence` repository; the site builder runs that project's `web/build.py`.
The CAD prototype is packaged by that same build. Its branches, merge conflicts and reviews work locally,
across browser tabs, or over manually paired WebRTC data channels. Cloudflare STUN is configured for network discovery; some networks still need a user-supplied TURN relay.
Geometry and prescribed optical heat feed the electrothermal graph, while Mie scattering stays independent.
The workspace also supports primitive parts, revisioned A3 shop drawings, SVG/PDF, analytic DXF profiles and mechanical
parts CSV. General constraints, STEP editing, GD&T and PCB fabrication outputs remain future work. Donations link to
Fairground's existing About/support flow and the same public development fund. See the source repository's
`analysis/collaborative_cad.md` for scope, protocol and validation.
The CAD page also exposes separate PCB and silicon editors. PCB supports illustrative
through-hole footprints, pad nets, explicit top/bottom copper connections, geometric
clearance checks and BOM CSV. Silicon supports rectangular block floorplans, placement
locks, core keepout, spacing halos, requested block-area checks and concept SVG export.
Both save locally with undo/redo and validated JSON files. They do not yet use the
mechanical revision graph or peer connection, and do not produce qualified PCB
fabrication packages or PDK-backed IC sign-off. The homepage and project page link
directly to each workspace and show retained browser screenshots.

The public-site check runs `tools/check_demo_freshness.py`, which warns (never fails) when a demo lacks commits from its repo's latest release, or its default branch if it has no release, that are more than 14 days old. `/status/` lists what each demo was built from.

For a local game checkout, use `python3 tools/build_demos.py emberwake --local-source /path/to/emberwake`.
Local builds record the base commit, a modified flag and a source-tree hash in `BUILD.json`; a clean clone keeps the usual commit-only provenance.
Emberwake's source contains its branded web shell and icon; the builder selects that shell, extracts its CSS/JS for the site's CSP, and omits unused splash images and editor import metadata.
`/play/*` gets its own Content-Security-Policy (WebAssembly and inline styles) in `public/_headers` and in a matching
Bunny edge rule; the rest of the site keeps the strict policy. Change both together.
`/play/fairground/*` overrides it to also allow connections to Nostr relays (`wss:`), the Algorand indexer and model
host (`https:`) and a local Ollama, and images and video from `https:`. It needs a matching Bunny edge rule too.
Bunny Storage serves unknown extensions as `application/octet-stream`, so a further edge rule sets `text/javascript` for
`*.mjs` (Pyodide's modules); browsers refuse to run module scripts with any other type.

## Proof (daily practice game)

`/play/proof/` is a daily practice game for staying technically sharp. Each episode has six stages: a narrated
scene player (browser speech, captions always on), a reading with sources, a quiz answered without AI, a judgment
call, a Python exercise that runs in the browser, and an answer in your own words. A small model on your own GPU
can coach the answer, but only after you've saved it. Streaks, XP and spaced review (1, 3, 7, 14 and 30 days) live
in localStorage.

An episode is `public/play/proof/episodes/<date>.json`, plus `<date>.solution.py` and an entry in `episodes/index.json`.
The newest episode dated on or before the visitor's local date is "today". Publish one only after this passes:

```sh
python3 tools/check_proof.py --online <date>   # structure, starter fails, reference passes, voice, live sources
python3 tools/test_proof.py <date>             # plays the episode in Chromium under the /play CSP
node --test tools/test_proof_state.mjs         # streak, XP and review rules
```

A daily cloud routine writes each episode and pushes it to a `proof/episode-<date>` branch. The **Publish Proof
episode** workflow re-runs both checks there. Only if they pass, and only if the branch touches nothing outside
`public/play/proof/episodes/`, does it squash-merge into `main` and dispatch a deploy. A failed run leaves `main`
alone; GitHub's failed-workflow email is the alert.

`harness.py` runs exercises the same way in the browser (Pyodide) and in `check_proof.py`. The game reuses
`/play/symmetry-forge/pyodide/`; `check_proof.py` fails if that copy moves. No extra CSP is needed: exercises run in
WebAssembly, and the coach's model downloads happen inside Evolve LLM's own worker.

## Evolve LLM

Evolve LLM runs GGUF language models on the visitor's GPU at `/play/evolve-llm/`, with its own
[public repository](https://github.com/anthony-firn/evolve-llm) and `/projects/evolve-llm/` case study.
A Rust engine compiled to WebAssembly drives WebGPU from a module worker. Models download directly from
Hugging Face into the browser's origin-private file system; no model files are hosted here. Models larger
than the visitor's GPU memory read the rest of their weights from that storage while they run, and models
larger than the device (Kimi K3.1 Pro, about 593 GB) are read from Hugging Face's CDN as they run, with a
capped cache in browser storage. Pi, the in-page coding agent, calls tools in each model family's own syntax.
With sharing on (off by default), visitors pass model pieces to each other over WebRTC, found through public
Nostr relays and checked against chunk hashes from github.com/anthony-firn/evolve-llm-manifests, which the
CSP's raw.githubusercontent.com and wss: sources already allow. A visitor can also pair their own devices
(Settings, then a #pair= link): the chat device keeps the first layers and the output, and the others run
the rest, passing the model's state over WebRTC. A phone can also open a computer's #remote= link (shown as a
QR code) and use it: chat and Pi on the phone, the model on the computer's GPU.

Rebuild with `python3 tools/build_demos.py evolve-llm --local-source ~/Dev/evolve-llm`. This needs Rust
with `wasm32-unknown-unknown`, `wasm-bindgen-cli` matching the project's `Cargo.lock`, Node.js and Python 3;
`wasm-opt` makes the engine smaller when installed. The build runs the project's tests first; its GPU and
model tests run only when the machine has a GPU and GGUF files in `$EVOLVE_LLM_MODELS`. `BUILD.json`
records the commit and WebAssembly hash.

`public/_headers` gives the app a scoped CSP: `'wasm-unsafe-eval'`, `worker-src 'self'`, and connections
only to `huggingface.co` and its `*.hf.co` download hosts plus, for the opt-in web search, Wikipedia,
`api.duckduckgo.com` and Jina (`r.jina.ai`, `s.jina.ai`). `tools/deploy.py` mirrors it as a Bunny edge rule
through `tools/llm_csp.py`; change both together. On Linux, Chrome exposes WebGPU only with its WebGPU and
Vulkan flags, which the page explains.

## Evolve Health

Evolve Health is the encrypted personal health record at `/play/evolve-health/`, with its own
[public repository](https://github.com/anthony-firn/evolve-health) and `/projects/evolve-health/` case study.
Records for people and pets are encrypted in the browser (Argon2id in WebAssembly plus a Secret Key,
AES-256-GCM, Ed25519, X25519) and sync through storage nodes that people run themselves; this site hosts
only the static app and no node, and stores no health data. *Explore with sample data* builds a fictional
household in the tab's memory. The share viewer is `/play/evolve-health/share/`; share keys stay in the
URL fragment.

Rebuild with `python3 tools/build_demos.py evolve-health --local-source ~/Dev/evolve-health`. The build
runs the project's Node tests (`npm ci && npm test`), copies `web/` and adds canonical links for this site.
`BUILD.json` records the commit and the Argon2id WebAssembly hash.

`public/_headers` gives the app a scoped CSP: `default-src 'none'`, `'wasm-unsafe-eval'`, Trusted Types
(`require-trusted-types-for 'script'; trusted-types evolve-health`) and `connect-src 'self' https:
http://localhost:* http://127.0.0.1:*`, because people choose their own sync nodes. `tools/deploy.py`
mirrors it as a Bunny edge rule through `tools/health_csp.py`; change both together. Its
`Referrer-Policy: no-referrer` reaches Bunny through `tools/header_parity.py`, and the page's own `<meta name="referrer">`
sets the same policy.

## Evolve Jobs

Evolve Jobs is the client-first job-search project at `/play/evolve-jobs/`, with its own
[public repository](https://github.com/anthony-firn/evolve-jobs) and `/projects/evolve-jobs/` overview.
The static browser app performs role, qualification-keyword and annual-pay comparisons with a Rust/WASM
engine, fetches public Lever employer listings directly and can exchange signed public listings over Nostr.
It caches its own assets for offline use; live discovery and applications still need network access.

The downloadable Chromium companion extension stores a private profile and resume locally and fills
supported Lever forms for explicitly enabled employers, then stops for the person's review: nothing is sent
until they click the form's own Submit button (automatic submit is a separate setting, off by default). It
refreshes jobs from the employer, caps attempts, keeps duplicate protection and stops on unknown questions,
consent controls and CAPTCHA. An optional Node worker works the same way. Neither requires an EvolveTech application backend. Qualification keywords do not
establish eligibility; the project is an early prototype tested on intercepted form fixtures, with no real
applications submitted during development. Its support link goes to `/support/`, shared by every project.

Rebuild with `python3 tools/build_demos.py evolve-jobs --local-source /path/to/evolve-jobs`.
This requires Rust with `wasm32-unknown-unknown`, Node.js 22.13+, Python 3 and Playwright Chromium.
The generated `BUILD.json` pins the source commit. Keep resumes, local profiles and application histories out of
this website repository; only the public site build and extension ZIP belong here.

`public/_headers` adds an app-specific CSP permitting the WASM engine, direct connections to
`https://api.lever.co` and user-selected `wss:` relays. `tools/deploy.py` applies the same policy to a scoped Bunny edge rule before uploading files. It derives
the URL-trigger shape from the existing Fairground policy and updates only the Evolve Jobs rule.
Bunny does not interpret Netlify’s `_headers`.

## Add a project

Evolve Inbox is the standalone open-source version of this site's mail function. Its public demo and project page use only fictional mail. The `/mail` service remains private, with credentials in Netlify and messages in the site-wide `mail` Blobs store. Rebuild the fictional demonstration with `python3 tools/build_demos.py evolve-inbox`, or pass `--local-source /path/to/evolve-inbox` for a local checkout.

The live handler is pinned under `netlify/lib/evolve-inbox/`, including its upstream commit, file hashes, license and backend tests. Update it from a committed checkout with `python3 tools/sync_inbox.py --source /path/to/evolve-inbox`, then run `npm ci` and `node --test netlify/lib/evolve-inbox/test/inbox.test.mjs`. The sync command copies only an explicit allowlist of committed code, tests and license files. The function keeps the existing `mail` store and credentials, with EvolveTech branding and domain defaults. Production deployment and public-site checks run the backend tests before publishing.

Add a case study to `PAGES` in `tools/build_pages.py` and run it, then update `public/sitemap.xml`. Then run `python3 tools/build_legal.py`, which adds each page's footer: portfolio pages (home, resume, `/projects/`, `/developers/`, `/play/take-home-check/`) link only to the short `/site-privacy/` note, and everything else, Fairground included, links the full privacy, use, reporting and security notices. Rerun it after any page build or demo sync; `tools/test_legal.py` checks both kinds. It also puts an app bar (project name, write-up, source, all projects) above the legal links of every `/play/` app, from `public/projects.json`; add a new app there. The homepage features three projects (their order is pinned by `tools/test_developer_kits.py`) and lists a few more under More work; replace an entry rather than adding one, so the page stays focused. The Work page (`public/projects/index.html`) lists the same short set; every other project goes on `public/experiments/index.html`, and `build_pages.py` points the back link of each case study listed there to /experiments/. Case studies say they were built with AI coding agents, and the homepage's How I build section explains how.
Give the project a truthful status and link to its own repository or live service when available.
Do not add invented projects as placeholders. Keep personal data, market-data caches and signed application packages out of this website repo.

## References

- [Bunny DNS records and apex flattening](https://bunny.net/docs/dns/records)
- [Bunny custom certificates](https://bunny.net/docs/cdn/ssl-setup)
- [Netlify HTTPS and custom certificates](https://docs.netlify.com/manage/domains/secure-domains-with-https/https-ssl/)
- [Lego Bunny DNS validation](https://go-acme.github.io/lego/dns/bunny/)
- [GitHub scheduled-workflow limitations](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)
- [Cloudflare Pages custom-domain reactivation limitations](https://developers.cloudflare.com/pages/configuration/custom-domains/)

## Fairground

`/play/fairground/` and the `netlify/lib/fairground/` gateway are synced builds of [fairground](https://github.com/anthony-firn/fairground), which also holds the operator tools that used to live here: run `python3 tools/sync_fairground.py --source /path/to/fairground`, then `node --test tools/test_fairground_edge.mjs`. The `netlify/edge-functions/fairground.js` wrapper is this repository's own. Its Meld settings are described in fairground's `docs/meld-integration.md`, and the optional `PAYMENTS_PILOT_IP` limits its wallet and ramp routes to one client IP during a pilot.

## Probate form helpers

`/play/probate/` explains the two petition routes and links to DE-111, DE-221, DE-226, DE-120 and DE-135.
The companion helpers are maintained in [`demos/probate/`](demos/probate/README.md). Build them with
`python3 demos/probate/build.py` and run `node --test demos/probate/tests/*.test.mjs` before publishing.
They use official PDF templates and browser-only answer storage; no personal case information is bundled.
The separate petition sources are rebuilt from their source checkouts with `tools/build_demos.py --local-source`. Do not edit only the copies in `public/play/`; those are generated outputs.


## Developer kits

The public quickstarts live at `/developers/`, with executable fictional inbox
examples and a same-origin LLM runtime example. SDK downloads are npm-compatible
tarballs or static runtime ZIPs; no package-registry publication is claimed.
`public/developers/downloads/manifest.json` records file sizes, SHA-256 checksums
and source commits. The LLM artifact separately records its reused engine commit.

Regenerate from clean, committed checkouts:

```sh
python3 tools/sync_developer_kits.py --inbox-source /path/to/evolve-inbox --llm-source /path/to/evolve-llm
python3 tools/build_developer_pages.py
python3 tools/build_pages.py
python3 tools/check_site.py
```

The sync copies only an explicit SDK allowlist and identified runtime files. It
never reads mailbox settings or private messages. The live inbox handler remains
pinned independently under `netlify/lib/evolve-inbox/`.

## Local coding connector

Evolve LLM's optional local connector is in the `companion/` directory of the [evolve-llm repository](https://github.com/anthony-firn/evolve-llm); `public/play/evolve-llm/LOCAL_BUILD.json` records its overlay, and pairing links never belong in this repository.

## Engineering case studies

The [campaign-data case study](https://www.evolvetech.dev/projects/campaign-data/) describes a dated production incident without publishing private implementation or customer records. Its [small replay](examples/campaign-freshness.py) is synthetic. The [website delivery case study](https://www.evolvetech.dev/projects/site-delivery/) links public failure records and verification checks.

From a clean checkout, `python3 tools/verify_portfolio.py` checks internal links, metadata, routing and delivery regressions, and the replay using only the Python standard library. `python3 tools/check_delivery.py --live` additionally probes each CDN over HTTPS without credentials or DNS mutations. New case-study pages are rendered with `python3 tools/build_evidence_pages.py`, with the portfolio footer. `python3 tools/record_portfolio_checks.py` records local check timings; they are not cloud deployment timings or evidence of a performance improvement.
