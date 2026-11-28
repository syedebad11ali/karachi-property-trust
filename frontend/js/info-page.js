/* js/info-page.js — Entry script of the public information pages (About, Security, Cookies, Terms, Help, FAQ, Contact).
 * Mounts the shared footer and fills the owner-approved details. A field with no approved value is hidden and its "not configured" notice shown. */
import { mountSiteFooter } from './features/siteFooter.js';
import { contactRoutes, loadSiteInfo, safeHttpsUrl } from './features/siteInfo.js';

export function fillSiteFields(root, info) {
  const c = (info && info.contact) || {};
  root.querySelectorAll('[data-site-field]').forEach((el) => {
    const v = c[el.getAttribute('data-site-field')];
    const ok = typeof v === 'string' && v.length > 0;
    if (ok) el.textContent = v;
    const row = el.closest('[data-site-row]') || el;
    row.hidden = !ok;
  });
  root.querySelectorAll('[data-site-link]').forEach((el) => {
    const key = el.getAttribute('data-site-link');
    const v = c[key];
    const href = /email$/.test(key) ? (/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v || '') ? `mailto:${v}` : null) : safeHttpsUrl(v);
    if (href) { el.setAttribute('href', href); el.textContent = /email$/.test(key) ? v : new URL(href).hostname; if (!/email$/.test(key)) el.setAttribute('rel', 'noopener noreferrer'); }
    (el.closest('[data-site-row]') || el).hidden = !href;
  });
  const routes = contactRoutes(info);
  const list = root.querySelector('[data-contact-list]');
  if (list) {
    list.textContent = '';
    for (const [label, kind, text, href] of routes) {
      const li = document.createElement('li'); const k = document.createElement('span'); k.className = 'k'; k.textContent = label;
      const a = document.createElement('a'); a.setAttribute('href', href); a.textContent = text; if (kind === 'url') a.setAttribute('rel', 'noopener noreferrer');
      li.append(k, a); list.appendChild(li);
    }
    list.hidden = routes.length === 0;
  }
  root.querySelectorAll('[data-when-configured]').forEach((el) => { el.hidden = routes.length === 0; });
  root.querySelectorAll('[data-when-unconfigured]').forEach((el) => { el.hidden = routes.length > 0; });
}

if (typeof document !== 'undefined' && document.getElementById('site-footer')) {
  mountSiteFooter();
  loadSiteInfo().then((info) => fillSiteFields(document, info));
}
