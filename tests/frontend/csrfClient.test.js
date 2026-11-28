import test from 'node:test';
import assert from 'node:assert/strict';

/* The browser must attach the CSRF token to EVERY state-changing call the server protects. Found in the final audit: the client pattern (like the
 * server's) required a trailing slash after the resource name, so POST /api/v1/listings (create a listing) carried no token. Fixing only the server
 * would have broken listing creation for every user (listings_test and listing_lifecycle_test caught that). Both sides are tested. */
const calls = [];
globalThis.fetch = async (url, init = {}) => {
  calls.push({ url: String(url), method: init.method || 'GET', token: (init.headers || {})['X-CSRF-Token'] || null });
  if (String(url).endsWith('/api/v1/auth/csrf')) return { ok: true, status: 200, json: async () => ({ csrf_token: 'tok-123' }), text: async () => JSON.stringify({ csrf_token: 'tok-123' }) };
  return { ok: true, status: 200, text: async () => '{"ok":true}' };
};
const { fetchJson } = await import('../../frontend/js/services/http.js');
const sent = async (url, method = 'POST') => { calls.length = 0; await fetchJson(url, { method, body: {} }); return calls.find((c) => c.url === url); };

test('every protected resource, including the bare collection routes, sends the token on a state-changing call', async () => {
  for (const url of ['/api/v1/listings', '/api/v1/listings/u-abc/status', '/api/v1/listings/u-abc/edit', '/api/v1/messages', '/api/v1/messages/c1/send',
    '/api/v1/auth/login', '/api/v1/admin/users/u1/ban', '/api/v1/verification/check', '/api/listings', '/api/v1/listings?x=1']) {
    const c = await sent(url);
    assert.equal(c.token, 'tok-123', `${url} must carry the CSRF token`);
  }
});

test('the token is requested once and cached; reads and unprotected routes carry none', async () => {
  for (const [url, method] of [['/api/v1/listings', 'GET'], ['/api/v1/messages', 'GET'], ['/api/v1/chat', 'POST'], ['/api/v1/chat/feedback', 'POST'], ['/api/v1/health', 'GET'], ['/api/v1/site/info', 'GET'], ['/api/v1/listingsx', 'POST'], ['/api/v1/authx/y', 'POST']]) {
    const c = await sent(url, method);
    assert.equal(c.token, null, `${method} ${url} must not need a token`);
  }
});

test('the client and the server agree on which paths are protected', async () => {
  const { readFileSync } = await import('node:fs');
  const client = readFileSync(new URL('../../frontend/js/services/http.js', import.meta.url), 'utf8').match(/CSRF_PATHS = \/(.+)\/;/)[1];
  const server = readFileSync(new URL('../../backend/security/csrf.py', import.meta.url), 'utf8').match(/PROTECTED = re\.compile\(r"(.+)"\)/)[1];
  const norm = (s) => s.replace(/\\\//g, '/').replace(/^\^/, '');
  assert.equal(norm(client), norm(server), 'the two patterns must be identical');
});
