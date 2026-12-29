// The functions keep off other apps' hosts, and the inbox moves to its own host only when hosting.json says live.
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import test from 'node:test';
import { APP_HOSTS } from '../netlify/lib/app-hosts.mjs';
import { movedToOwnHost, onlyOnOwnHost } from '../netlify/lib/host-gate.mjs';

const ok = async () => new Response('handled');
const live = APP_HOSTS.map((h) => ({ ...h, stage: 'live' }));

test('drive and health are ready, mail is off, nothing is live in the committed list', () => {
  assert.deepEqual(APP_HOSTS.map((h) => h.stage), ['ready', 'ready', 'off']);
});

test('a function answers on its own host and on www, never on another app host', async () => {
  const mail = onlyOnOwnHost('mail', ok);
  for (const host of ['www.evolvetech.dev', 'evolvetech.dev', 'evolvetech-dev.netlify.app', 'mail.evolvetech.dev', 'localhost']) {
    assert.equal(await (await mail(new Request(`https://${host}/mail/`))).text(), 'handled', host);
  }
  for (const host of ['drive.evolvetech.dev', 'health.evolvetech.dev']) {
    const response = await mail(new Request(`https://${host}/mail/api/messages`));
    assert.equal(response.status, 404, host);
    assert.equal(response.headers.get('Cache-Control'), 'no-store');
  }
  const fairground = onlyOnOwnHost('fairground', ok);
  for (const host of ['drive.evolvetech.dev', 'health.evolvetech.dev', 'mail.evolvetech.dev']) {
    assert.equal((await fairground(new Request(`https://${host}/fairground/feed`))).status, 404, host);
  }
});

test('the inbox moves only when live, keeps the webhook on www, and never redirects on its own host', async () => {
  const off = movedToOwnHost('mail', ok);
  assert.equal(await (await off(new Request('https://www.evolvetech.dev/mail/'))).text(), 'handled');
  const moved = movedToOwnHost('mail', ok, { keep: ['/mail/hook/'] }, live);
  const page = await moved(new Request('https://www.evolvetech.dev/mail/api/messages?x=1'));
  assert.equal(page.status, 308);
  assert.equal(page.headers.get('Location'), 'https://mail.evolvetech.dev/mail/api/messages?x=1');
  const hook = await moved(new Request('https://www.evolvetech.dev/mail/hook/secret', { method: 'POST', body: '{}' }));
  assert.equal(await hook.text(), 'handled');
  assert.equal(await (await moved(new Request('https://mail.evolvetech.dev/mail/'))).text(), 'handled');
});

test('the deployed wrappers are gated', async () => {
  globalThis.Netlify = { env: { get: () => undefined } };
  const mail = (await import('../netlify/functions/mail.mjs')).default;
  const caseLaw = (await import('../netlify/functions/case-law.mjs')).default;
  const fairground = (await import('../netlify/edge-functions/fairground.js?gate')).default;
  for (const [handler, path] of [[mail, '/mail/'], [caseLaw, '/api/case-law/search'], [fairground, '/fairground/feed']]) {
    const response = await handler(new Request(`https://drive.evolvetech.dev${path}`), { ip: '203.0.113.9' });
    assert.equal(response.status, 404, path);
    assert.ok(response.headers.get('Strict-Transport-Security'), path);  // still wrapped by the security headers
  }
  const page = await mail(new Request('https://www.evolvetech.dev/mail/'), {});
  assert.equal(page.status, 200);  // www is unchanged while the mail host is off
});

test('every function and edge function is gated: none answers on another app host', async () => {
  globalThis.Netlify ??= { env: { get: () => undefined } };
  const appHosts = APP_HOSTS.filter((h) => h.kind === 'static').map((h) => h.host);
  let checked = 0;
  for (const folder of ['netlify/functions', 'netlify/edge-functions']) {
    const dir = new URL(`../${folder}/`, import.meta.url);
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const file = `${folder}/${entry.name}`;
      // Only single-file JavaScript functions are deployed today; anything else needs its own check here.
      assert.ok(entry.isFile() && /\.m?js$/.test(entry.name), `${file}: add a host-gate check for this kind of function`);
      assert.match(readFileSync(new URL(entry.name, dir), 'utf8'), /^export default .*onlyOnOwnHost\('[a-z-]+', /m, `${file}: wrap the default export in onlyOnOwnHost`);
      const { default: handler, config } = await import(new URL(`${entry.name}?every`, dir));
      const route = [config?.path].flat()[0];
      assert.ok(route, `${file}: no config.path to test`);
      for (const host of appHosts) {
        const response = await handler(new Request(`https://${host}${route.replace('*', 'x')}`), { ip: '203.0.113.9' });
        assert.equal(response.status, 404, `${file} on ${host}`);
        assert.equal(await response.text(), 'Not found\n', `${file} on ${host}: not the host gate's answer`);
      }
      checked++;
    }
  }
  assert.ok(checked >= 3, `only ${checked} functions found`);
});
