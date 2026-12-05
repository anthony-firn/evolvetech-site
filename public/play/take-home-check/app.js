// Take-home check page. Repo content is untrusted: it only ever reaches the page through textContent.
import { LIMITS, RULES, SOURCES, clean, coverageOf, isTextPath, isVendor, limitText, nodeModulesDirs, parseGithubUrl, pickFiles, report, resolveRef, scanFiles, scriptTargets, scriptsPointInto, vendorCandidates, verdict } from "./rules.mjs";

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) { if (k === "text") n.textContent = v; else if (k === "class") n.className = v; else n.setAttribute(k, v); }
  for (const kid of kids) n.append(kid);
  return n;
};
const say = (t) => { $("status").textContent = t; };
const safeUrl = (u) => (/^https:\/\//.test(u) ? u : "#");
const link = (d) => el("a", { href: safeUrl(d.url), rel: "noopener noreferrer", text: d.title });

class Stop extends Error {}

function show(findings, cov, note) {
  const v = verdict(findings, cov);
  $("results").hidden = false;
  const box = $("verdict"); box.replaceChildren(el("strong", { text: v.headline }), el("span", { text: v.body }));
  if (note) box.append(el("p", { class: "scanned", text: note }));
  box.dataset.level = v.level;
  const out = $("findings"); out.replaceChildren();
  for (const { rule, list, severity } of report(findings)) {
    const d = el("details", { class: "rule" }); if (severity === "high") d.open = true;
    d.append(el("summary", {}, el("span", { class: "sev " + severity, text: severity }), el("span", { text: `${rule.title} (${list.length})` })));
    d.append(el("p", { class: "why", text: rule.why }));
    const ul = el("ul", { class: "hits" });
    for (const f of list) {
      const li = el("li", {}, el("span", { class: "where", text: `${f.path}${f.line ? ":" + f.line : ""}` }));
      if (f.detail) li.append(el("span", { class: "detail", text: "  " + f.detail }));
      li.append(el("pre", { class: "snip", text: f.snippet }));
      ul.append(li);
    }
    d.append(ul);
    const docs = el("p", { class: "docs" }); for (const doc of rule.docs) docs.append(link(doc));
    d.append(docs); out.append(d);
  }
  const sk = $("skipped"); sk.replaceChildren();
  for (const [title, list] of [["Cut short (only the start was read)", cov.truncated], ["Not read", cov.skipped]]) {
    if (!list.length) continue;
    sk.append(el("h3", { text: `${title} (${list.length})` }));
    const ul = el("ul"); for (const s of list.slice(0, 60)) ul.append(el("li", { text: `${clean(s.path)}: ${s.reason}` }));
    if (list.length > 60) ul.append(el("li", { text: `and ${list.length - 60} more` }));
    sk.append(ul);
  }
  $("results").scrollIntoView({ block: "start" });
}

// ---- GitHub path
function limitMessage(res) {
  const reset = Number(res.headers.get("x-ratelimit-reset"));
  const when = reset ? ` It resets around ${new Date(reset * 1000).toLocaleTimeString()}.` : "";
  return `GitHub stopped the scan: the anonymous limit of 60 requests an hour for your network is used up.${when} Clone the repo and use the folder option instead, which has no limit.`;
}
async function api(url, missing) {
  const res = await fetch(url, { headers: { Accept: "application/vnd.github+json" }, referrerPolicy: "no-referrer" });
  if (res.status === 403 || res.status === 429) throw new Stop(limitMessage(res));
  if (res.status === 404 || res.status === 422) throw new Stop(missing || "GitHub says that repository does not exist or is private. Only public repos can be read here; for a private one, clone it and use the folder option.");
  if (!res.ok) throw new Stop(`GitHub answered ${res.status}. Try again later or use the folder option.`);
  return { json: await res.json(), left: res.headers.get("x-ratelimit-remaining") };
}
const seg = (p) => p.split("/").map(encodeURIComponent).join("/");
const rawUrl = (o, r, sha, p) => `https://raw.githubusercontent.com/${o}/${r}/${sha}/${seg(p)}`;

async function scanGithub(input) {
  const gh = parseGithubUrl(input);
  if (gh.error) throw new Stop(gh.error);
  const { owner, repo } = gh;
  let ref = null, subpath = "", left = null;
  if (gh.rest.length > 1) {
    say("Working out which branch your link names…");
    const first = encodeURIComponent(gh.rest[0]);
    const [heads, tags] = await Promise.all(["heads", "tags"].map((k) => api(`https://api.github.com/repos/${owner}/${repo}/git/matching-refs/${k}/${first}`)));
    ({ ref, subpath } = resolveRef(gh.rest, [...heads.json, ...tags.json].map((r) => String(r.ref).replace(/^refs\/(heads|tags)\//, ""))));
  } else if (gh.rest.length === 1) ref = gh.rest[0];
  if (!ref) {
    say("Reading the repository details…");
    ref = (await api(`https://api.github.com/repos/${owner}/${repo}`)).json.default_branch;
  }
  say("Reading the commit…");
  const { json: commit } = await api(`https://api.github.com/repos/${owner}/${repo}/commits/${seg(ref)}`, `GitHub has no branch, tag or commit called ${clean(ref)} in that repository.`);
  const sha = String(commit.sha);
  if (!/^[0-9a-f]{40}$/.test(sha)) throw new Stop("GitHub returned an unexpected commit.");
  say("Reading the file list…");
  const { json: tree, left: l2 } = await api(`https://api.github.com/repos/${owner}/${repo}/git/trees/${sha}?recursive=1`);
  left = l2;
  const skipped = [], truncated = [];
  if (tree.truncated) skipped.push({ path: "(whole repository)", reason: "GitHub returned a partial file list because the repo is very large" });
  const entries = tree.tree.filter((t) => t.type === "blob").map((t) => ({ path: t.path, size: t.size || 0, type: "blob", mode: t.mode }));
  const sizes = new Map(entries.map((e) => [e.path, e.size]));
  const plan = pickFiles(entries);
  skipped.push(...plan.skipped);
  const texts = new Map(); let rawStopped = false; const failed = new Set();
  const fetchOne = async (path) => {
    if (rawStopped || texts.has(path)) return;
    const res = await fetch(rawUrl(owner, repo, sha, path), { referrerPolicy: "no-referrer" });
    if (res.status === 429) { rawStopped = true; return; }
    if (!res.ok) { failed.add(path); skipped.push({ path, reason: `could not be fetched (${res.status})` }); return; }
    const text = await res.text();
    if (text.length > LIMITS.maxTextBytes) truncated.push({ path, reason: `only the first ${Math.round(LIMITS.maxTextBytes / 1000)} KB of ${Math.round(text.length / 1000)} KB were read` });
    texts.set(path, text.slice(0, LIMITS.maxTextBytes));
  };
  const batch = async (paths) => {
    let done = 0;
    const queue = [...paths];
    await Promise.all(Array.from({ length: 6 }, async () => { for (let p; (p = queue.shift()); ) { await fetchOne(p); say(`Reading files… ${++done} of ${paths.length}`); } }));
  };
  const wanted = [...plan.fetch];
  await batch(plan.fetch);
  // Files that package.json scripts, main and bin point to.
  const extra = [];
  for (const [path, text] of texts) {
    if (/(^|\/)package\.json$/.test(path)) for (const t of scriptTargets(text, path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "")) if (sizes.has(t) && !texts.has(t) && !extra.includes(t)) extra.push(t);
  }
  const targets = [];
  for (const t of extra) {
    if (sizes.get(t) > LIMITS.githubFileBytes) skipped.push({ path: t, reason: `too large to read (${Math.round(sizes.get(t) / 1000)} KB, limit ${Math.round(LIMITS.githubFileBytes / 1000)} KB)` });
    else if (targets.length >= LIMITS.githubTargetFiles) skipped.push({ path: t, reason: `file budget reached (${LIMITS.githubTargetFiles} script targets)` });
    else targets.push(t);
  }
  wanted.push(...targets);
  if (targets.length) await batch(targets);
  // Committed node_modules that the project loads, up to three levels.
  const allPaths = entries.map((e) => e.path); const vendorRead = new Set();
  let round = [...texts].map(([path, text]) => ({ path, text }));
  for (let depth = 0; depth < 3 && round.length && vendorRead.size < LIMITS.githubVendorFiles; depth++) {
    const cands = vendorCandidates(round, allPaths, new Set([...texts.keys(), ...vendorRead]), LIMITS.githubVendorFiles - vendorRead.size)
      .filter((p) => (sizes.get(p) || 0) <= LIMITS.githubFileBytes);
    if (!cands.length) break;
    cands.forEach((p) => vendorRead.add(p)); wanted.push(...cands);
    await batch(cands);
    round = cands.filter((p) => texts.has(p)).map((path) => ({ path, text: texts.get(path) }));
  }
  if (rawStopped) {
    for (const p of wanted) if (!texts.has(p) && !failed.has(p)) skipped.push({ path: p, reason: "raw.githubusercontent.com rate limit reached before this file was read" });
    skipped.push({ path: "(remaining files)", reason: "raw.githubusercontent.com rate limit reached; scan is incomplete" });
  }
  const files = [...texts].map(([path, text]) => ({ path, text, size: text.length, ...(vendorRead.has(path) ? { vendor: true } : {}) }));
  for (const b of plan.binaries) files.push({ path: b.path, size: b.size });
  for (const p of plan.symlinks) { files.push({ path: p, symlink: "" }); skipped.push({ path: p, reason: "symbolic link; its target was not followed" }); }
  for (const { dir, count } of plan.vendorDirs) {
    const n = [...texts.keys()].filter((p) => p.startsWith(dir + "/")).length;
    files.push({ path: dir, vendorDir: { count, read: n, committed: true } });
    if (count - n > 0) skipped.push({ path: dir, reason: `committed node_modules: ${count - n} of ${count} files not read` });
  }
  const cov = coverageOf({ read: texts.size, total: plan.total, skipped, truncated, mode: "github" });
  const findings = scanFiles(files);
  const sub = subpath ? ` Your link points at the folder ${clean(subpath)}. Scanning one folder is not supported, so the whole repository was scanned.` : "";
  say(`Done. ${left !== null && left !== undefined ? left + " GitHub requests left this hour. " : ""}Nothing was uploaded; only the repository address went to GitHub.`);
  show(findings, cov, `Scanned ${clean(owner)}/${clean(repo)} at ${clean(ref)} (commit ${sha.slice(0, 7)}). Read ${cov.read} of ${cov.total} files (setup, config and entry files).${sub}`);
}

// ---- Local folder path
async function scanFolder(list) {
  const all = Array.from(list);
  if (!all.length) return;
  const files = []; const skipped = []; const vendor = new Map();
  let total = 0, read = 0, n = 0;
  const relOf = (f) => { const parts = (f.webkitRelativePath || f.name).split("/"); parts.shift(); return parts.join("/") || f.name; };
  const entries = [];
  for (const f of all) {
    const path = relOf(f);
    if (inDirPath(path, ".git")) continue;
    total++;
    if (isVendor(path)) vendor.set(path, f); else entries.push([path, f]);
  }
  for (const [path, f] of entries.slice(0, LIMITS.maxFolderFiles)) {
    say(`Reading files… ${++n} of ${entries.length}`);
    const head = [...new Uint8Array(await f.slice(0, 8).arrayBuffer())];
    if (!isTextPath(path)) { files.push({ path, size: f.size, head }); read++; continue; }
    if (f.size > LIMITS.maxTextBytes) { skipped.push({ path, reason: `too large to read (${Math.round(f.size / 1000)} KB, limit ${Math.round(LIMITS.maxTextBytes / 1000)} KB)` }); files.push({ path, size: f.size, head }); continue; }
    files.push({ path, size: f.size, head, text: await f.text() }); read++;
  }
  if (entries.length > LIMITS.maxFolderFiles) skipped.push({ path: "(rest of the folder)", reason: `more than ${LIMITS.maxFolderFiles.toLocaleString("en-US")} files; the rest were not read` });
  // Committed node_modules that the project loads, up to three levels.
  const vendorPaths = [...vendor.keys()]; const have = new Set();
  let round = files.filter((f) => f.text !== undefined);
  for (let depth = 0; depth < 3 && round.length; depth++) {
    const next = [];
    for (const p of vendorCandidates(round, vendorPaths, have)) {
      have.add(p); const f = vendor.get(p);
      if (f.size > LIMITS.maxTextBytes) { skipped.push({ path: p, reason: "too large to read" }); continue; }
      const file = { path: p, vendor: true, text: await f.text(), size: f.size }; files.push(file); next.push(file); read++;
    }
    round = next;
  }
  for (const { dir, count } of nodeModulesDirs(vendorPaths)) {
    const m = [...have].filter((p) => p.startsWith(dir + "/")).length;
    files.push({ path: dir, vendorDir: { count, read: m, committed: false, scripted: scriptsPointInto(files, dir) } });
    if (count - m > 0) skipped.push({ path: dir, reason: `node_modules: ${count - m} of ${count} files not read` });
  }
  const cov = coverageOf({ read, total, skipped, truncated: [], mode: "folder" });
  const findings = scanFiles(files);
  say("Done. Everything was read on this device. Nothing was uploaded.");
  show(findings, cov, `Read ${read} of ${total} files in the folder you chose.`);
}
const inDirPath = (p, d) => p === d || p.startsWith(d + "/") || p.includes("/" + d + "/");

async function guarded(job, button) {
  if (button) button.disabled = true;
  // Never leave an earlier result (a clean one, say) on screen while a new scan runs or after it fails.
  $("results").hidden = true; $("verdict").replaceChildren(); $("findings").replaceChildren(); $("skipped").replaceChildren(); delete $("verdict").dataset.level;
  try { await job(); }
  catch (e) { say(e instanceof Stop ? e.message : "The scan failed: " + (e && e.message ? e.message : "unknown error") + ". If this was the GitHub path, check your connection or use the folder option."); }
  finally { if (button) button.disabled = false; }
}

$("gh-form").addEventListener("submit", (e) => { e.preventDefault(); guarded(() => scanGithub($("gh-url").value), $("gh-go")); });
$("folder").addEventListener("change", (e) => guarded(() => scanFolder(e.target.files)));

for (const n of document.querySelectorAll("[data-limit]")) if (n.dataset.limit in limitText) n.textContent = String(limitText[n.dataset.limit]);
const rules = $("rules");
for (const r of RULES) rules.append(el("li", {}, el("strong", { text: r.title + ". " }), el("span", { text: r.why })));
const src = $("source-list");
for (const s of SOURCES) src.append(el("li", {}, link(s)));
