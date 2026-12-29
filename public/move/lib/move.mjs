// One-time move of an Evolve app's browser-only data from www.evolvetech.dev to the app's own host.
//
// The page at the old address (/move/<app>/ on www) opens /move/<app>/receive/ on the new host in a window. The two
// talk only to each other: every message is sent to, and accepted from, one exact origin and one window. The data is
// copied as stored (the app's localStorage keys and IndexedDB databases), so sealed keyrings stay sealed and nothing
// is decrypted. The new host refuses if it already holds different data for this app (the same data, byte for byte,
// is an earlier move whose answer was lost), reads back what it stored and compares a SHA-256 digest. The old address
// reads its own data again, and only if that still matches does it record that the move happened, with the digest.
// The old copy is never deleted. Once the new host is live, the old address forwards a browser with nothing to move,
// or one whose data there is still exactly what it moved; any other browser is shown the move page.
import { APP_HOSTS, SITE } from './config.mjs';

export const PROTOCOL = 'evolve-move/1';
const MARKER = 'evolve-move:';  // localStorage key prefix on www: { to, at, digest } once a move was checked.

// What each app keeps in the browser. Other tools share www's origin, so only these are read, copied or counted.
// tools/test_move.mjs checks these names against the apps' own code.
export const STORAGE = {
  'evolve-drive': { localStorage: ['evd.', 'evolve-grid.'], databases: { prefixes: ['evd-local-'], hint: ['evd.localAccount', 'evd-local-'] } },
  'evolve-health': { localStorage: [], databases: { names: ['evolve-health', 'evolve-health-relay'] } },
};
const NAMES = { 'evolve-drive': 'Evolve Drive', 'evolve-health': 'Evolve Health' };

export class MoveError extends Error {
  constructor(code, message) { super(message); this.code = code; }
}

// ---- reading and writing one app's storage ----

const request = (r) => new Promise((resolve, reject) => { r.onsuccess = () => resolve(r.result); r.onerror = () => reject(r.error); });
const finished = (tx) => new Promise((resolve, reject) => {
  tx.oncomplete = () => resolve(); tx.onerror = () => reject(tx.error); tx.onabort = () => reject(tx.error || new Error('aborted'));
});

/** Opens a database only if it exists: a plain open() would create an empty one. */
function openExisting(idb, name) {
  return new Promise((resolve, reject) => {
    const r = idb.open(name);
    r.onupgradeneeded = (event) => { if (event.oldVersion === 0) r.transaction.abort(); };
    r.onsuccess = () => resolve(r.result);
    r.onerror = (event) => {
      if (r.error?.name !== 'AbortError') return reject(r.error);
      event.preventDefault();
      resolve(null);
    };
    r.onblocked = () => reject(new MoveError('busy', 'Close every other tab of this app, then try again.'));
  });
}

async function databaseNames(spec, idb, ls) {
  const names = new Set(spec.databases.names || []);
  const prefixes = spec.databases.prefixes || [];
  if (prefixes.length && typeof idb.databases === 'function') {
    for (const { name } of await idb.databases()) if (prefixes.some((p) => name.startsWith(p))) names.add(name);
  }
  if (spec.databases.hint) {  // Browsers without indexedDB.databases(): the app names its database in localStorage.
    const [key, prefix] = spec.databases.hint;
    const id = ls.getItem(key);
    if (id) names.add(prefix + id);
  }
  return [...names].sort();
}

async function readDatabase(idb, name) {
  const db = await openExisting(idb, name);
  if (!db) return null;
  try {
    const storeNames = [...db.objectStoreNames].sort();
    if (!storeNames.length) return { name, version: db.version, stores: [] };
    const tx = db.transaction(storeNames, 'readonly');  // One transaction: a consistent copy of the whole database.
    const pending = storeNames.map((storeName) => {
      const store = tx.objectStore(storeName);
      const indexes = [...store.indexNames].sort().map((indexName) => {
        const index = store.index(indexName);
        return { name: indexName, keyPath: index.keyPath, unique: index.unique, multiEntry: index.multiEntry };
      });
      return { name: storeName, keyPath: store.keyPath, autoIncrement: store.autoIncrement, indexes,
        keys: request(store.getAllKeys()), values: request(store.getAll()) };
    });
    await finished(tx);
    const stores = [];
    for (const { keys, values, ...store } of pending) {
      const [k, v] = [await keys, await values];  // Both in primary-key order, so they pair up.
      stores.push({ ...store, records: k.map((key, i) => [key, v[i]]) });
    }
    return { name, version: db.version, stores };
  } finally { db.close(); }
}

/** This app's data on this origin: { localStorage: [[key, value]], databases: [...] }, sorted, for copying and digests. */
export async function snapshot(app, { idb = globalThis.indexedDB, ls = globalThis.localStorage } = {}) {
  const spec = STORAGE[app];
  const local = [];
  for (let i = 0; i < ls.length; i++) {
    const key = ls.key(i);
    if (spec.localStorage.some((p) => key.startsWith(p))) local.push([key, ls.getItem(key)]);
  }
  local.sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  const databases = [];
  for (const name of await databaseNames(spec, idb, ls)) {
    const db = await readDatabase(idb, name);
    if (db) databases.push(db);
  }
  return { localStorage: local, databases };
}

export const isEmpty = (snap) => !snap.localStorage.length && !snap.databases.length;

/** How much of this app's data is on this origin, as counts(), without reading any stored value. */
export async function present(app, { idb = globalThis.indexedDB, ls = globalThis.localStorage } = {}) {
  const spec = STORAGE[app];
  const found = { settings: 0, databases: 0, records: 0 };
  for (let i = 0; i < ls.length; i++) if (spec.localStorage.some((p) => ls.key(i).startsWith(p))) found.settings++;
  for (const name of await databaseNames(spec, idb, ls)) {
    const db = await openExisting(idb, name);
    if (!db) continue;
    found.databases++;
    try {
      const storeNames = [...db.objectStoreNames];
      if (!storeNames.length) continue;
      const tx = db.transaction(storeNames, 'readonly');
      const pending = storeNames.map((storeName) => request(tx.objectStore(storeName).count()));
      await finished(tx);
      for (const n of pending) found.records += await n;
    } finally { db.close(); }
  }
  return found;
}

const hostOf = (origin) => { try { return new URL(origin).host; } catch { return String(origin); } };
/** Why a move was refused, and the one way on. The new address never overwrites data it holds. */
export const existingMessage = (name, host) => `This browser already has different ${name} data at ${host}, so nothing `
  + 'was copied and nothing changed at either address. Open both addresses to see which copy you need. To replace the '
  + `copy at ${host} with this one, remove the stored data for ${host} in your browser's site settings (this deletes `
  + 'it there), then move again.';

async function writeDatabase(idb, db) {
  // Schema and records go in the upgrade transaction that creates the database, so a failure leaves no database.
  const r = idb.open(db.name, db.version);
  r.onupgradeneeded = (event) => {
    if (event.oldVersion !== 0) { r.transaction.abort(); return; }
    for (const store of db.stores) {
      const created = r.result.createObjectStore(store.name, { keyPath: store.keyPath, autoIncrement: store.autoIncrement });
      for (const index of store.indexes) created.createIndex(index.name, index.keyPath, { unique: index.unique, multiEntry: index.multiEntry });
      // Explicit keys, also for auto-increment stores: their key generator continues after the highest one.
      for (const [key, value] of store.records) store.keyPath === null ? created.put(value, key) : created.put(value);
    }
  };
  (await request(r)).close();
}

/** Writes a snapshot into this origin. Refuses, changing nothing, if any of this app's data is already here.
 *  Returns what it created, so that undo() can remove exactly that. */
export async function restore(app, snap, { idb = globalThis.indexedDB, ls = globalThis.localStorage } = {}) {
  const here = await snapshot(app, { idb, ls });
  const clash = !isEmpty(here) || (await Promise.all(snap.databases.map(async ({ name }) => {
    const db = await openExisting(idb, name);
    db?.close();
    return !!db;
  }))).some(Boolean);
  if (clash) throw new MoveError('existing', existingMessage(NAMES[app], globalThis.location?.host ?? 'the new address'));
  const created = { keys: [], databases: [] };
  try {
    for (const [key, value] of snap.localStorage) { ls.setItem(key, value); created.keys.push(key); }
    for (const db of snap.databases) { await writeDatabase(idb, db); created.databases.push(db.name); }
  } catch (error) {
    await undo(created, { idb, ls });
    throw error;
  }
  return created;
}

/** Removes a copy restore() made here, but only while this origin still holds exactly what was stored (`digest`, read
 *  back after storing). If anything was written since, such as by the app open in another tab, everything stays in
 *  place. Returns whether it removed the copy. */
export async function discard(app, { created, digest: storedDigest }, { idb = globalThis.indexedDB, ls = globalThis.localStorage } = {}) {
  if ((await digest(await snapshot(app, { idb, ls }))).hex !== storedDigest) return false;
  await undo(created, { idb, ls });
  return true;
}

/** Removes what restore() created here (the new address only; it was empty before). */
export async function undo(created, { idb = globalThis.indexedDB, ls = globalThis.localStorage } = {}) {
  for (const key of created.keys) ls.removeItem(key);
  for (const name of created.databases) await request(idb.deleteDatabase(name)).catch(() => {});
}

// ---- digest: one encoding for every value IndexedDB can hold here, so equal data gives equal bytes ----

const f64 = (n) => { const b = new Uint8Array(8); new DataView(b.buffer).setFloat64(0, n); return b; };
const text = new TextEncoder();

function encode(value, out) {
  const tag = (t) => out.push(text.encode(t));
  if (value === undefined) return tag('u');
  if (value === null) return tag('n');
  switch (typeof value) {
    case 'boolean': return tag(value ? 'T' : 'F');
    case 'number': tag('d'); return out.push(f64(value));  // The stored bits: 0 and -0, every NaN alike.
    case 'bigint': tag('i'); return encode(String(value), out);
    case 'string': {  // UTF-16 code units exactly, so unpaired surrogates stay distinct.
      const units = new Uint16Array(value.length);
      for (let i = 0; i < value.length; i++) units[i] = value.charCodeAt(i);
      tag('s'); out.push(f64(value.length)); return out.push(new Uint8Array(units.buffer));
    }
    default: break;
  }
  const type = Object.prototype.toString.call(value).slice(8, -1);
  if (type === 'Date') { tag('D'); return out.push(f64(value.getTime())); }
  if (type === 'ArrayBuffer') { tag('A'); out.push(f64(value.byteLength)); return out.push(new Uint8Array(value)); }
  if (ArrayBuffer.isView(value)) {
    tag(`V${type}:`); out.push(f64(value.byteLength));
    return out.push(new Uint8Array(value.buffer, value.byteOffset, value.byteLength));
  }
  if (Array.isArray(value)) { tag('['); out.push(f64(value.length)); for (let i = 0; i < value.length; i++) encode(value[i], out); return undefined; }
  if (type === 'Map') { tag('M'); out.push(f64(value.size)); for (const [k, v] of value) { encode(k, out); encode(v, out); } return undefined; }
  if (type === 'Set') { tag('S'); out.push(f64(value.size)); for (const v of value) encode(v, out); return undefined; }
  if (type === 'Boolean' || type === 'Number' || type === 'String' || type === 'BigInt') { tag(`W${type}:`); return encode(value.valueOf(), out); }
  if (type === 'RegExp') { tag('R'); encode(value.source, out); return encode(value.flags, out); }
  if (type === 'Object') {
    const keys = Object.keys(value).sort();
    tag('{'); out.push(f64(keys.length));
    for (const key of keys) { encode(key, out); encode(value[key], out); }
    return undefined;
  }
  throw new MoveError('unsupported', `This app stores a value of a kind this page cannot check (${type}), so nothing was moved.`);
}

/** Hex SHA-256 over the canonical encoding of a snapshot, and its size in bytes. */
export async function digest(snap) {
  const parts = [];
  encode(snap, parts);
  const size = parts.reduce((n, p) => n + p.byteLength, 0);
  const all = new Uint8Array(size);
  let at = 0;
  for (const p of parts) { all.set(p, at); at += p.byteLength; }
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', all));
  return { hex: [...hash].map((b) => b.toString(16).padStart(2, '0')).join(''), size };
}

export const counts = (snap) => ({
  settings: snap.localStorage.length,
  databases: snap.databases.length,
  records: snap.databases.reduce((n, db) => n + db.stores.reduce((m, s) => m + s.records.length, 0), 0),
});

// ---- messages ----

/** A message is acted on only from the one window and the one exact origin this page is talking to. */
export const accepted = (event, { origin, source }) => event.origin === origin && event.source === source && !!source
  && typeof event.data === 'object' && event.data !== null && event.data.protocol === PROTOCOL && typeof event.data.step === 'string';

export function target(app, hosts = APP_HOSTS) {
  const entry = hosts.find((h) => h.app === app && h.kind === 'static');
  return entry && STORAGE[app] ? { ...entry, origin: `https://${entry.host}` } : null;
}

// ---- the two pages ----

function page(root) {
  const status = root.querySelector('[data-status]');
  const actions = root.querySelector('[data-actions]');
  const say = (...lines) => { status.replaceChildren(...lines.map((line) => Object.assign(document.createElement('p'), { textContent: line }))); };
  const clear = () => actions.replaceChildren();
  const link = (label, href) => { const a = Object.assign(document.createElement('a'), { textContent: label, href }); actions.append(a); return a; };
  const button = (label, onclick) => { const b = Object.assign(document.createElement('button'), { type: 'button', textContent: label }); b.addEventListener('click', onclick); actions.append(b); return b; };
  return { say, clear, link, button };
}

const plural = (n, one) => `${n.toLocaleString('en-US')} ${one}${n === 1 ? '' : 's'}`;
const describe = (c) => `${plural(c.records, 'record')} in ${plural(c.databases, 'database')} and ${plural(c.settings, 'setting')}`;

async function sendPage(app, to, ui) {
  const name = NAMES[app];
  const appAddress = to.origin + to.path;
  const onward = appAddress + location.hash;  // The fragment carries share and invite links; it never reaches a server.
  if (location.origin !== SITE) {
    ui.say(`This page moves ${name} data away from ${SITE}. Open it there.`);
    ui.link('Open the move page at the old address', `${SITE}/move/${app}/`);
    return;
  }
  if (to.stage === 'off') {
    ui.say(`${name} has not moved yet. Nothing to do.`);
    ui.link(`Open ${name}`, to.path);
    return;
  }
  const marker = (() => { try { const m = JSON.parse(localStorage.getItem(MARKER + app)); return typeof m?.digest === 'string' ? m : null; } catch { return null; } })();
  const found = await present(app);  // Counts only: values are read when the person presses Move.
  if (!found.settings && !found.databases) {
    if (to.stage === 'live') { location.replace(onward); return; }
    ui.say(`This browser has no ${name} data at the old address, so there is nothing to move.`);
    ui.link(`Open ${name} at ${to.host}`, onward);
    return;
  }
  // A browser that moved before is sent on only if its data here is still exactly what it moved, so data saved here
  // after the move is never left behind unseen. That needs one full read, in browsers that have moved only.
  const changed = !!marker && (await digest(await snapshot(app))).hex !== marker.digest;
  if (marker && !changed && to.stage === 'live') { location.replace(onward); return; }
  const when = marker && new Date(marker.at).toLocaleString();
  const intro = !marker
    ? [`${name} now lives at ${to.host}. This browser has ${name} data at the old address: ${describe(found)}.`,
       'Move my data copies it to the new address as it is stored, still locked with your passphrase, and checks the copy. Nothing is deleted here.']
    : changed
      ? [`This browser moved its ${name} data to ${hostOf(marker.to)} on ${when}, but the data here at the old address has changed since then: ${describe(found)}.`,
         `Move again copies this newer data if ${to.host} holds no ${name} data in this browser; it never overwrites data there. Nothing is deleted here.`]
      : [`Moved to ${hostOf(marker.to)} on ${when}. The copy in this browser at the old address is still here, unchanged since.`];
  ui.say(...intro);
  ui.clear();
  ui.button(marker ? 'Move again' : 'Move my data', () => send(app, to, ui, onward));
  ui.link(`Open ${name} at ${to.host}`, onward);
}

function send(app, to, ui, onward) {
  const name = NAMES[app];
  const popup = window.open(`${to.origin}/move/${app}/receive/`, `evolve-move-${app}`);
  if (!popup) { ui.say('Your browser blocked the new window. Allow pop-ups for this page, then press the button again.'); return; }
  ui.clear();
  ui.say(`Waiting for ${to.host} to answer in the new window...`);
  let sent = null;
  let checking = false;
  const stop = () => { removeEventListener('message', listen); clearInterval(watch); };
  const fail = (...lines) => { stop(); ui.say(...lines, 'Nothing was marked as moved, and the move changed nothing here.'); ui.button('Try again', () => send(app, to, ui, onward)); };
  const watch = setInterval(() => { if (popup.closed) fail('The new window was closed before the move finished.'); }, 1000);
  async function listen(event) {
    if (!accepted(event, { origin: to.origin, source: popup })) return;
    const { step } = event.data;
    try {
      if (step === 'ready' && !sent) {
        const snap = await snapshot(app);  // Read now, after the new address answered, so the copy is current.
        sent = { ...(await digest(snap)), counts: counts(snap) };
        popup.postMessage({ protocol: PROTOCOL, step: 'data', app, snapshot: snap, digest: sent.hex }, to.origin);
        ui.say(`Sent ${describe(sent.counts)}. Confirm in the new window.`);
      } else if (step === 'stored' && sent && !checking) {
        checking = true;
        if (event.data.digest !== sent.hex) { fail('The copy at the new address did not match this one.'); return; }
        // Read again: the app, open in another tab, may have saved here while the copy was being made.
        if ((await digest(await snapshot(app))).hex !== sent.hex) {
          popup.postMessage({ protocol: PROTOCOL, step: 'discard', app }, to.origin);
          fail(`Your ${name} data here changed while it was being moved. ${to.host} removes the copy it just made, unless ${name} has saved there since; its window says which.`,
            `Close every other tab of ${name} at the old address, then try again.`);
          return;
        }
        localStorage.setItem(MARKER + app, JSON.stringify({ to: to.origin, at: new Date().toISOString(), digest: sent.hex }));
        popup.postMessage({ protocol: PROTOCOL, step: 'done', app }, to.origin);
        stop();
        ui.say(`Moved and checked: ${describe(sent.counts)} now at ${to.host}.`,
          'The copy in this browser at the old address is kept. Use the new address from now on.');
        ui.clear();
        ui.link(`Open ${name} at ${to.host}`, onward);
      } else if (step === 'refused') {
        fail(String(event.data.message || 'The new address refused the copy.').slice(0, 600));
      }
    } catch (error) {
      fail(error instanceof MoveError ? error.message : `The move stopped: ${error?.message || error}`);
    }
  }
  addEventListener('message', listen);
}

async function receivePage(app, from, ui) {
  const name = NAMES[app];
  const opener = window.opener;
  if (location.origin !== from.origin || from.stage === 'off') {
    ui.say(`This page receives ${name} data at ${from.origin} only, once ${name} has moved there.`);
    return;
  }
  if (!opener) {
    ui.say(`Open this page with the Move my data button at the old address.`);
    ui.link('Go to the old address', `${SITE}/move/${app}/`);
    return;
  }
  let busy = false;
  let stored = null;  // What this page copied in and its read-back digest, until the old address confirms or discards it.
  const reply = (message) => opener.postMessage({ protocol: PROTOCOL, app, ...message }, SITE);
  async function receive(data) {
    busy = true;
    ui.clear();
    ui.say('Copying...');
    try {
      const here = await snapshot(app);
      if (!isEmpty(here)) {
        // Exactly this data is here already: an earlier move whose answer was lost. Confirm it and change nothing.
        if ((await digest(here)).hex !== data.digest) throw new MoveError('existing', existingMessage(name, from.host));
        reply({ step: 'stored', digest: data.digest });
        ui.say('This browser already has exactly this data here. Checking with the old address...');
        return;
      }
      const copied = await restore(app, data.snapshot);
      const back = await digest(await snapshot(app));  // What this browser now holds here, read back.
      if (back.hex !== data.digest) {
        await undo(copied);
        throw new MoveError('mismatch', 'The copy read back here did not match the original, so it was removed again.');
      }
      stored = { created: copied, digest: back.hex };
      reply({ step: 'stored', digest: back.hex });
      ui.say('Checking with the old address...');
    } catch (error) {
      reply({ step: 'refused', reason: error.code || 'error', message: error instanceof MoveError ? error.message : `The copy failed: ${error?.message || error}` });
      ui.say(error instanceof MoveError ? error.message : `The copy failed: ${error?.message || error}`, 'Your data at the old address is unchanged.');
    }
  }
  addEventListener('message', (event) => {
    if (!accepted(event, { origin: SITE, source: opener }) || event.data.app !== app) return;
    if (event.data.step === 'data' && !busy) {
      const snap = event.data.snapshot;
      if (!snap || !Array.isArray(snap.localStorage) || !Array.isArray(snap.databases) || typeof event.data.digest !== 'string') return;
      // A click here, on the new address, so no page at the old address can fill this one by itself.
      ui.say(`Receive your ${name} data from ${hostOf(SITE)}? ${describe(counts(snap))}. It stays locked with your passphrase.`);
      ui.clear();
      ui.button('Receive', () => receive(event.data));
    } else if (event.data.step === 'discard') {
      // The old address changed while copying: remove exactly what this page copied in, so a new try starts clean,
      // unless something here has changed since it was stored.
      const copy = stored;
      stored = null;
      const changed = `Your data at ${hostOf(SITE)} changed during the move.`;
      if (!copy) { ui.say(changed, 'Nothing here was changed.'); return; }
      discard(app, copy).then((removed) => ui.say(changed, removed
        ? 'The copy made here was removed again. Try again from there.'
        : `${name} has saved data here since the copy was made, so nothing here was removed. Both addresses now hold a `
          + `copy. Open ${name} at both to see which you need. To keep the old address's copy instead, remove this `
          + "site's stored data in your browser's settings (this deletes it here), then move again from the old address."))
        .catch((error) => ui.say(changed, `Nothing here was removed: ${error?.message || error}`));
    } else if (event.data.step === 'done') {
      stored = null;
      ui.say(`Done. Your ${name} data is now at ${from.host}, checked against the original.`);
      ui.clear();
      ui.link(`Open ${name}`, from.origin + from.path);
    }
  });
  reply({ step: 'ready' });
  ui.say(`Connecting to ${hostOf(SITE)}...`);
}

const root = globalThis.document?.getElementById('move');
if (root) {
  const { app, role } = root.dataset;
  const host = target(app);
  const ui = page(root);
  if (!host) ui.say('Unknown app.');
  else (role === 'receive' ? receivePage : sendPage)(app, host, ui).catch((error) => ui.say(`Something went wrong: ${error?.message || error}`));
}
