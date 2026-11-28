import test from 'node:test';
import assert from 'node:assert/strict';
import { installDom } from './helpers/domStub.js';

/* G6.2a D2 (document side): the document result screens and the "My Document Checks" list must show the status the check actually produced.
 *
 * Two vocabularies already exist and are kept apart (no state is invented):
 *   upload pipeline  (AUTO_STATUS_META):  verified | not_verified | suspicious | unable_to_verify      (+ ocr_failed, which has its own screen)
 *   manual pipeline  (DOC_STATUS_META):   likely_original | review_required | potentially_forged | unable_to_determine
 * Rules proven here: the green "verified" look appears only for a result whose status is exactly verified (upload) / likely_original (manual);
 * a missing, unknown, wrong-case or prototype-name status shows the existing "unable" state and never a verified one; not_verified and
 * unable_to_verify stay distinct; the history list can show upload results (before this change it threw for every one of them). */
installDom();
const { renderVerifyDocument } = await import('../../frontend/js/features/verifyDocument/views.js');
const { docState, docHistory } = await import('../../frontend/js/state/store.js');
const { AUTO_STATUS_META, DOC_STATUS_META } = await import('../../frontend/js/data/documentTypes.js');

const INVALID = [undefined, null, '', 'Verified', 'VERIFIED', 'verified ', 'ok', 'passed', 'true', 'bogus', 0, 1, true, {}, [], 'constructor', 'toString', '__proto__', 'hasOwnProperty'];

const autoResult = (status) => ({
  pipeline: 'auto', status, checks: [{ ok: null, text: 'x' }], reasons: [], limitations: ['Verified against available application records only. Official authentication has not been performed.'],
  extraction: { documentType: { type: 'Sale Deed' }, profile: { fields: ['name', 'plot', 'cnic'] }, ownerName: { found: false }, plotNumber: { found: false }, cnic: { found: false } },
  matchedPropertyId: null, hasFile: true, method: 'upload', timestamp: 1700000000000, fileMeta: null,
});
const manualResult = (status) => ({
  pipeline: 'manual', status, docType: 'Sale Deed', fields: {}, checks: [{ ok: null, text: 'x' }], reasons: [], limitations: ['limits'],
  matchedPropertyId: null, hasFile: false, method: 'manual', timestamp: 1700000000000,
});

function show(step, result, historyIndex = null) {
  docState.step = step; docState.result = result; docState.historyIndex = historyIndex; docState.showNotVerifiedModal = false;
  return String(renderVerifyDocument());
}
const banner = (html) => { const m = html.match(/class="assess-banner assess-([a-z]+)">\s*<div class="assess-icon [^"]*">([^<]*)<\/div>\s*<div class="assess-title">([^<]*)</); return m && { tone: m[1], icon: m[2], title: m[3] }; };
function history(entries) {
  docHistory.length = 0; docHistory.push(...entries); docState.step = 'history';
  return String(renderVerifyDocument()).split('<div class="vprop u-margin-bottom-10px">').slice(1).map((row) => {
    const m = row.match(/class="status-badge (status-[a-z]+)[^"]*">([^<]*)</);
    return { badge: m && m[1], text: m && m[2], title: (row.match(/<div class="t">([^<]*)</) || [])[1] };
  });
}

/* ---- upload-pipeline result screen -------------------------------------------------------------------------------------------------- */

test('upload result screen: each real status shows its own banner, and not_verified differs from unable_to_verify', () => {
  const expected = { verified: ['ok', 'DOCUMENT VERIFIED'], not_verified: ['bad', 'DOCUMENT NOT VERIFIED'], suspicious: ['bad', 'POTENTIALLY FORGED / SUSPICIOUS'], unable_to_verify: ['mute', 'UNABLE TO VERIFY'] };
  for (const [status, [tone, title]] of Object.entries(expected)) {
    const b = banner(show('result', autoResult(status)));
    assert.deepEqual([b.tone, b.title], [tone, title], status);
  }
  assert.notEqual(AUTO_STATUS_META.not_verified.label, AUTO_STATUS_META.unable_to_verify.label);
});

test('upload result screen: a missing or invalid status is "unable to verify" - never verified, never a mismatch, never a crash', () => {
  for (const bad of INVALID) {
    const b = banner(show('result', autoResult(bad)));
    assert.deepEqual([b.tone, b.title], ['mute', 'UNABLE TO VERIFY'], `${typeof bad} ${String(bad)}`);
  }
});

test('upload result screen: only a status of exactly "verified" produces the verified wording', () => {
  for (const status of [...Object.keys(AUTO_STATUS_META).filter((s) => s !== 'verified'), ...INVALID]) {
    const html = show('result', autoResult(status));
    assert.doesNotMatch(html, /DOCUMENT VERIFIED/, `${String(status)}`);
    assert.doesNotMatch(html, /assess-banner assess-ok/, `${String(status)}`);
  }
  assert.match(show('result', autoResult('verified')), /assess-banner assess-ok/);
});

test('an OCR failure keeps its own screen and says nothing was verified', () => {
  const html = show('result', { pipeline: 'auto', status: 'ocr_failed', message: 'could not read', extraction: null, ocrText: '', hasFile: true, timestamp: 1 });
  assert.doesNotMatch(html, /DOCUMENT VERIFIED|assess-ok/);
});

/* ---- manual-pipeline result screen -------------------------------------------------------------------------------------------------- */

test('manual result screen: each real status shows its own banner', () => {
  const expected = { likely_original: ['ok', 'Likely Original'], review_required: ['warn', 'Review Required'], potentially_forged: ['bad', 'Potentially Forged / Suspicious'], unable_to_determine: ['mute', 'Unable to Determine'] };
  for (const [status, [tone, title]] of Object.entries(expected)) {
    const b = banner(show('manual-result', manualResult(status)));
    assert.deepEqual([b.tone, b.title], [tone, title], status);
  }
});

test('manual result screen: a missing or invalid status is "Unable to Determine" - never Likely Original, never a crash', () => {
  for (const bad of INVALID) {
    const b = banner(show('manual-result', manualResult(bad)));
    assert.deepEqual([b.tone, b.title], ['mute', 'Unable to Determine'], `${typeof bad} ${String(bad)}`);
  }
  for (const status of ['verified', 'not_verified', 'unable_to_verify']) {   // upload-pipeline words are not manual statuses
    assert.deepEqual(banner(show('manual-result', manualResult(status))).title, 'Unable to Determine', status);
  }
});

/* ---- "My Document Checks" list ------------------------------------------------------------------------------------------------------ */

test('history list: an upload result (verified / not_verified / suspicious / unable_to_verify / ocr_failed) renders with its own status', () => {
  const rows = history(['verified', 'not_verified', 'suspicious', 'unable_to_verify', 'ocr_failed'].map((s) => autoResult(s)));
  assert.deepEqual(rows.map((r) => [r.badge, r.text]), [
    ['status-verified', '✓ DOCUMENT VERIFIED'], ['status-issue', '⚠ DOCUMENT NOT VERIFIED'], ['status-issue', '⚠ POTENTIALLY FORGED / SUSPICIOUS'],
    ['status-unchecked', '– UNABLE TO VERIFY'], ['status-unchecked', '– UNABLE TO VERIFY'],
  ]);
});

test('history list: manual results keep their own statuses', () => {
  const rows = history(['likely_original', 'review_required', 'potentially_forged', 'unable_to_determine'].map((s) => manualResult(s)));
  assert.deepEqual(rows.map((r) => [r.badge, r.text]), [
    ['status-verified', '✓ Likely Original'], ['status-review', '⚠ Review Required'], ['status-issue', '⚠ Potentially Forged / Suspicious'], ['status-unchecked', '– Unable to Determine'],
  ]);
});

test('history list: a stored entry with a missing or invalid status shows "unable", never a verified badge, and does not break the list', () => {
  for (const bad of INVALID) {
    for (const make of [autoResult, manualResult]) {
      const [row] = history([make(bad)]);
      assert.ok(row, `row rendered for ${typeof bad} ${String(bad)}`);
      assert.equal(row.badge, 'status-unchecked', `${typeof bad} ${String(bad)}`);
      assert.ok(/Unable to Determine|UNABLE TO VERIFY/.test(row.text), row.text);
    }
  }
  const rows = history([manualResult('likely_original'), { status: 'bogus', timestamp: 1 }, autoResult('verified')]);
  assert.equal(rows.length, 3, 'one bad entry does not hide the others');
});

test('history list: the row title is the document type for both pipelines and is never the word "undefined"', () => {
  const rows = history([autoResult('verified'), manualResult('likely_original'), { ...autoResult('verified'), extraction: null }, { status: 'verified', timestamp: 1 }]);
  assert.deepEqual(rows.map((r) => r.title), ['Sale Deed', 'Sale Deed', 'Document', 'Document']);
  for (const r of rows) assert.doesNotMatch(r.title, /undefined/);
});

test('history list: markup in a stored document type is escaped', () => {
  const [row] = history([{ ...manualResult('likely_original'), docType: '<img src=x onerror=alert(1)>' }]);
  assert.doesNotMatch(row.title, /<img/);
});

test('the two vocabularies stay distinct and complete', () => {
  assert.deepEqual(Object.keys(AUTO_STATUS_META).sort(), ['not_verified', 'suspicious', 'unable_to_verify', 'verified']);
  assert.deepEqual(Object.keys(DOC_STATUS_META).sort(), ['likely_original', 'potentially_forged', 'review_required', 'unable_to_determine']);
  assert.deepEqual(Object.keys(AUTO_STATUS_META).filter((k) => k in DOC_STATUS_META), []);
});
