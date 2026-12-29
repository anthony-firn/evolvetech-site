// Security headers for every response from the site's functions and edge function. public/_headers only reaches
// static files, so these routes get them here, in the site's own wrappers: the handlers under lib/ are vendored
// from their source repositories and are not edited by hand.
// HSTS matches public/_headers. A response that sets its own Content-Security-Policy (the /mail page pins its
// script by hash) keeps it; everything else (JSON, RSS, plain text, redirects) gets a policy that loads nothing and
// cannot be framed. Audio and video may load themselves, so opening an episode URL in a browser tab still plays.
export const HSTS = 'max-age=63072000; includeSubDomains; preload';
const DENY_ALL = "default-src 'none'; frame-ancestors 'none'";
const MEDIA = "default-src 'none'; media-src 'self'; frame-ancestors 'none'";

export function secure(response) {
  const headers = new Headers(response.headers);
  headers.set('Strict-Transport-Security', HSTS);
  headers.set('X-Content-Type-Options', 'nosniff');
  if (!headers.has('Content-Security-Policy')) {
    headers.set('Content-Security-Policy', /^(audio|video)\//i.test(headers.get('Content-Type') ?? '') ? MEDIA : DENY_ALL);
  }
  // A new Response, because responses from fetch() and Response.redirect() have read-only headers.
  return new Response(response.body, { status: response.status, statusText: response.statusText, headers });
}

export const withSecurityHeaders = (handler) => async (request, context) => {
  const response = await handler(request, context);
  return response instanceof Response ? secure(response) : response;
};
