// Every response from the site's functions and edge function carries HSTS, nosniff and a Content-Security-Policy.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { HSTS, secure } from '../netlify/lib/security-headers.mjs';

const site = 'https://www.evolvetech.dev';
const DENY_ALL = "default-src 'none'; frame-ancestors 'none'";

function assertSecured(response, csp = DENY_ALL) {
  assert.equal(response.headers.get('Strict-Transport-Security'), HSTS);
  assert.equal(response.headers.get('X-Content-Type-Options'), 'nosniff');
  if (csp) assert.equal(response.headers.get('Content-Security-Policy'), csp);
}

test('HSTS matches the static site', () => {
  const block = readFileSync(new URL('../public/_headers', import.meta.url), 'utf8').split('\n\n')[0];
  assert.match(block, new RegExp(`^  Strict-Transport-Security: ${HSTS}$`, 'm'));
});

test('read-only redirect headers, status and body survive', async () => {
  const redirect = secure(Response.redirect('https://media.example/episode.mp3', 302));
  assert.equal(redirect.status, 302);
  assert.equal(redirect.headers.get('Location'), 'https://media.example/episode.mp3');
  assertSecured(redirect);
  const audio = secure(new Response('abc', { status: 206, headers: { 'Content-Type': 'audio/mpeg', 'Content-Length': '3' } }));
  assert.equal(audio.status, 206);
  assert.equal(await audio.text(), 'abc');
  assertSecured(audio, "default-src 'none'; media-src 'self'; frame-ancestors 'none'");
});

test('Fairground edge responses, including its own early errors', async () => {
  globalThis.Netlify = { env: { get: (name) => ({ PAYMENTS_PILOT_IP: '203.0.113.1' })[name] } };
  const handle = (await import('../netlify/edge-functions/fairground.js?headers')).default;
  const missing = await handle(new Request(`${site}/fairground/nothing`), { ip: '203.0.113.9' });
  assert.equal(missing.status, 404);
  assertSecured(missing);
  const pilot = await handle(new Request(`${site}/fairground/ramp/session`, { method: 'POST', body: '{}' }), { ip: '203.0.113.9' });
  assert.equal(pilot.status, 403);
  assertSecured(pilot);
  assert.equal(pilot.headers.get('Cache-Control'), 'no-store');
});

test('case-law relay responses', async () => {
  const handle = (await import('../netlify/functions/case-law.mjs')).default;
  const preflight = await handle(new Request(`${site}/api/case-law/search`, { method: 'OPTIONS', headers: { Origin: site } }));
  assert.equal(preflight.status, 204);
  assert.equal(preflight.headers.get('Access-Control-Allow-Origin'), site);
  assertSecured(preflight);
  const wrongMethod = await handle(new Request(`${site}/api/case-law/search`, { method: 'POST', body: '{}' }));
  assert.equal(wrongMethod.status, 405);
  assertSecured(wrongMethod);
});

test('the mail page keeps its own script-pinning policy and gains HSTS', async () => {
  const handle = (await import('../netlify/functions/mail.mjs')).default;
  const page = await handle(new Request(`${site}/mail`), {});
  assert.equal(page.status, 200);
  assertSecured(page, null);
  assert.match(page.headers.get('Content-Security-Policy'), /script-src 'sha256-[^']+'.*frame-ancestors 'none'/);
  const hook = await handle(new Request(`${site}/mail/hook/wrong`), {});
  assert.equal(hook.status, 404);
  assertSecured(hook);
});
