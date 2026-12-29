// Evolve apps on their own hosts (hosting.json "app_hosts", see tools/app_hosts.py). Netlify runs functions and edge
// functions before _redirects, so the host rules there cannot keep /mail, /fairground or /api/case-law off another
// app's origin; these wrappers do. Requests for www, the bare domain or netlify.app are passed through unchanged.
import { APP_HOSTS } from './app-hosts.mjs';

const notFound = () => new Response('Not found\n', {
  status: 404, headers: { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' },
});

/** On an app host, only that app's own route answers; every other route is 404 there (whatever the host's stage). */
export const onlyOnOwnHost = (app, handler, hosts = APP_HOSTS) => async (request, context) => {
  const entry = hosts.find((h) => h.host === new URL(request.url).hostname);
  return entry && entry.app !== app ? notFound() : handler(request, context);
};

/** Once the app's host is live, requests for it on any other host go there with path and query (308 keeps the
 *  method). Paths starting with an entry of `keep` stay where they are: the inbound mail webhook, until its sender is
 *  pointed at the new host. */
export const movedToOwnHost = (app, handler, { keep = [] } = {}, hosts = APP_HOSTS) => async (request, context) => {
  const entry = hosts.find((h) => h.app === app);
  const url = new URL(request.url);
  if (entry?.stage === 'live' && url.hostname !== entry.host && !keep.some((prefix) => url.pathname.startsWith(prefix))) {
    return new Response(null, { status: 308, headers: { Location: `https://${entry.host}${url.pathname}${url.search}`, 'Cache-Control': 'no-store' } });
  }
  return handler(request, context);
};
