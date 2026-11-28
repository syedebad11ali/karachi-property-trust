import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/* G6 final: the global footer, the eight information pages, the approved-contact helpers and the four flowcharts.
 * Browser behaviour (layout, mobile, CSP in a real page) is covered by tests/browser/info_pages_test.py; this file checks structure and truthfulness. */
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const FE = path.join(ROOT, 'frontend');
const read = (rel) => readFileSync(path.join(ROOT, rel), 'utf8');
const SLUGS = ['about-us', 'about-app', 'security', 'cookies', 'terms', 'help', 'faq', 'contact'];
const html = Object.fromEntries([...SLUGS, 'privacy'].map((s) => [s, read(`frontend/${s}.html`)]));

const { FOOTER_GROUPS, footerHtml, mountSiteFooter, PROPERTY_DISCLAIMER, DEMO_NOTE } = await import('../../frontend/js/features/siteFooter.js');
const { isEmail, safeHttpsUrl, mailtoHref, contactRoutes, loadSiteInfo, resetSiteInfoCache, EMPTY_INFO } = await import('../../frontend/js/features/siteInfo.js');
const { fillSiteFields } = await import('../../frontend/js/info-page.js');

const ids = (h) => [...h.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);

/* ---- structure and accessibility -------------------------------------------------------------------------------------------------------- */

test('each information page has the shared scaffold: language, title, skip link, one main landmark, footer mount, scripts', () => {
  for (const slug of SLUGS) {
    const h = html[slug];
    assert.match(h, /<html lang="en">/, slug);
    assert.match(h, /<title>[^<]+ · Karachi Property Trust<\/title>/, slug);
    assert.match(h, /<meta name="description" content="[^"]{10,}">/, slug);
    assert.match(h, /<a class="skip" href="#main">/, slug);
    assert.equal((h.match(/<main /g) || []).length, 1, slug);
    assert.match(h, /<main id="main"/, slug);
    assert.match(h, /<footer id="site-footer">/, slug);
    assert.match(h, /<script type="module" src="\/js\/info-page\.js"><\/script>/, slug);
    assert.match(h, /<nav class="info-nav" aria-label="Site">/, slug);
    assert.match(h, /<script src="\/js\/theme-init\.js"><\/script>/, slug);
  }
});

test('no page has an inline handler, inline style or inline script (strict CSP), and every image has an alt attribute', () => {
  for (const [slug, h] of Object.entries(html)) {
    assert.doesNotMatch(h, /\son[a-z]+\s*=/i, `${slug}: inline handler`);
    assert.doesNotMatch(h, /\sstyle\s*=/i, `${slug}: style attribute`);
    assert.doesNotMatch(h, /<style[\s>]/i, `${slug}: style element`);
    assert.doesNotMatch(h, /<script(?![^>]*\ssrc=)/i, `${slug}: inline script`);
    assert.doesNotMatch(h, /javascript:/i, slug);
    for (const img of h.match(/<img\b[^>]*>/g) || []) assert.match(img, /\salt="/, `${slug}: ${img}`);
  }
});

test('each page has exactly one h1, a sensible heading order and unique ids, and every aria reference resolves', () => {
  for (const slug of SLUGS) {
    const h = html[slug];
    const levels = [...h.matchAll(/<h([1-6])[\s>]/g)].map((m) => Number(m[1]));
    assert.equal(levels.filter((l) => l === 1).length, 1, `${slug}: h1 count`);
    levels.reduce((prev, cur) => { assert.ok(cur <= prev + 1, `${slug}: heading jumps from h${prev} to h${cur}`); return cur; }, 1);
    const all = ids(h);
    assert.equal(new Set(all).size, all.length, `${slug}: duplicate ids`);
    for (const m of h.matchAll(/aria-labelledby="([^"]+)"/g)) for (const id of m[1].split(/\s+/)) assert.ok(all.includes(id), `${slug}: aria-labelledby -> ${id}`);
    assert.ok(all.includes('main'), `${slug}: skip-link target`);
  }
});

/* ---- links -------------------------------------------------------------------------------------------------------------------------------- */

const ROUTE_FILES = { '/': 'index.html', '/login': 'login.html', '/messages': 'messages.html', '/privacy': 'privacy.html', ...Object.fromEntries(SLUGS.map((s) => [`/${s}`, `${s}.html`])) };
const HASH_VIEWS = new Set(['verify-document', 'owner-verification']);

function checkHref(href, from, where) {
  if (/^(mailto:|https?:)/.test(href)) return;
  if (href.startsWith('#')) { assert.ok(ids(html[from]).includes(href.slice(1)), `${where}: #${href.slice(1)} missing in ${from}`); return; }
  const [p, frag] = href.split('#');
  if (/^\/(css|js|assets)\//.test(p)) { assert.ok(existsSync(path.join(p.startsWith('/assets') ? path.join(ROOT, 'public') : FE, p)), `${where}: ${p} missing`); return; }
  assert.ok(ROUTE_FILES[p], `${where}: ${href} is not a route`);
  if (frag) {
    if (p === '/') assert.ok(HASH_VIEWS.has(frag), `${where}: ${href}`);
    else assert.ok(ids(read(`frontend/${ROUTE_FILES[p]}`)).includes(frag), `${where}: ${href} target id missing`);
  }
}

test('every internal link on every page resolves to a real route, asset or in-page anchor', () => {
  for (const [slug, h] of Object.entries(html)) for (const m of h.matchAll(/\shref="([^"]*)"/g)) { if (m[1] === '#') continue; checkHref(m[1], slug, slug); }
  const router = read('frontend/js/app/router.js');
  for (const view of HASH_VIEWS) assert.ok(router.includes(`'#${view}'`), `the router maps the deep link #${view} to a view`);
});

test('the placeholder href="#" exists only on anchors that the owner-approved details fill in or hide', () => {
  for (const [slug, h] of Object.entries(html)) for (const a of h.match(/<a\b[^>]*\shref="#"[^>]*>/g) || []) assert.match(a, /data-site-link=/, `${slug}: ${a}`);
});

test('every footer link resolves, and the footer offers only features that exist', () => {
  for (const [, links] of FOOTER_GROUPS) for (const [, href] of links) checkHref(href, 'about-us', `footer ${href}`);
  const text = FOOTER_GROUPS.flat(2).join(' ');
  for (const absent of ['Report a Scam', 'Price Estimation', 'Careers', 'Blog', 'Pricing']) assert.doesNotMatch(text, new RegExp(absent, 'i'), `no link to a feature that does not exist: ${absent}`);
});

/* ---- the global footer ----------------------------------------------------------------------------------------------------------------- */

test('the footer has the four columns, the tagline, the disclaimers and a dynamic copyright year', () => {
  const f = footerHtml(2031);
  assert.match(f, /&copy; 2031 Karachi Property Trust\. All rights reserved\./);
  assert.match(f, /Explore properties with more clarity and confidence\./);
  for (const label of ['Explore', 'About KPT', 'Security &amp; help']) assert.ok(f.includes(`>${label}</h2>`), label);
  for (const label of ['About Us', 'About the App', 'How KPT works', 'Platform features', 'Project information', 'Security', 'Privacy Policy', 'Cookie Policy', 'Terms of Use', 'FAQ', 'Help &amp; Support', 'Accessibility', 'Contact Us', 'Browse properties', 'Verify your document'])
    assert.ok(f.includes(`>${label}</a>`), label);
  assert.ok(f.includes(PROPERTY_DISCLAIMER) && f.includes(DEMO_NOTE));
  assert.match(PROPERTY_DISCLAIMER, /do not guarantee legal title, ownership, document authenticity, or market value/);
  assert.equal(FOOTER_GROUPS.length, 3);
  assert.equal(new Set(f.match(/id="kpt-f-h\d"/g)).size, 3, 'each nav is labelled by its heading');
});

test('the year is the only dynamic value, and is always an integer (no markup can be injected through it)', () => {
  const now = new Date().getFullYear();
  assert.ok(footerHtml().includes(`&copy; ${now} `));
  for (const bad of ['<img src=x onerror=alert(1)>', '2031; drop', NaN, null, undefined, {}, 20.5]) {
    const f = footerHtml(bad);
    assert.ok(f.includes(`&copy; ${now} `), String(bad));
    assert.doesNotMatch(f, /onerror|<img src=x/);
  }
});

const hostStub = () => {
  const legal = { kids: [], appendChild(a) { this.kids.push(a); } };
  return { legal, classes: [], attrs: {}, innerHTML: '', classList: { add() { host.classes.push(...arguments); } }, setAttribute(k, v) { host.attrs[k] = v; }, querySelector: (s) => (s === '#kpt-footer-legal' ? legal : null) };
};
let host;
globalThis.document = { createElement: () => ({ attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, textContent: '' }) };

test('mounting adds the contentinfo landmark and footer markup; a GitHub link appears only for a valid https URL', async () => {
  host = hostStub();
  assert.equal(await mountSiteFooter(host, async () => ({ contact: { github_url: 'https://github.com/example/repo' } })), true);
  assert.deepEqual(host.classes, ['kpt-footer']); assert.equal(host.attrs.role, 'contentinfo'); assert.match(host.innerHTML, /kpt-footer-inner/);
  assert.equal(host.legal.kids.length, 1);
  assert.deepEqual([host.legal.kids[0].attrs.href, host.legal.kids[0].attrs.rel, host.legal.kids[0].textContent], ['https://github.com/example/repo', 'noopener noreferrer', 'GitHub']);
  for (const bad of ['javascript:alert(1)', 'http://github.com/x', 'https://u:p@github.com/x', '', null, 5]) {
    host = hostStub();
    await mountSiteFooter(host, async () => ({ contact: { github_url: bad } }));
    assert.equal(host.legal.kids.length, 0, `no link for ${String(bad)}`);
  }
});

test('the footer still mounts when the site-info request fails, and a missing host is a quiet no-op', async () => {
  host = hostStub();
  assert.equal(await mountSiteFooter(host, async () => { throw new Error('offline'); }), true);
  assert.match(host.innerHTML, /Karachi Property Trust/);
  assert.equal(await mountSiteFooter(null, async () => EMPTY_INFO), false);
});

test('the footer is mounted by the app shell and by every public page; admin and sign-in screens are left alone', () => {
  assert.match(read('frontend/js/main.js'), /import \{ mountSiteFooter \} from '\.\/features\/siteFooter\.js'/);
  assert.match(read('frontend/js/main.js'), /mountSiteFooter\(\);/);
  assert.match(read('frontend/index.html'), /<footer id="site-footer">/);
  for (const page of ['privacy', ...SLUGS]) assert.match(html[page], /<footer id="site-footer">/, page);
  assert.match(read('frontend/404.html'), /<footer id="site-footer">/);
  for (const page of ['admin.html', 'login.html', 'developer-login.html', 'nice-try.html']) assert.doesNotMatch(read(`frontend/${page}`), /id="site-footer"/, page);
});

/* ---- approved contact helpers ------------------------------------------------------------------------------------------------------ */

test('isEmail / safeHttpsUrl / mailtoHref accept only well-formed values', () => {
  for (const ok of ['a@b.co', 'first.last+tag@example.com']) assert.ok(isEmail(ok), ok);
  for (const bad of ['', 'a@b', 'a b@c.co', '<a@b.co>', 'a@b..co', null, 5, 'x'.repeat(300) + '@b.co', 'mailto:a@b.co']) assert.ok(!isEmail(bad), String(bad));
  assert.equal(mailtoHref('a@b.co'), 'mailto:a@b.co'); assert.equal(mailtoHref('nope'), null);
  assert.equal(safeHttpsUrl('https://example.com/x'), 'https://example.com/x');
  for (const bad of ['http://example.com', 'javascript:alert(1)', 'https://u:p@example.com', 'https://example', 'https://exa mple.com', '//example.com', null, 5, 'https://' + 'a'.repeat(400) + '.com']) assert.equal(safeHttpsUrl(bad), null, String(bad));
});

test('contactRoutes lists only valid routes, in a fixed order, and is empty when nothing is approved', () => {
  assert.deepEqual(contactRoutes(EMPTY_INFO), []); assert.deepEqual(contactRoutes(null), []); assert.deepEqual(contactRoutes({}), []);
  const routes = contactRoutes({ contact: { developer_email: 'd@x.co', contact_email: 'c@x.co', support_email: 'bad', github_url: 'https://github.com/a/b', developer_profile_url: 'http://insecure.example' } });
  assert.deepEqual(routes.map((r) => r[0]), ['General contact', 'Developer', 'GitHub project']);
  assert.deepEqual(routes.map((r) => r[3]), ['mailto:c@x.co', 'mailto:d@x.co', 'https://github.com/a/b']);
});

test('loadSiteInfo never throws: network failure, a bad status and a malformed body all mean "not configured"', async () => {
  const cases = [() => Promise.reject(new Error('x')), () => Promise.resolve({ ok: false }), () => Promise.resolve({ ok: true, json: async () => 'text' }),
    () => Promise.resolve({ ok: true, json: async () => ({ contact: 'no' }) }), () => Promise.resolve({ ok: true, json: async () => { throw new Error('bad json'); } })];
  for (const make of cases) { resetSiteInfoCache(); assert.deepEqual(await loadSiteInfo(make), EMPTY_INFO); }
  resetSiteInfoCache();
  const good = await loadSiteInfo(async (url) => { assert.equal(url, '/api/v1/site/info'); return { ok: true, json: async () => ({ contact: { contact_email: 'c@x.co' }, configured: true }) }; });
  assert.equal(good.configured, true);
  resetSiteInfoCache();
});

const el = (attrs = {}, row = null) => ({ attrs, hidden: false, textContent: '', getAttribute(k) { return this.attrs[k] ?? null; }, setAttribute(k, v) { this.attrs[k] = v; }, closest() { return row; } });
function rootOf(fields, links, list = null, when = [], whenNot = []) {
  return { querySelectorAll: (sel) => ({ '[data-site-field]': fields, '[data-site-link]': links, '[data-when-configured]': when, '[data-when-unconfigured]': whenNot }[sel] || []), querySelector: (sel) => (sel === '[data-contact-list]' ? list : null) };
}

test('fillSiteFields writes approved values as text, hides empty rows, links only validated values, and swaps the notices', () => {
  const rowName = el(), rowEmail = el(), rowGit = el();
  const name = el({ 'data-site-field': 'developer_name' }, rowName);
  const email = el({ 'data-site-link': 'developer_email' }, rowEmail), git = el({ 'data-site-link': 'github_url' }, rowGit);
  const list = { children: [], hidden: true, textContent: 'x', append() {}, appendChild(c) { this.children.push(c); } };
  const configured = el(), unconfigured = el();
  globalThis.document.createElement = () => ({ attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, append() {}, textContent: '', className: '' });
  fillSiteFields(rootOf([name], [email, git], list, [configured], [unconfigured]), { contact: { developer_name: '<b>Dev</b>', developer_email: 'd@x.co', github_url: 'javascript:alert(1)', contact_email: 'c@x.co' }, configured: true });
  assert.equal(name.textContent, '<b>Dev</b>', 'set as text, never parsed'); assert.equal(rowName.hidden, false);
  assert.equal(email.attrs.href, 'mailto:d@x.co'); assert.equal(rowEmail.hidden, false);
  assert.equal(rowGit.hidden, true, 'an unsafe URL hides its row'); assert.equal(git.attrs.href, undefined);
  assert.equal(list.hidden, false); assert.equal(list.children.length, 2);
  assert.equal(configured.hidden, false); assert.equal(unconfigured.hidden, true);
  const n2 = el({ 'data-site-field': 'developer_name' }, el()), un2 = el(), co2 = el();
  fillSiteFields(rootOf([n2], [], { children: [], hidden: false, textContent: '', append() {}, appendChild() {} }, [co2], [un2]), EMPTY_INFO);
  assert.equal((n2.closest()).hidden, true); assert.equal(un2.hidden, false); assert.equal(co2.hidden, true);
});

/* ---- truthfulness ------------------------------------------------------------------------------------------------------------------------- */

test('no page claims certainty, official status or invented credentials', () => {
  const forbidden = /\b(guaranteed?|certified|government[- ]approved|officially verified|bank[- ]grade|military[- ]grade|unhackable|100% (secure|safe|accurate)|award[- ]winning|ISO ?27001|SOC ?2|GDPR[- ]compliant|fully compliant)\b/i;
  // a negation ("does not guarantee", "not a guarantee") or a question ("Does verification guarantee ownership?") is not a claim
  const claims = (h) => h.replace(/<[^>]+>/g, ' ').replace(/do(es)? not guarantee|not a guarantee|Does verification guarantee ownership\?/gi, ' ');
  for (const [slug, h] of Object.entries(html)) assert.doesNotMatch(claims(h), forbidden, slug);
  assert.doesNotMatch(claims(PROPERTY_DISCLAIMER), forbidden);
  assert.doesNotMatch(claims(footerHtml()), forbidden);
});

test('required honesty statements are present on the pages that need them', () => {
  const text = (s) => html[s].replace(/<[^>]+>/g, ' ').replace(/&rsquo;/g, "'").replace(/&ldquo;|&rdquo;/g, '"').replace(/\s+/g, ' ');
  assert.match(text('about-app'), /not legal proof/); assert.match(text('about-app'), /fictional/); assert.match(text('about-app'), /does not replace official land-record checks/);
  assert.match(text('about-app'), /A report is an allegation, not proof/); assert.match(text('about-app'), /does not change anyone.s account by itself/);
  assert.match(text('about-app'), /Report A Scam.{1,40}informational report.{1,60}does not send anything/);
  assert.match(text('security'), /has not been run against a real database/); assert.match(text('security'), /No independent security audit/);
  assert.match(text('security'), /whether it is switched on is a deployment setting/);
  assert.match(text('terms'), /Draft for owner and legal review/); assert.match(text('security'), /Draft for owner and legal review/);
  assert.match(text('privacy'), /Draft for owner and legal review/); assert.match(text('privacy'), /No period for deleting messages automatically has been approved yet/);
  assert.match(text('contact'), /There is no contact form/); assert.match(text('contact'), /Contact details have not been published yet/);
  assert.match(text('about-us'), /does not claim to remove property fraud/); assert.match(text('about-us'), /developer profile has not been published yet/);
  assert.match(text('faq'), /does not mean a government office or court confirmed/); assert.match(text('faq'), /The document check reads your file in your browser and does not upload it/);
  assert.equal((html.faq.match(/<details class="qa">/g) || []).length, 12);
});

test('About Us credits exactly the creators the app header credits (same names, same GitHub links), and invents no role or biography', () => {
  const pairs = (h, re) => [...h.matchAll(re)].map((m) => [m[1], m[2]]);
  const shell = pairs(read('frontend/index.html'), /<a href="(https:\/\/github\.com\/[^"]+)" target="_blank" rel="noopener noreferrer"><img class="creators-avatar"[^>]*><span>([^<]+)<\/span><\/a>/g);
  const about = pairs(html['about-us'], /<li><span class="k">([^<]+)<\/span><a href="(https:\/\/github\.com\/[^"]+)" target="_blank" rel="noopener noreferrer">/g).map(([n, u]) => [u, n]);
  assert.equal(shell.length, 2); assert.deepEqual(about, shell);
  assert.match(html['about-us'], /roles and biographies have not been provided yet/);
});

test('the price accuracy quoted on the pages is the measured figure from docs/PRICE_MODEL_EVALUATION.md, and promises nothing more', () => {
  const doc = read('docs/PRICE_MODEL_EVALUATION.md');
  for (const measured of ['18.6%', '35.9%', '0.5059', '57%']) assert.ok(doc.includes(measured), `the evaluation records ${measured}`);
  const about = html['about-app'].replace(/<[^>]+>/g, ' ').replace(/&rsquo;/g, "'").replace(/\s+/g, ' ');
  assert.match(about, /typical error is about 19% for areas the data contains, and about 36% for an area it does not contain/);
  assert.match(about, /The price range it shows is a typical range, not a guarantee/);
  assert.match(html.faq, /about 19% for known areas and about 36% for an area the data does not contain/);
  for (const page of ['about-app', 'faq']) assert.doesNotMatch(html[page].replace(/<[^>]+>/g, ' '), /\b(accurate to|precise|reliable valuation|exact price)\b/i, page);
});

test('the cookie table is identical on the Cookie Policy and privacy pages and lists exactly the cookies documented in COOKIES.md', () => {
  const names = (h) => [...h.matchAll(/<tr>\s*<td><code>([^<]+)<\/code>/g)].map((m) => m[1]).sort();
  const a = names(html.cookies), b = names(html.privacy);
  assert.ok(a.length >= 4, 'cookies found'); assert.deepEqual(a, b);
  const doc = read('docs/COOKIES.md');
  for (const n of a) assert.ok(doc.includes(n), `${n} is documented`);
  assert.match(html.cookies, /does not collect analytics today/);
});

/* ---- the flowcharts ----------------------------------------------------------------------------------------------------------------------- */

const svgs = [...html['about-app'].matchAll(/<svg viewBox="0 0 (\d+) (\d+)"[\s\S]*?<\/svg>/g)].map((m) => ({ w: Number(m[1]), h: Number(m[2]), src: m[0] }));
const num = (s, k) => Number((new RegExp(`${k}="([\\d.]+)"`).exec(s) || [])[1]);

test('about-app has exactly four flowcharts, each an accessible image with a title, a description and a caption', () => {
  assert.equal(svgs.length, 4);
  const titles = svgs.map((s) => /<title id="t-([a-z]+)">([^<]+)</.exec(s.src));
  assert.deepEqual(titles.map((m) => m[1]), ['general', 'document', 'moderation', 'architecture']);
  for (const [i, s] of svgs.entries()) {
    const id = titles[i][1];
    assert.match(s.src, /role="img"/); assert.match(s.src, new RegExp(`aria-labelledby="t-${id} d-${id}"`)); assert.match(s.src, new RegExp(`<desc id="d-${id}">[^<]{40,}</desc>`));
    assert.match(s.src, new RegExp(`<marker id="ah-${id}"`)); assert.equal((s.src.match(/marker-end="url\(#ah-/g) || []).length > 0, true);
  }
  assert.equal((html['about-app'].match(/<figcaption>/g) || []).length, 4);
  assert.equal((html['about-app'].match(/class="flow-scroll" tabindex="0" role="group"/g) || []).length, 4, 'wide diagrams scroll and can be focused by keyboard');
});

test('flowchart geometry: every box is inside the canvas, no two boxes overlap, every arrow stays on the canvas, and text fits its box', () => {
  for (const [i, s] of svgs.entries()) {
    const rects = [...s.src.matchAll(/<rect class="(fc-node|fc-decision)[^"]*" x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"/g)].map((m) => ({ x: +m[2], y: +m[3], w: +m[4], h: +m[5] }));
    assert.ok(rects.length >= 6, `diagram ${i}`);
    for (const r of rects) { assert.ok(r.x >= 0 && r.y >= 0 && r.x + r.w <= s.w && r.y + r.h <= s.h, `diagram ${i}: box outside canvas ${JSON.stringify(r)}`); }
    for (let a = 0; a < rects.length; a++) for (let b = a + 1; b < rects.length; b++) {
      const A = rects[a], B = rects[b];
      assert.ok(A.x + A.w <= B.x || B.x + B.w <= A.x || A.y + A.h <= B.y || B.y + B.h <= A.y, `diagram ${i}: boxes overlap ${JSON.stringify(A)} ${JSON.stringify(B)}`);
    }
    for (const m of s.src.matchAll(/<polyline[^>]*points="([^"]+)"/g)) for (const p of m[1].split(' ')) { const [x, y] = p.split(',').map(Number); assert.ok(x >= 0 && x <= s.w && y >= 0 && y <= s.h, `diagram ${i}: arrow point ${p}`); }
    for (const m of s.src.matchAll(/<text class="(fc-label|fc-sub)" x="([\d.]+)" y="([\d.]+)">([^<]*)</g)) {
      const [, cls, x, y, txt] = m; const cx = +x, cy = +y;
      const box = rects.find((r) => cx === r.x + r.w / 2 && cy >= r.y && cy <= r.y + r.h);
      assert.ok(box, `diagram ${i}: text "${txt}" is not inside a box`);
      const per = cls === 'fc-label' ? 7.6 : 6.6;
      assert.ok(txt.replace(/&amp;|&rsquo;/g, 'x').length * per <= box.w - 8, `diagram ${i}: "${txt}" (${txt.length} chars) does not fit a ${box.w}px box`);
    }
  }
});

test('the document flowchart uses the existing three outcomes and puts each on the branch the verification rules say', () => {
  const doc = svgs[1].src;
  for (const word of ['VERIFIED', 'NOT VERIFIED', 'UNABLE TO VERIFY']) assert.ok(doc.includes(`>${word}<`), word);
  assert.doesNotMatch(doc, /LIKELY ORIGINAL|FORGED|GENUINE|AUTHENTIC/i, 'no invented outcome');
  const rules = read('docs/VERIFICATION.md');
  for (const claim of ['nothing is uploaded', 'unable_to_verify', 'not_verified', 'proven']) assert.ok(rules.includes(claim), `VERIFICATION.md says ${claim}`);
  assert.match(doc, /Not legal proof/); assert.match(doc, /Needs an account/); assert.match(doc, /Not uploaded/);
});

test('the general, moderation and architecture charts describe only things the code has', () => {
  const [general, , moderation, arch] = svgs.map((s) => s.src);
  for (const t of ['Login page', 'Home: browse and search', 'Property details', 'Verify this property', 'Saved properties', 'Document check']) assert.ok(general.includes(`>${t}<`), t);
  assert.match(moderation, /No account is changed automatically/); assert.match(moderation, /audit log/); assert.match(moderation, /Report status: RESOLVED/);
  assert.match(moderation, /3 to 500 characters/);
  for (const t of ['Flask API (/api/v1)', 'Database', 'Property datasets', 'Price model', 'Gemini (Google)', 'Redis (Upstash), optional']) assert.ok(arch.includes(`>${t}<`), t);
  assert.match(arch, /PostgreSQL adapter/);
  const guard = read('frontend/js/services/sessionUser.js');
  for (const v of ['verify', 'savedlist', 'ownerverify', 'verify-document']) assert.ok(guard.includes(`'${v}'`), `guests are blocked from ${v}, as the flowchart says`);
  const backend = read('backend/services/messaging_service.py');
  assert.match(backend, /3 <= len\(reason\.strip\(\)\) <= 500/);
});
