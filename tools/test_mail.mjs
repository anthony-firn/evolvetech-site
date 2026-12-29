// Site checks for the /mail handler vendored under netlify/lib/evolve-inbox/. Its upstream keeps these cases in test
// files this site does not vendor (postgres-store.test.mjs, browser.mjs); the vendored backend tests run from there.
import assert from 'node:assert/strict';
import test from 'node:test';
import vm from 'node:vm';
import { createInbox, renderPage } from '../netlify/lib/evolve-inbox/src/inbox.mjs';
import { metadata } from '../netlify/lib/evolve-inbox/src/mail-store.mjs';

// String.prototype.toWellFormed is Node 20+. An older function runtime must still store mail, not 503 every delivery.
test('list entries replace unpaired surrogates, with or without String.prototype.toWellFormed', () => {
  const odd = { id: 'mail-000000000002', receivedAt: 1, from: 'x\ud800 <a@example.org>', to: '', recipients: ['b@example.org'],
    subject: 'a\udc00b\ud83d\ude00c\ud83d', text: '\ud800\ud800\udc00', html: '', attachments: [], auth: {} };
  const native = metadata(odd);
  const descriptor = Object.getOwnPropertyDescriptor(String.prototype, 'toWellFormed');
  delete String.prototype.toWellFormed;
  try {
    assert.equal(''.toWellFormed, undefined);
    const fallback = metadata(odd);
    assert.deepEqual(fallback, native);
    assert.equal(fallback.from, 'x\ufffd <a@example.org>');
    assert.equal(fallback.subject, 'a\ufffdb\ud83d\ude00c\ufffd');
    assert.equal(fallback.preview, '\ufffd\ud800\udc00');
  } finally { Object.defineProperty(String.prototype, 'toWellFormed', descriptor); }
});

function memoryStore() {
  const data = new Map(), versions = new Map(); let revision = 0;
  return {
    get: async (k) => structuredClone(data.get(k)),
    getWithMetadata: async (k) => data.has(k) ? { data: structuredClone(data.get(k)), etag: versions.get(k) } : null,
    setJSON: async (k, v, o = {}) => {
      if ((o.onlyIfNew && data.has(k)) || (o.onlyIfMatch && versions.get(k) !== o.onlyIfMatch)) return { modified: false };
      data.set(k, structuredClone(v)); versions.set(k, String(++revision));
      return { modified: true, etag: String(revision) };
    },
  };
}

// The audit schema is a closed list: an event missing from it is dropped without a trace.
test('a full inbox and an unsigned delivery leave audit events', async () => {
  const events = [];
  const settings = { MAIL_PASSWORD: 'test-password', MAIL_HOOK_SECRET: 'test-hook-secret', MAIL_MAX_MESSAGES: '1' };
  const store = memoryStore();
  const handle = createInbox({ store: () => store, setting: (k) => settings[k] || '', audit: (e) => events.push(e.event + '/' + e.surface) });
  const deliver = (subject) => handle(new Request('https://example.com/mail/hook/test-hook-secret', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ subject }) }));
  assert.equal((await deliver('first')).status, 200);
  assert.equal((await deliver('second')).status, 507);
  settings.MAIL_HOOK_SIGNING_KEY = 'test-signing-key';
  assert.equal((await deliver('unsigned')).status, 401);
  assert.deepEqual(events, ['delivery_accepted/inbound', 'inbox_full/inbound', 'auth_rejected/inbound']);
});

// Runs the live reader page's own script against a minimal DOM (it opens on the sign-in form) and returns its globals.
function readerScript() {
  const script = /<script>([\s\S]*?)<\/script>/.exec(renderPage({ label: 'Example' }))[1];
  const node = () => ({ classList: { add() {}, remove() {} }, append() {}, replaceChildren() {}, focus() {} });
  const context = vm.createContext({
    document: { createElement: node, getElementById: node, querySelector: () => null, body: node() },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} }, setInterval: () => 0,
    // The page reads ?signin= once at start (identity-provider sign-in, off on this site).
    URLSearchParams, location: { search: '', pathname: '/mail' }, history: { replaceState() {} },
  });
  vm.runInContext(script, context);
  return context;
}

// Only DMARC ties a pass to the From domain; SPF and DKIM can pass for any domain the sender controls.
test('the reader shows only a DMARC pass in green', () => {
  const { authBadges } = readerScript();
  // Array.from builds the list in this realm, so deepEqual compares values, not the page's Array prototype.
  const badges = (auth) => Array.from(authBadges(auth), (b) => [b.textContent, b.className.trim()]);
  assert.deepEqual(badges({ spf: 'pass', dkim: 'pass', dmarc: 'pass' }), [['SPF pass', 'badge'], ['DKIM pass', 'badge'], ['DMARC pass', 'badge good']]);
  assert.deepEqual(badges({ spf: 'fail', dkim: 'pass', dmarc: 'fail' }), [['SPF fail', 'badge bad'], ['DKIM pass', 'badge'], ['DMARC fail', 'badge bad']]);
  assert.deepEqual(badges(undefined), [['SPF n/a', 'badge'], ['DKIM n/a', 'badge'], ['DMARC n/a', 'badge']]);
  for (const badge of authBadges({})) assert.match(badge.title, /From address/);
});
