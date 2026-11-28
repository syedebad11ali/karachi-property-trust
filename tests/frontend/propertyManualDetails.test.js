import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { installDom } from './helpers/domStub.js';

/* G6.2a D7: the "Enter property & owner details" form on the property verification page used to end in a "Save Details" button whose
 * handler read none of the three inputs, stored nothing and only flashed "✓ Saved" for 2.2 s. A private CNIC was typed in and the page
 * claimed it had been saved.
 *
 * What the code does now (no persistence exists that is fit for this data, and none was invented): the form is an on-page notepad.
 * Nothing typed is read, stored, sent or checked; the page says so; the false button and message are gone; a real "Clear fields" action
 * lets the visitor wipe what they typed; and the page points to the two EXISTING verification actions (document check, owner-name check).
 * Also: the Owner Name input is no longer pre-filled with the listing's owner (the field is for what the visitor's own document says, so a pre-fill
 * defeats the comparison). The verification page header and the report also show the owner only to an account session. The router already refuses
 * these views to guests (GUEST_BLOCKED_VIEWS), so those two changes are defence in depth, not a leak that was reachable through the normal UI.
 *
 * "Successful save" and "failed save" cases do not exist: there is no save. Those requirements are covered by proving that no save action,
 * request or storage write can happen and that nothing on the page claims otherwise. */
const { document } = installDom();
globalThis.window.location = globalThis.location = { hash: '', pathname: '/', search: '' };
globalThis.history = { replaceState() {}, pushState() {} };
globalThis.requestAnimationFrame = (fn) => fn();
let dialogs = [];
document.activeElement = null;
document.removeEventListener = () => {};
document.body.appendChild = (node) => { dialogs.push(node); return node; };
const origCreate = document.createElement;
document.createElement = () => { const e = origCreate(); e.isConnected = true; e.remove = () => { e.isConnected = false; dialogs = dialogs.filter((d) => d !== e); }; return e; };

/* every network call and every browser-storage write is recorded; the tests assert both stay empty for this form */
let fetchCalls = [];
const storageWrites = [];
const recordingStorage = () => new Proxy({}, {
  get: (_t, k) => (k === 'setItem' ? (key, val) => { storageWrites.push(['setItem', String(key), String(val)]); }
    : k === 'getItem' ? () => null : k === 'removeItem' || k === 'clear' ? () => {} : k === 'length' ? 0 : undefined),
  set: (_t, k, v) => { storageWrites.push(['set', String(k), String(v)]); return true; },
});
Object.defineProperty(globalThis, 'localStorage', { value: recordingStorage(), configurable: true });
Object.defineProperty(globalThis, 'sessionStorage', { value: recordingStorage(), configurable: true });
const beacons = [];
globalThis.navigator.sendBeacon = (...a) => { beacons.push(a); return true; };
function stubSession(user) {
  globalThis.fetch = (url, init) => {
    fetchCalls.push([String(url), (init && init.method) || 'GET']);
    return Promise.resolve({ ok: true, status: 200, text: async () => JSON.stringify({ user }) });
  };
}

const { renderVerify, renderReport } = await import('../../frontend/js/features/property.js');
const { PROPERTIES } = await import('../../frontend/js/data/properties.js');
const { ACTIONS } = await import('../../frontend/js/ui/actions.js');
const { dispatch } = await import('../../frontend/js/ui/dispatch.js');
const { resetSessionUser, loadSessionUser } = await import('../../frontend/js/services/sessionUser.js');

const ROW = { id: 'u1', name: 'Sara', must_change_password: false };
const SESSIONS = [['signed-out visitor', null], ['guest', { ...ROW, role: 'guest' }], ['registered user', { ...ROW, role: 'user' }], ['admin', { ...ROW, role: 'admin' }]];
async function sessionAs(user) { resetSessionUser(); stubSession(user); await loadSessionUser(); fetchCalls = []; }
const click = (call) => dispatch(ACTIONS, 'click', { target: { getAttribute: (n) => (n === 'data-onclick' ? call : null), parentElement: null }, preventDefault() {} });
const NOTE = 'Nothing typed here is saved, sent or checked';

/* ---- the false save is gone ---------------------------------------------------------------------------------------------------------- */

test('there is no Save Details button, no "Saved" confirmation element and no save action', () => {
  for (const p of PROPERTIES) {
    const html = renderVerify(p.id);
    assert.doesNotMatch(html, /Save Details/i, p.id);
    assert.doesNotMatch(html, /saveManualInfo|savedmsg|saved-msg|✓ Saved/, p.id);
  }
  assert.ok(!Object.keys(ACTIONS).some((k) => /^save(Manual|Details|Owner|Cnic)/i.test(k)), 'no save action is registered');
  assert.equal(ACTIONS.saveManualInfo, undefined);
});

test('the page says plainly that nothing typed is saved, sent or checked, and claims no success of any kind', () => {
  for (const p of PROPERTIES) {
    const html = renderVerify(p.id);
    const start = html.indexOf('<div class="mini-form">');   // the form and the checks under it (the category's static demo note above it is a D2 limitation, not form text)
    const panel = html.slice(start, html.indexOf('id="vitem-', start));
    assert.ok(panel.includes(NOTE), `${p.id}: honest note`);
    assert.match(panel, /gone when you leave|lost when you leave|cleared when you leave/i, `${p.id}: says it is temporary`);
    const withoutNote = panel.replace(/Nothing typed here is saved, sent or checked[^<]*/, '').replace(/Checking an uploaded document against this specific property is not available[^<]*/, '');   // the two denials
    assert.doesNotMatch(withoutNote, /\b(saved|stored|submitted|recorded|uploaded|sent)\b/i, `${p.id}: a success-sounding word outside the denial`);
    assert.doesNotMatch(withoutNote, /✓|&#10003;/, `${p.id}: a tick mark`);
  }
});

test('a stale or injected saveManualInfo(...) attribute does nothing: no error, no value change, no message, no request', async () => {
  await sessionAs({ ...ROW, role: 'user' });
  for (const k of ['cnic', 'plot', 'ownername']) document.getElementById(`${k}-p1`).value = `typed-${k}`;
  document.getElementById('savedmsg-p1').style.display = 'none';
  assert.doesNotThrow(() => click("saveManualInfo('p1')"));
  assert.deepEqual(['cnic', 'plot', 'ownername'].map((k) => document.getElementById(`${k}-p1`).value), ['typed-cnic', 'typed-plot', 'typed-ownername']);
  assert.equal(document.getElementById('savedmsg-p1').style.display, 'none', 'nothing was shown');
  assert.deepEqual(fetchCalls, []);
});

/* ---- the fields are preserved, the owner is not pre-filled -------------------------------------------------------------------------- */

test('the three inputs and their labels are preserved; plot keeps its listing value; owner name and CNIC start empty', () => {
  for (const p of PROPERTIES) {
    const html = renderVerify(p.id);
    for (const [id, label] of [[`cnic-${p.id}`, 'Owner CNIC'], [`plot-${p.id}`, 'Plot / Survey Number'], [`ownername-${p.id}`, 'Owner Name']]) {
      assert.ok(html.includes(`<label for="${id}">${label}</label>`), `${p.id}: label ${label}`);
      assert.ok(html.includes(`<input id="${id}"`), `${p.id}: input ${id}`);
    }
    assert.match(html, new RegExp(`<input id="plot-${p.id}"[^>]*value="${p.plot === '—' ? '' : p.plot}"`), `${p.id}: plot`);
    assert.match(html, new RegExp(`<input id="ownername-${p.id}"(?![^>]*value="[^"]+")`), `${p.id}: owner name not pre-filled`);
    assert.match(html, new RegExp(`<input id="cnic-${p.id}"(?![^>]*value="[^"]+")[^>]*placeholder="e\\.g\\. 00000-0000000-0"`), `${p.id}: cnic empty with synthetic placeholder`);
    for (const id of ['cnic', 'ownername']) assert.match(html, new RegExp(`<input id="${id}-${p.id}"[^>]*autocomplete="off"`), `${p.id}: ${id} autocomplete off`);
  }
});

const formRegion = (html) => html.slice(html.indexOf('<div class="mini-form">'), html.indexOf('<div class="upload-box"'));
for (const [label, user] of SESSIONS) {
  test(`${label}: the form never pre-fills the owner's name and rendering makes no request`, async () => {
    await sessionAs(user);
    for (const p of PROPERTIES) {
      const form = formRegion(renderVerify(p.id));
      assert.ok(form.includes('id="ownername-'), `${label}/${p.id}: form found`);
      assert.ok(!form.includes(p.owner), `${label}/${p.id}: owner name inside the form`);
    }
    assert.deepEqual(fetchCalls, [], 'rendering the form makes no request');
  });
}

for (const [label, user] of SESSIONS.slice(0, 2)) {
  test(`${label}: neither the verification page nor the report shows the owner's name (the D5 guest hiding is not undone)`, async () => {
    await sessionAs(user);
    for (const p of PROPERTIES) {
      for (const [what, html] of [['verification page', renderVerify(p.id)], ['report', renderReport(p.id)]]) {
        assert.ok(!html.includes(p.owner), `${label}/${p.id}: owner name in the ${what}`);
        assert.ok(html.includes(p.sellerType) && /Listed by/.test(html), `${label}/${p.id}: seller type shown instead in the ${what}`);
      }
    }
  });
}

for (const [label, user] of SESSIONS.slice(2)) {
  test(`${label}: the verification page header and the report still show the (synthetic) owner`, async () => {
    await sessionAs(user);
    for (const p of PROPERTIES) {
      assert.ok(renderVerify(p.id).includes(`Owner: ${p.owner}</div>`), `${label}/${p.id}: header`);
      assert.ok(renderReport(p.id).includes(`<span>Owner</span><span>${p.owner}</span>`), `${label}/${p.id}: report row`);
    }
  });
}

/* ---- typing, clearing, missing inputs ------------------------------------------------------------------------------------------------- */

test('entering owner name, CNIC and plot, then clicking Clear fields, empties all three and shows nothing', async () => {
  await sessionAs({ ...ROW, role: 'user' });
  for (const p of PROPERTIES.slice(0, 3)) {
    renderVerify(p.id);
    const values = { cnic: '00000-0000999-0', plot: 'Plot 77-B', ownername: 'Someone Typed' };
    for (const [k, v] of Object.entries(values)) document.getElementById(`${k}-${p.id}`).value = v;
    assert.match(renderVerify(p.id), /clearManualInfo\('/, 'the button is on the page');
    click(`clearManualInfo('${p.id}')`);
    for (const k of Object.keys(values)) assert.equal(document.getElementById(`${k}-${p.id}`).value, '', `${p.id}/${k} cleared`);
  }
  assert.equal(typeof ACTIONS.clearManualInfo, 'function');
});

test('Clear fields only touches its own property form and does not throw when inputs are missing or already empty', () => {
  document.getElementById('plot-p2').value = 'keep-me';
  document.getElementById('cnic-p1').value = 'wipe-me';
  click("clearManualInfo('p1')");
  assert.equal(document.getElementById('plot-p2').value, 'keep-me');
  assert.equal(document.getElementById('cnic-p1').value, '');
  assert.doesNotThrow(() => ACTIONS.clearManualInfo('p-does-not-exist'));
  assert.doesNotThrow(() => ACTIONS.clearManualInfo(undefined));
  assert.doesNotThrow(() => ACTIONS.clearManualInfo('p1'));   // already empty
  assert.equal(document.getElementById('cnic-p1').value, '');
});

/* ---- nothing leaves the page, nothing lands in browser storage ----------------------------------------------------------------------- */

for (const [label, user] of SESSIONS) {
  test(`${label}: typing sensitive values and using every control writes nothing to storage and sends nothing`, async () => {
    await sessionAs(user);
    storageWrites.length = 0; beacons.length = 0;
    const sensitive = ['00000-0000777-0', '0000000007770', 'Typed Person Name', 'Survey 12/34'];
    renderVerify('p5');
    document.getElementById('cnic-p5').value = sensitive[0]; document.getElementById('plot-p5').value = sensitive[3]; document.getElementById('ownername-p5').value = sensitive[2];
    click("saveManualInfo('p5')"); click("clearManualInfo('p5')"); click("toggleOpen('vitem-documents')");
    document.getElementById('cnic-p5').value = sensitive[1];
    assert.deepEqual(storageWrites, [], 'no localStorage / sessionStorage write');
    assert.deepEqual(fetchCalls, [], 'no network request');
    assert.deepEqual(beacons, [], 'no beacon');
    assert.ok(!JSON.stringify([storageWrites, fetchCalls, beacons]).match(/0000777|Typed Person|Survey 12/), 'typed values appear in no outgoing channel');
  });
}

test('the source of the form uses no storage, network, cookie or beacon API', () => {
  const src = readFileSync(new URL('../../frontend/js/features/property.js', import.meta.url), 'utf8');
  assert.doesNotMatch(src, /localStorage|sessionStorage|indexedDB|document\.cookie|sendBeacon|XMLHttpRequest|\bfetch\s*\(|\bapi\s*\(|postJson|fetchJson/);
  assert.doesNotMatch(src, /import[^;\n]*core\/(storage|http)/, 'property.js imports no storage or http module');
});

/* ---- connection to the existing verification actions, CSP --------------------------------------------------------------------------- */

test('the panel points to the existing document check and owner-name check, with no inline handler or style', () => {
  for (const p of PROPERTIES) {
    const html = renderVerify(p.id);
    const panel = html.slice(html.indexOf('id="vitem-documents"'), html.indexOf('id="vitem-', html.indexOf('id="vitem-documents"') + 10));
    assert.match(panel, /data-onclick="openVerifyDocument\(\)">Open document check</);
    assert.match(panel, /data-onclick="nav\('ownerverify'\)">Open owner-name check</);
    assert.ok(!/\son(click|change|input|load|error)\s*=/i.test(panel) && !/\sstyle\s*=/i.test(panel), `${p.id}: inline handler or style`);
  }
  assert.equal(typeof ACTIONS.openVerifyDocument, 'function');
  assert.equal(typeof ACTIONS.nav, 'function');
});

test('the earlier honest-upload wording from G6.2a-1 is still there', () => {
  const html = renderVerify('p1');
  assert.match(html, /no file is read or checked here/);
  assert.doesNotMatch(html, /Reference match/);
});
