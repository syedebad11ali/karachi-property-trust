/* features/siteInfo.js — Approved public contact/developer details (GET /api/v1/site/info) and the checks that make them safe to link.
 * The server only returns values the owner configured and that passed validation; this module re-checks before building any link, so a bad value
 * can never become a broken or hostile `mailto:` / `https:` link. A failed request is "not configured", never an invented value. */
const EMAIL = /^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+$/;
export const EMPTY_INFO = Object.freeze({ contact: Object.freeze({}), configured: false });

export const isEmail = (v) => typeof v === 'string' && v.length <= 254 && EMAIL.test(v) && !v.includes('..');
export function safeHttpsUrl(v) {
  if (typeof v !== 'string' || v.length > 300 || /[\s\x00-\x1f]/.test(v)) return null;
  try {
    const u = new URL(v);
    return u.protocol === 'https:' && u.hostname.includes('.') && !u.username && !u.password ? u.href : null;
  } catch { return null; }
}
export const mailtoHref = (email) => (isEmail(email) ? `mailto:${email}` : null);

let cached = null;
/** Never throws. Resolves to the server's answer, or EMPTY_INFO when it is unreachable or malformed. */
export function loadSiteInfo(fetchFn = (typeof fetch === 'function' ? fetch : null)) {
  if (cached) return cached;
  cached = (async () => {
    try {
      if (!fetchFn) return EMPTY_INFO;
      const r = await fetchFn('/api/v1/site/info', { headers: { Accept: 'application/json' }, credentials: 'same-origin' });
      if (!r.ok) return EMPTY_INFO;
      const body = await r.json();
      return body && typeof body === 'object' && body.contact && typeof body.contact === 'object' ? { contact: body.contact, configured: body.configured === true } : EMPTY_INFO;
    } catch { return EMPTY_INFO; }
  })();
  return cached;
}
export function resetSiteInfoCache() { cached = null; }

/** The contact routes that are valid right now, as [label, kind, value, href]. Empty when the owner has configured none. */
export function contactRoutes(info) {
  const c = (info && info.contact) || {};
  const out = [];
  const add = (label, key, kind) => {
    const v = c[key];
    const href = kind === 'email' ? mailtoHref(v) : safeHttpsUrl(v);
    if (href) out.push([label, kind, kind === 'email' ? v : new URL(href).hostname, href]);
  };
  add('General contact', 'contact_email', 'email');
  add('Support', 'support_email', 'email');
  add('Developer', 'developer_email', 'email');
  add('Developer profile', 'developer_profile_url', 'url');
  add('GitHub project', 'github_url', 'url');
  return out;
}
