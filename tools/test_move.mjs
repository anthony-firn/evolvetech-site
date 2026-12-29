// The data-move page's checks that need no browser: the digest, message pinning, and the storage names it copies,
// which must match the apps' own code. tools/test_move_browser.py runs the whole move between two origins.
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import test from 'node:test';
import { APP_HOSTS, SITE } from '../public/move/lib/config.mjs';
import { PROTOCOL, STORAGE, accepted, counts, digest, discard, isEmpty, restore, snapshot, target } from '../public/move/lib/move.mjs';

const read = (path) => readFileSync(new URL(`../public/${path}`, import.meta.url), 'utf8');
const snap = (records, local = [['evd.mode', 'local']]) => ({
  localStorage: local,
  databases: [{ name: 'evd-local-ab', version: 1, stores: [{ name: 'updates', keyPath: null, autoIncrement: true, indexes: [], records }] }],
});

test('equal data gives an equal digest, whatever the key order of objects', async () => {
  const a = await digest(snap([[1, { b: 1, a: new Uint8Array([1, 2]) }]]));
  const b = await digest(snap([[1, { a: new Uint8Array([1, 2]), b: 1 }]]));
  assert.equal(a.hex, b.hex);
  assert.match(a.hex, /^[0-9a-f]{64}$/);
});

test('any change to a value, key, type or schema changes the digest', async () => {
  const base = (await digest(snap([[1, new Uint8Array([1, 2])]]))).hex;
  const variants = [
    snap([[1, new Uint8Array([1, 3])]]), snap([[2, new Uint8Array([1, 2])]]), snap([['1', new Uint8Array([1, 2])]]),
    snap([[1, new Uint16Array([1, 2])]]), snap([[1, new Uint8Array([1, 2]).buffer]]), snap([[1, [1, 2]]]),
    snap([[1, new Uint8Array([1, 2])]], [['evd.mode', 'node']]), snap([]),
    { ...snap([[1, new Uint8Array([1, 2])]]), databases: [{ ...snap([]).databases[0], version: 2, stores: snap([[1, new Uint8Array([1, 2])]]).databases[0].stores }] },
  ];
  for (const variant of variants) assert.notEqual((await digest(variant)).hex, base);
  assert.notEqual((await digest(snap([[1, 0]]))).hex, (await digest(snap([[1, -0]]))).hex);
  assert.notEqual((await digest(snap([[1, 'a\ud800']]))).hex, (await digest(snap([[1, 'a�']]))).hex);
});

test('a value it cannot check stops the move', async () => {
  await assert.rejects(digest(snap([[1, new Blob(['x'])]])), (error) => error.code === 'unsupported');
});

test('messages count only from the exact window and origin', () => {
  const win = {};
  const data = { protocol: PROTOCOL, step: 'ready' };
  assert.ok(accepted({ origin: 'https://drive.evolvetech.dev', source: win, data }, { origin: 'https://drive.evolvetech.dev', source: win }));
  for (const event of [
    { origin: 'https://drive.evolvetech.dev.example.org', source: win, data },
    { origin: 'http://drive.evolvetech.dev', source: win, data },
    { origin: 'https://drive.evolvetech.dev', source: {}, data },
    { origin: 'https://drive.evolvetech.dev', source: win, data: { ...data, protocol: 'other' } },
    { origin: 'https://drive.evolvetech.dev', source: win, data: 'ready' },
    { origin: 'https://drive.evolvetech.dev', source: null, data },
  ]) assert.equal(accepted(event, { origin: 'https://drive.evolvetech.dev', source: win }), false);
  assert.equal(accepted({ origin: 'x', source: null, data }, { origin: 'x', source: null }), false);
});

test('targets come from the generated host list; only static apps with browser data move', () => {
  assert.equal(SITE, 'https://www.evolvetech.dev');
  assert.equal(target('evolve-drive').origin, 'https://drive.evolvetech.dev');
  assert.equal(target('evolve-health').path, '/play/evolve-health/');
  assert.equal(target('mail'), null);
  assert.deepEqual(Object.keys(STORAGE).sort(), APP_HOSTS.filter((h) => h.kind === 'static').map((h) => h.app).sort());
  assert.deepEqual(counts(snap([[1, 1], [2, 2]])), { settings: 1, databases: 1, records: 2 });
  assert.ok(isEmpty({ localStorage: [], databases: [] }));
});

test("the storage names match Evolve Drive's code", () => {
  const app = read('play/evolve-drive/app.js');
  const keys = [...Object.values(Function(`return ${/const LS = (\{[^}]*\})/.exec(app)[1]}`)()),
    ...[...app.matchAll(/localStorage\.\w+\('([^']+)'/g)].map((m) => m[1])];
  for (const file of ['formula-editor.js', 'sheet.js']) {
    keys.push(...[...read(`play/evolve-drive/${file}`).matchAll(/const \w+_KEY = '([^']+)'/g)].map((m) => m[1]));
  }
  assert.ok(keys.length >= 7, keys.join());
  for (const key of keys) assert.ok(STORAGE['evolve-drive'].localStorage.some((p) => key.startsWith(p)), key);
  assert.match(read('play/evolve-drive/localstore.js'), /indexedDB\.open\(`evd-local-\$\{accountId\}`/);
  assert.deepEqual(STORAGE['evolve-drive'].databases.hint, ['evd.localAccount', 'evd-local-']);
  assert.match(app, /local: 'evd\.localAccount'/);
});

test("the storage names match Evolve Health's code", () => {
  const names = [read('play/evolve-health/src/core/db.mjs'), read('play/evolve-health/src/node/idb-kv.mjs')]
    .map((text) => /static async open\(name = '([^']+)'\)/.exec(text)[1]);
  assert.deepEqual(names.sort(), [...STORAGE['evolve-health'].databases.names].sort());
  // Every indexedDB.open in the app is in one of those two helpers, and no file uses localStorage or sessionStorage.
  const files = readdirSync(new URL('../public/play/evolve-health/', import.meta.url), { recursive: true })
    .filter((file) => /\.(m?js|html)$/.test(file));
  const opens = files.filter((file) => /indexedDB\.open\(/.test(read(`play/evolve-health/${file}`))).sort();
  assert.deepEqual(opens, ['src/core/db.mjs', 'src/node/idb-kv.mjs']);
  for (const file of files) assert.doesNotMatch(read(`play/evolve-health/${file}`), /localStorage|sessionStorage/, file);
});

// localStorage alone: a stand-in browser with no IndexedDB databases is enough to test discarding a copy.
const storage = () => {
  const items = new Map();
  return {
    get length() { return items.size; }, key: (i) => [...items.keys()][i] ?? null, getItem: (k) => items.get(k) ?? null,
    setItem: (k, v) => items.set(k, String(v)), removeItem: (k) => items.delete(k),
  };
};
const noDatabases = { databases: async () => [] };

test('discard removes the copy it made only while that copy is unchanged', async () => {
  const moved = { localStorage: [['evd.mode', 'local'], ['evd.zoom', '1.2']], databases: [] };
  const store = async (ls) => {
    const created = await restore('evolve-drive', moved, { idb: noDatabases, ls });
    return { created, digest: (await digest(await snapshot('evolve-drive', { idb: noDatabases, ls }))).hex };
  };

  const untouched = storage();
  assert.equal(await discard('evolve-drive', await store(untouched), { idb: noDatabases, ls: untouched }), true);
  assert.equal(untouched.length, 0);

  // The app, open in another tab at the new address, saves between "stored" and "discard": nothing is removed.
  const used = storage();
  const copy = await store(used);
  used.setItem('evd.zoom', '1.5');
  used.setItem('evd.pollMs', '5000');
  assert.equal(await discard('evolve-drive', copy, { idb: noDatabases, ls: used }), false);
  assert.deepEqual([...Array(used.length).keys()].map((i) => used.key(i)).sort(), ['evd.mode', 'evd.pollMs', 'evd.zoom']);
  assert.equal(used.getItem('evd.zoom'), '1.5');
});
