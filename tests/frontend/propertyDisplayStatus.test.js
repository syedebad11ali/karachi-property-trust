import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { installDom } from './helpers/domStub.js';

/* G6.2a D2: every "Verified" badge on a property must come from that property's own checks (overallStatus), never from a constant.
 * Before this change a constant (DEMO_PROPERTY_DISPLAY_STATUS = 'verified') and two hard-coded strings made the home card, featured
 * carousel, detail page, verification list and report overall result say "Verified" for every property, including p5 whose own checks
 * hold two issues. The previous version of this test asserted that on purpose; this one asserts the opposite.
 *
 * Property-level statuses (existing, no new state invented): verified | review | issue | unchecked.
 * Rule: "verified" only when EVERY category is exactly 'verified'. A missing, misspelled, wrong-case or otherwise unknown value counts as
 * 'unchecked' ("Not Checked"), never as verified. Document-verification statuses (not_verified / unable_to_verify ...) are a separate
 * vocabulary covered by documentStatusDisplay.test.js. */
installDom();
const { renderHome } = await import('../../frontend/js/features/home.js');
const { featuredCardHTML } = await import('../../frontend/js/features/featured.js');
const { renderDetail, renderReport, renderSubList, renderVerify } = await import('../../frontend/js/features/property.js');
const { PROPERTIES, CATS, STATUS_META } = await import('../../frontend/js/data/properties.js');
const { overallStatus, safeStatus, statusMeta } = await import('../../frontend/js/domain/propertyStatus.js');
const { state } = await import('../../frontend/js/state/store.js');

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
/* status -> [badge class, tone class, visible text, modifier class on the home card / featured line] */
const SHOWN = {
  verified: ['status-verified', 'tone-ok', '✓ Verified', ''],
  review: ['status-review', 'tone-warn', '⚠ Review Required', 'warn'],
  issue: ['status-issue', 'tone-bad', '! Potential Issue', 'bad'],
  unchecked: ['status-unchecked', 'tone-mute', '– Not Checked', 'mute'],
};
for (const p of PROPERTIES) state.saved.add(p.id);

/* what each display site shows for one property: [visible text, the css class that carries the colour] */
function shownAt(p) {
  const home = renderHome().split('<div class="pcard">').slice(1).find((s) => s.includes(`nav('detail','${p.id}')`));
  const hm = home && home.match(/class="vrow([^"]*)">([^<]*)</);
  const fm = featuredCardHTML(p, 0, 1).match(/class="fc-verif([^"]*)">([^<]*)</);
  const dm = renderDetail(p.id).match(/class="d-stat (tone-[a-z]+)">([^<]*)</);
  const list = (kind) => {
    const row = renderSubList(kind).split('<div class="vprop u-margin-bottom-10px">').slice(1).find((s) => s.includes(`Property ID: ${p.id}`));
    const m = row && row.match(/class="status-badge (status-[a-z]+)[^"]*">([^<]*)</);
    return m && [m[2], m[1]];
  };
  const rm = renderReport(p.id).match(/Overall Result<\/h4>\s*<span class="status-badge (status-[a-z]+)[^"]*">([^<]*)</);
  return {
    home: hm && [hm[2], hm[1].trim()], featured: fm && [fm[2], fm[1].trim()], detail: dm && [dm[2], dm[1]],
    verifications: list('verifications'), saved: list('saved'), reports: list('reports'), report: rm && [rm[2], rm[1]],
  };
}
const expectedAt = (s) => ({
  home: [SHOWN[s][2], SHOWN[s][3]], featured: [SHOWN[s][2], SHOWN[s][3]], detail: [SHOWN[s][2], SHOWN[s][1]],
  verifications: [SHOWN[s][2], SHOWN[s][0]], saved: [SHOWN[s][2], SHOWN[s][0]], reports: [SHOWN[s][2], SHOWN[s][0]], report: [SHOWN[s][2], SHOWN[s][0]],
});

function withVerification(id, verification, fn) {
  const p = PROPERTIES.find((x) => x.id === id);
  const original = p.verification;
  p.verification = verification;
  try { return fn(p); } finally { p.verification = original; }
}
const allCats = (value) => Object.fromEntries(CATS.map(([k]) => [k, { status: value, note: 'n' }]));

/* ---- the real records ---------------------------------------------------------------------------------------------------------------- */

test('every property shows its OWN overall status at all seven display sites (home, featured, detail, three lists, report)', () => {
  assert.equal(PROPERTIES.length, 8);
  for (const p of PROPERTIES) assert.deepEqual(shownAt(p), expectedAt(overallStatus(p)), `${p.id} (${overallStatus(p)})`);
});

test('no demo property has every check verified, so none shows Verified anywhere', () => {
  for (const p of PROPERTIES) {
    assert.notEqual(overallStatus(p), 'verified', `${p.id}: if a record is ever made fully verified this test needs a deliberate update`);
    for (const [site, [text]] of Object.entries(shownAt(p))) assert.notEqual(text, '✓ Verified', `${p.id}/${site}`);
  }
});

test('p5 (two issues, two reviews): Potential Issue everywhere, never Verified and never a green style', () => {
  const p = PROPERTIES.find((x) => x.id === 'p5');
  assert.equal(overallStatus(p), 'issue');
  for (const [site, [text, css]] of Object.entries(shownAt(p))) {
    assert.equal(text, '! Potential Issue', `p5/${site}`);
    assert.ok(css !== '' && css !== 'status-verified' && css !== 'tone-ok', `p5/${site}: must carry a non-green style, got "${css}"`);
  }
  assert.match(renderVerify('p5'), /vitem-status issue">Potential Issue</);
  assert.doesNotMatch(renderDetail('p5') + renderReport('p5'), /✓ Verified/);
});

test('the Report A Scam list, the report rows and the verification categories keep showing the individual check results', () => {
  const html = renderSubList('reports');
  assert.match(html, /Review Required/);
  assert.match(html, /Potential Issue/);
  assert.match(html, /Not Checked/);
  assert.doesNotMatch(html, /status-badge status-verified[^"]*">✓ Verified/);
  const verify = renderVerify('p2');
  assert.match(verify, /Review Required/);
  assert.match(verify, /Not Checked/);
  for (const p of PROPERTIES) {
    const report = renderReport(p.id);
    for (const [key, label] of CATS) {
      const m = STATUS_META[p.verification[key].status];
      assert.ok(report.includes(`<span>${label}</span><span class="status-badge ${m.color}">${m.icon} ${m.label}</span>`), `${p.id}/${key}`);
    }
  }
});

/* ---- a genuinely verified property still shows Verified ------------------------------------------------------------------------------- */

test('a property whose every check is verified shows Verified (green) at all seven sites', () => {
  withVerification('p2', allCats('verified'), (p) => {
    assert.equal(overallStatus(p), 'verified');
    assert.deepEqual(shownAt(p), expectedAt('verified'));
  });
});

test('one check short of verified is not verified: the worst check decides (issue > review > unchecked)', () => {
  const cases = [
    ['verified', 'review', 'review'], ['verified', 'issue', 'issue'], ['verified', 'unchecked', 'unchecked'],
    ['review', 'issue', 'issue'], ['unchecked', 'review', 'review'], ['unchecked', 'issue', 'issue'],
  ];
  for (const [base, one, expected] of cases) {
    const v = allCats(base); v[CATS[3][0]] = { status: one, note: 'n' };
    withVerification('p3', v, (p) => {
      assert.equal(overallStatus(p), expected, `${base} + one ${one}`);
      assert.deepEqual(shownAt(p), expectedAt(expected), `${base} + one ${one}`);
    });
  }
  withVerification('p3', allCats('unchecked'), (p) => assert.equal(overallStatus(p), 'unchecked'));
  withVerification('p3', allCats('review'), (p) => assert.equal(overallStatus(p), 'review'));
});

/* ---- missing, invalid and hostile values fail safe ---------------------------------------------------------------------------------- */

const INVALID = [undefined, null, '', ' ', 'Verified', 'VERIFIED', 'verified ', 'true', 'ok', 'passed', 'not_verified', 'unable_to_verify', 0, 1, true, false, {}, [], ['verified'], 'constructor', 'toString', '__proto__', 'hasOwnProperty'];

test('one missing/invalid check among verified ones: overall is Not Checked, never Verified, and nothing throws', () => {
  for (const bad of INVALID) {
    const v = allCats('verified'); v[CATS[2][0]] = { status: bad, note: 'n' };
    withVerification('p4', v, (p) => {
      const label = `invalid ${typeof bad} ${String(bad)}`;
      assert.equal(overallStatus(p), 'unchecked', label);
      assert.deepEqual(shownAt(p), expectedAt('unchecked'), label);
      const verify = renderVerify(p.id);   // the category row for the invalid value reads Not Checked; the other rows are unchanged
      assert.match(verify, /vitem-status unchecked">Not Checked</, label);
      assert.equal((verify.match(/vitem-status verified">Verified</g) || []).length, CATS.length - 1, label);
    });
  }
});

test('a category with no entry, an entry without a status, or no verification object at all: Not Checked and no exception', () => {
  const noCategory = allCats('verified'); delete noCategory[CATS[0][0]];
  const noStatus = allCats('verified'); noStatus[CATS[1][0]] = { note: 'only a note' };
  const nullEntry = allCats('verified'); nullEntry[CATS[4][0]] = null;
  for (const [label, v] of [['category missing', noCategory], ['status missing', noStatus], ['entry null', nullEntry], ['verification undefined', undefined], ['verification null', null], ['verification empty', {}]]) {
    withVerification('p6', v, (p) => {
      assert.equal(overallStatus(p), 'unchecked', label);
      assert.deepEqual(shownAt(p), expectedAt('unchecked'), label);
    });
  }
  // a malformed record handed straight to the featured card
  assert.match(featuredCardHTML({ id: 'x1', title: 't', area: 'a', priceLabel: 'p', image: 'i.jpg' }, 0, 1), /class="fc-verif mute">– Not Checked</);
  assert.equal(overallStatus(undefined), 'unchecked');
  assert.equal(overallStatus(null), 'unchecked');
  assert.equal(overallStatus({}), 'unchecked');
});

test('every invalid value is Not Checked at all seven sites even when ALL categories are invalid', () => {
  for (const bad of INVALID) withVerification('p7', allCats(bad), (p) => assert.deepEqual(shownAt(p), expectedAt('unchecked'), `${typeof bad} ${String(bad)}`));
});

test('safeStatus and statusMeta: only the four known values pass, everything else is unchecked', () => {
  for (const s of ['verified', 'review', 'issue', 'unchecked']) { assert.equal(safeStatus(s), s); assert.equal(statusMeta(s), STATUS_META[s]); }
  for (const bad of INVALID) { assert.equal(safeStatus(bad), 'unchecked'); assert.equal(statusMeta(bad), STATUS_META.unchecked); }
});

/* ---- no hard-coded badge left ------------------------------------------------------------------------------------------------------- */

function* sources(dir) {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, e.name);
    if (e.isDirectory()) yield* sources(full);
    else if (/\.(js|html)$/.test(e.name) && statSync(full).size < 2e6) yield full;
  }
}

test('no frontend source hard-codes a Verified badge or reads a display-status constant', () => {
  const offenders = [];
  for (const file of sources(path.join(ROOT, 'frontend'))) {
    const rel = path.relative(ROOT, file).split(path.sep).join('/');
    readFileSync(file, 'utf8').split('\n').forEach((line, i) => {
      if (/DEMO_PROPERTY_DISPLAY_STATUS/.test(line) && !/^\s*(\/\/|\/\*|\*)/.test(line)) offenders.push(`${rel}:${i + 1} display-status constant`);
      if (/(✓|&#10003;|&check;|&#x2713;)\s*Verified/.test(line) && rel !== 'frontend/js/data/properties.js') offenders.push(`${rel}:${i + 1} hard-coded "Verified" badge text`);
    });
  }
  assert.deepEqual(offenders, []);
});

test('the report says the statuses are demonstration values and still makes no official-authentication claim', () => {
  const html = renderReport('p1');
  assert.match(html, /demonstration values/);
  assert.match(html, /not an official land-registry, bank, or court authentication/);
  assert.doesNotMatch(html, /government|official verification|officially verified|authenticated by/i);
});

test('Verify This Property follows Chat with seller in the same two-column action row', () => {
  const html = renderDetail('p1');
  const chat = html.indexOf('>Chat with seller</button>');
  const verify = html.indexOf('>🛡 Verify This Property</button>');
  assert.ok(chat >= 0 && verify > chat);
  assert.match(html.slice(html.indexOf('<div class="action-row">'), html.indexOf('</div>', html.indexOf('<div class="action-row">'))), /class="btn btn-primary"[^>]*>Chat with seller[\s\S]*class="verify-cta-btn"/);
});
