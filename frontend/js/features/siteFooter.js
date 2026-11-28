/* features/siteFooter.js — The global site footer: ONE definition, mounted by every public page and the app shell (see docs/FOOTER_AND_INFO_PAGES.md).
 * Links point only at pages and features that exist. Price estimates are given by the property assistant (there is no separate estimator page), and
 * the "Report A Scam" list in the app is an informational per-property report, so neither is advertised as a feature here.
 * Social links appear only if the owner configured a valid https GitHub URL (siteInfo.js); nothing is invented. */
import { loadSiteInfo, safeHttpsUrl } from './siteInfo.js';

export const FOOTER_GROUPS = Object.freeze([
  ['Explore', [['Browse properties', '/'], ['Verify your document', '/#verify-document'], ['Owner verification', '/#owner-verification'], ['Messages', '/messages'], ['Property assistant &amp; price estimates', '/help#assistant']]],
  ['About KPT', [['About Us', '/about-us'], ['About the App', '/about-app'], ['How KPT works', '/about-app#how-it-works'], ['Platform features', '/about-app#features'], ['Project information', '/about-us#project']]],
  ['Security &amp; help', [['Security', '/security'], ['Privacy Policy', '/privacy'], ['Cookie Policy', '/cookies'], ['Terms of Use', '/terms'], ['FAQ', '/faq'], ['Help &amp; Support', '/help'], ['Accessibility', '/help#accessibility'], ['Contact Us', '/contact']]],
]);
export const PROPERTY_DISCLAIMER = 'Property information, automated checks, and price estimates are provided for informational purposes. They do not guarantee legal title, ownership, document authenticity, or market value. Users should independently confirm important information through official channels before making payments.';
export const DEMO_NOTE = 'Karachi Property Trust is a demonstration site: its property records are fictional.';

const link = ([label, href]) => `<li><a href="${href}">${label}</a></li>`;

/** The footer markup. `year` must be an integer (it is the only dynamic value). */
export function footerHtml(year = new Date().getFullYear()) {
  const y = Number.isInteger(year) ? year : new Date().getFullYear();
  return `<div class="kpt-footer-inner">
  <div class="kpt-footer-col kpt-footer-col-brand">
    <div class="kpt-footer-brand"><img src="/assets/logo-icon-trim.png" alt="" width="36" height="36"><span>Karachi Property Trust</span></div>
    <p class="kpt-footer-tag">Explore properties with more clarity and confidence.</p>
    <p class="kpt-footer-desc">A property platform for browsing listings, checking documents against available records, and getting guidance from an assistant.</p>
    <ul><li><a href="/about-app">About the App</a></li><li><a href="/about-app#how-it-works">How it works</a></li></ul>
  </div>
${FOOTER_GROUPS.map(([title, links], i) => `  <nav class="kpt-footer-col" aria-labelledby="kpt-f-h${i}"><h2 id="kpt-f-h${i}">${title}</h2><ul>${links.map(link).join('')}</ul></nav>`).join('\n')}
</div>
<div class="kpt-footer-bottom">
  <p class="kpt-footer-copy">&copy; ${y} Karachi Property Trust. All rights reserved.</p>
  <div class="kpt-footer-legal" id="kpt-footer-legal"><a href="/privacy">Privacy</a><a href="/terms">Terms</a><a href="/cookies">Cookies</a></div>
  <p class="kpt-footer-note">${DEMO_NOTE} ${PROPERTY_DISCLAIMER}</p>
</div>`;
}

/** Mount into <footer id="site-footer">. Adds a GitHub link only when the owner configured a valid https URL. Never throws. */
export async function mountSiteFooter(host = (typeof document !== 'undefined' ? document.getElementById('site-footer') : null), load = loadSiteInfo) {
  if (!host) return false;
  host.classList.add('kpt-footer');
  host.setAttribute('role', 'contentinfo');
  host.innerHTML = footerHtml();
  try {
    const info = await load();
    const github = safeHttpsUrl(info && info.contact && info.contact.github_url);
    const legal = host.querySelector('#kpt-footer-legal');
    if (github && legal) {
      const a = document.createElement('a');
      a.setAttribute('href', github); a.setAttribute('rel', 'noopener noreferrer'); a.textContent = 'GitHub';
      legal.appendChild(a);
    }
  } catch { /* the footer already works without it */ }
  return true;
}
