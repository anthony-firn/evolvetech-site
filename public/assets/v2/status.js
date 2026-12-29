// /status/: the visitor's browser checks this site and its apps, and shows the commit each app was built from.
const show = (el, ok, text) => { el.textContent = text; el.classList.add(ok ? "status-ok" : "status-bad"); };
const fresh = { cache: "no-store" };

async function responds(url, method = "HEAD", json) {
  try {
    const r = await fetch(url, { ...fresh, method });
    return r.ok && (!json || (await r.json()).status === json);
  } catch { return false; }
}

for (const row of document.querySelectorAll("[data-check]")) {
  const { check, method, json } = row.dataset;
  responds(check, json ? "GET" : method, json).then((ok) => show(row.querySelector("dd"), ok, ok ? "OK" : "Not responding"));
}

function link(href, text) {
  const a = document.createElement("a");
  a.href = href; a.textContent = text;
  return a;
}

function builtFrom(cell, build, project) {
  cell.textContent = "";
  const repo = (build?.source || "").match(/^https:\/\/github\.com\/anthony-firn\/([\w.-]+?)(?:\.git)?$/)?.[1];
  if (!repo || !/^[0-9a-f]{40}$/.test(build.commit || "")) {
    const src = project.repo || project.source;
    if (src) cell.append(link(src, "source"));
    return;
  }
  const gh = `https://github.com/anthony-firn/${repo}`;
  if (build.tag) cell.append(link(`${gh}/releases/tag/${build.tag}`, build.tag), " ");
  cell.append(link(`${gh}/commit/${build.commit}`, build.commit.slice(0, 7)));
  if (build.modified) cell.append(" + local changes");
  cell.append(" (", link(`${gh}/compare/${build.commit}...main`, "compare with main"), ")");
}

const rows = document.getElementById("status-app-rows");
const json = (url) => fetch(url, fresh).then((r) => r.json());
Promise.all([json("/projects.json"), json("/status/builds.json").catch(() => ({}))]).then(([{ projects }, builds]) => {
  for (const p of projects.filter((p) => p.demo?.startsWith("/play/"))) {
    const tr = rows.insertRow();
    tr.insertCell().append(link(p.demo, p.name));
    const up = tr.insertCell(); up.textContent = "checking";
    builtFrom(tr.insertCell(), builds[p.demo], p);
    responds(p.demo).then((ok) => show(up, ok, ok ? "OK" : "Not responding"));
  }
}).catch(() => { rows.insertRow().insertCell().textContent = "Could not load /projects.json."; });

document.getElementById("status-time").textContent = `Checked at ${new Date().toLocaleTimeString()}.`;
