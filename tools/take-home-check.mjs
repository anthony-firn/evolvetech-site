#!/usr/bin/env node
// Take-home check, command line. Scans a folder you cloned (git clone runs no repo code) without running anything in it.
// Usage: node take-home-check.mjs <folder> [--json]     Exit code: 0 nothing found, 1 findings, 2 usage error.
// The downloadable single file (public/play/take-home-check/take-home-check.mjs) is generated from this file and rules.mjs
// by tools/build_take_home_cli.mjs; do not edit that copy.
import { readdirSync, readFileSync, statSync, openSync, readSync, closeSync, readlinkSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { pathToFileURL } from "node:url";
import { LIMITS, SOURCES, clean, coverageOf, isTextPath, nodeModulesDirs, report, safeJson, scanFiles, scriptsPointInto, vendorCandidates, verdict } from "../public/play/take-home-check/rules.mjs";

function headOf(full) {
  const fd = openSync(full, "r"); const buf = Buffer.alloc(8);
  const n = readSync(fd, buf, 0, 8, 0); closeSync(fd);
  return [...buf.subarray(0, n)];
}

// Reads a folder as data. Returns { files, skipped, truncated, total, read, coverage }.
export function readFolder(root, maxFiles = LIMITS.maxFolderFiles) {
  const files = []; const skipped = []; const vendorPaths = [];
  let total = 0, read = 0, overflow = false, vendorTotal = 0, vendorCapped = false;
  const walk = (dir, inVendor) => {
    for (const e of readdirSync(dir, { withFileTypes: true })) {
      if (total >= maxFiles) { overflow = true; return; }
      if (inVendor && vendorTotal >= LIMITS.maxVendorListed) { vendorCapped = true; return; }
      const full = join(dir, e.name), rel = relative(root, full).split(sep).join("/");
      if (e.isDirectory() && e.name === ".git") continue; // git's own data: never read, not counted
      if (e.isSymbolicLink()) {
        let target = ""; try { target = readlinkSync(full); } catch { /* unreadable link */ }
        total++; files.push({ path: rel, symlink: target }); skipped.push({ path: rel, reason: "symbolic link, not followed" }); continue;
      }
      if (e.isDirectory()) { walk(full, inVendor || e.name === "node_modules"); continue; }
      if (!e.isFile()) continue;
      if (inVendor) { vendorTotal++; vendorPaths.push(rel); continue; } // counted apart: node_modules never crowds out project files
      total++;
      const size = statSync(full).size; const head = headOf(full);
      if (!isTextPath(rel)) { files.push({ path: rel, size, head }); read++; continue; }
      if (size > LIMITS.maxTextBytes) { skipped.push({ path: rel, reason: `too large to read (${Math.round(size / 1000)} KB, limit ${Math.round(LIMITS.maxTextBytes / 1000)} KB)` }); files.push({ path: rel, size, head }); continue; }
      files.push({ path: rel, size, head, text: readFileSync(join(root, ...rel.split("/")), "utf8") }); read++;
    }
  };
  walk(root, false);
  if (vendorCapped) skipped.push({ path: "(node_modules)", reason: `more than ${LIMITS.maxVendorListed} files listed; the rest were not counted` });
  if (overflow) skipped.push({ path: "(rest of the folder)", reason: `more than ${maxFiles} files; the rest were not read` });
  // Committed node_modules: read only what the project's own files load, up to three levels, and report the directory.
  const vendorRead = new Map(); const have = new Set();
  let round = files.filter((f) => f.text !== undefined);
  for (let depth = 0; depth < 3 && round.length; depth++) {
    const next = [];
    for (const p of vendorCandidates(round, vendorPaths, have)) {
      have.add(p);
      const full = join(root, ...p.split("/"));
      try {
        if (statSync(full).size > LIMITS.maxTextBytes) { skipped.push({ path: p, reason: "too large to read" }); continue; }
        const f = { path: p, vendor: true, text: readFileSync(full, "utf8") }; files.push(f); next.push(f); read++;
      } catch { skipped.push({ path: p, reason: "could not be read" }); }
    }
    round = next;
  }
  for (const { dir, count } of nodeModulesDirs(vendorPaths)) {
    const n = [...have].filter((p) => p.startsWith(dir + "/")).length;
    files.push({ path: dir, vendorDir: { count, read: n, committed: false, scripted: scriptsPointInto(files, dir) } });
    if (count - n > 0) skipped.push({ path: dir, reason: `node_modules: ${count - n} of ${count} files not read` });
    vendorRead.set(dir, n);
  }
  const truncated = [];
  total += vendorTotal;
  return { files, skipped, truncated, total, read, coverage: coverageOf({ read, total, skipped, truncated, mode: "folder" }) };
}

function main(argv) {
  const json = argv.includes("--json");
  const dir = argv.find((a) => !a.startsWith("--"));
  if (!dir) { console.error("usage: node take-home-check.mjs <folder> [--json]"); return 2; }
  let st; try { st = statSync(dir); } catch { st = null; }
  if (!st || !st.isDirectory()) { console.error(`not a folder: ${clean(dir)}`); return 2; }
  const { files, skipped, coverage } = readFolder(dir);
  const findings = scanFiles(files);
  const v = verdict(findings, coverage);
  if (json) { console.log(safeJson({ verdict: v, findings, skipped, coverage, filesScanned: coverage.read }, 2)); return findings.length ? 1 : 0; }
  const p = (s) => console.log(s.split("\n").map(clean).join("\n"));
  p(`Read ${coverage.read} of ${coverage.total} files in ${dir} (nothing was run or uploaded).\n`);
  p(v.headline + "\n" + v.body + "\n");
  for (const { rule, list, severity } of report(findings)) {
    p(`[${severity.toUpperCase()}] ${rule.title}  (${rule.id})\n  Why: ${rule.why}`);
    for (const f of list) p(`  - ${f.severity} ${f.path}${f.line ? ":" + f.line : ""}  ${f.snippet}${f.detail ? "  [" + f.detail + "]" : ""}`);
    p("  More: " + rule.docs.map((d) => d.url).join(" "));
    p("");
  }
  for (const s of skipped) p(`Not read: ${s.path} (${s.reason})`);
  p("Run unknown code only in a disposable VM or container with no credentials, no SSH keys and no wallet.");
  p("Report a fake recruiter: the platform where they contacted you, https://github.com/contact/report-abuse for the repo, and https://reportfraud.ftc.gov/ (US) or https://www.ic3.gov/ (FBI).");
  p("Sources:\n" + SOURCES.map((s) => `  ${s.title}\n  ${s.url}`).join("\n"));
  return findings.length ? 1 : 0;
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) process.exitCode = main(process.argv.slice(2));
