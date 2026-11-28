import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { installDom } from './helpers/domStub.js';
import Extraction from '../../frontend/js/domain/extraction.js';
import { buildAutomaticResult } from '../../frontend/js/domain/documentVerification.js';

/* G6.2a D3 + D4: what a document comparison may and may not conclude.
 *
 * Vocabulary (existing, none invented): verified | not_verified (a PROVEN contradiction) | unable_to_verify (missing, unreadable, truncated,
 * ambiguous or insufficient evidence) | suspicious. "Not checked" is a property-level status and does not occur in document results.
 *
 * Lanes: ocr = text read from a photo or scan (a character can be misread or dropped); text = the exact text layer of a PDF.
 * D3: under OCR, an approved area is confirmed only by an EQUAL value; a smaller one may be a dropped digit (480 -> 48 -> 4) and is inconclusive;
 *     a larger one is a proven mismatch. Units are converted exactly; an unknown unit is never comparable.
 * D4: survey numbers and addresses get the OCR "close, so inconclusive" tier that plot and name already had; a different number (or a digit
 *     difference in an address) is still a proven mismatch; an OCR-uncertain descriptor is doubt, not silence; a document that matches no record
 *     but is very close to one is inconclusive, not "no record matches".
 * All records and documents here are the project's synthetic fixtures. */
const FIX = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'fixtures');
const DB = JSON.parse(fs.readFileSync(path.join(FIX, 'property_database.json'), 'utf8'));
const RECORDS = Object.values(DB).map((p) => ({ id: p.property_id, owner: p.owner, cnic: p.cnic, plot: p.plot, survey: p.survey, address: p.address, size: p.size }));
const text = (name) => fs.readFileSync(path.join(FIX, 'ocr_text', `${name}.txt`), 'utf8');
const status = (doc, type, ocr, records = RECORDS) => Extraction.verifyAgainstRecords(Extraction.parseDocumentText(doc, type), records, { ocr }).status;
const both = (doc, type, records) => [status(doc, type, true, records), status(doc, type, false, records)];   // [ocr, text]
const edit = (name, from, to) => { const t = text(name); assert.ok(t.includes(from), `fixture "${name}" no longer contains "${from}"`); return t.replace(from, to); };

/* ---- D3: approved area ------------------------------------------------------------------------------------------------------------- */

const approval = (area) => edit('building_approval_matching', '480 Sq. Yards', area);   // record A holds 500 Sq. Yards

test('D3: an exact area confirms in both lanes, whatever the harmless formatting', () => {
  for (const area of ['500 Sq. Yards', '500.0 Sq. Yards', '500.00 Sq. Yards', '500 sq yds', '500 SQ. YARDS', '4500 Sq. Ft.']) {
    assert.deepEqual(both(approval(area), 'building_approval'), ['verified', 'verified'], area);
  }
});

test('D3: a digit-dropped or smaller area is NOT a match under OCR (500 vs 480, 48, 4, 499.99): inconclusive, never verified', () => {
  for (const area of ['480 Sq. Yards', '48 Sq. Yards', '4 Sq. Yards', '499.99 Sq. Yards', '0 Sq. Yards', '4400 Sq. Ft.']) {
    assert.equal(status(approval(area), 'building_approval', true), 'unable_to_verify', area);
  }
});

test('D3: the exact PDF text layer keeps the documented rule "an approved area up to the property size is consistent" (a PRODUCT DECISION, see KNOWN_ISSUES)', () => {
  for (const area of ['480 Sq. Yards', '48 Sq. Yards', '4 Sq. Yards']) assert.equal(status(approval(area), 'building_approval', false), 'verified', area);
});

test('D3: a larger or contradictory area is a proven mismatch in both lanes, with valid unit conversion only', () => {
  for (const area of ['500.5 Sq. Yards', '501 Sq. Yards', '4800 Sq. Yards', '1,500 Sq. Yards', '1 Acre', '500 Sq. Meters', '5000 Sq. Ft.']) {
    assert.deepEqual(both(approval(area), 'building_approval'), ['not_verified', 'not_verified'], area);
  }
});

test('D3: an unknown unit, no unit, or a split/garbled number is never comparable: unable to verify, never a match or a mismatch', () => {
  for (const area of ['500 Marla', '500 Kanal', '500 Gaz', '500', '50 0 Sq. Yards', '5OO Sq. Yards']) {
    assert.deepEqual(both(approval(area), 'building_approval'), ['unable_to_verify', 'unable_to_verify'], area);
  }
});

test('D3: a missing approved area (field absent) leaves the document unconfirmed even though name, CNIC and plot match', () => {
  const noArea = text('building_approval_matching').replace(/^APPROVED AREA .*$/m, '');
  assert.ok(!/APPROVED AREA/.test(noArea));
  assert.deepEqual(both(noArea, 'building_approval'), ['unable_to_verify', 'unable_to_verify']);
});

test('D3: the reason shown for an inconclusive area states the OCR limit and never reveals the record size', () => {
  const r = Extraction.verifyAgainstRecords(Extraction.parseDocumentText(approval('48 Sq. Yards'), 'building_approval'), RECORDS, { ocr: true });
  assert.equal(r.status, 'unable_to_verify');
  const msgs = (r.cmp ? r.cmp.uncertain : []).concat(r.reasons).join(' ');
  assert.match(msgs, /OCR can drop a digit/);
  assert.doesNotMatch(msgs, /\b500\b/, 'the record size must not appear');
});

/* ---- D4: survey numbers ------------------------------------------------------------------------------------------------------------ */

const lease = (survey) => edit('lease_deed_matching', 'SRV-TEST-002', survey);   // record B, survey SRV-TEST-002

test('D4: a survey that differs only in OCR-confusable characters, or is a truncated read, is inconclusive under OCR but a proven mismatch in an exact text layer', () => {
  for (const survey of ['SRV-TEST-OO2', 'SRV-TEST-0O2', 'TEST-002']) {
    assert.deepEqual(both(lease(survey), 'lease_deed'), ['unable_to_verify', 'not_verified'], survey);
  }
});

test('D4: a genuinely different survey stays a proven mismatch in both lanes (including another record\'s survey)', () => {
  for (const survey of ['SRV-TEST-007', 'SRV-TEST-001', 'XYZ-999-111']) assert.deepEqual(both(lease(survey), 'lease_deed'), ['not_verified', 'not_verified'], survey);
});

test('D4: the exact survey still confirms; a record with no usable survey leaves the field unknown (unable), never a mismatch', () => {
  assert.deepEqual(both(text('lease_deed_matching'), 'lease_deed'), ['verified', 'verified']);
  for (const harmless of ['srv-test-002', 'SRV TEST 002', 'Srv-Test-002']) assert.deepEqual(both(lease(harmless), 'lease_deed'), ['verified', 'verified'], `case/spacing variant "${harmless}"`);
  for (const placeholder of ['—', '', 'N/A']) {
    const records = RECORDS.map((r) => (r.id === 'DEMO-KPT-002' ? { ...r, survey: placeholder } : r));
    const [ocr, txt] = both(text('lease_deed_matching'), 'lease_deed', records);
    assert.deepEqual([ocr, txt], ['unable_to_verify', 'unable_to_verify'], `record survey "${placeholder}"`);
  }
});

/* ---- D4: addresses ----------------------------------------------------------------------------------------------------------------- */

const utility = (from, to) => edit('utility_matching', from, to);

test('D4: an address one letter off (or OCR-confusable) is inconclusive under OCR; a changed house number is a proven mismatch', () => {
  assert.deepEqual(both(utility('Example Street', 'Exampie Street'), 'utility'), ['unable_to_verify', 'not_verified']);
  assert.deepEqual(both(utility('House 12', 'House l2'), 'utility'), ['unable_to_verify', 'not_verified']);
  assert.deepEqual(both(utility('House 12', 'House 13'), 'utility'), ['not_verified', 'not_verified'], 'a digit difference is real');
  assert.deepEqual(both(utility('House 12', 'House 21'), 'utility'), ['not_verified', 'not_verified']);
});

test('D4: a clearly different address is a proven mismatch, and the exact address confirms', () => {
  assert.deepEqual(both(utility('House 12, Example Street, Demo Block, Karachi', 'House 77, Other Road, Elsewhere Block, Lahore'), 'utility'), ['not_verified', 'not_verified']);
  assert.deepEqual(both(text('utility_matching'), 'utility'), ['verified', 'verified']);
});

/* ---- D4: descriptors a document type does not require ---------------------------------------------------------------------------- */

test('D4: an OCR-uncertain plot on a document type that does not require a plot is doubt, not silence', () => {
  const withPlot = (plot) => `${text('utility_matching')}\nPLOT NUMBER ${plot}\n`;
  assert.deepEqual(both(withPlot('34-C'), 'utility'), ['verified', 'verified'], 'consistent plot: still verified');
  assert.deepEqual(both(withPlot('34-G'), 'utility'), ['unable_to_verify', 'not_verified']);
  assert.deepEqual(both(withPlot('99-Z'), 'utility'), ['unable_to_verify', 'not_verified'], 'a different plot already could not verify under OCR');
});

/* ---- D4: no record matches ------------------------------------------------------------------------------------------------------- */

const property = (owner, cnic, plot) => edit('property_matching', 'OWNER Ahmed Raza', `OWNER ${owner}`).replace('00000-0000000-0', cnic).replace('PLOT NUMBER 34-C', `PLOT NUMBER ${plot}`);

test('D4: a document that matches no record but is very close to one is inconclusive under OCR; an unrelated document is "no record matches"', () => {
  assert.deepEqual(both(property('Ahmed Rasa', '00000-0000999-9', '99-Z'), 'property'), ['unable_to_verify', 'not_verified'], 'name one character off');
  assert.deepEqual(both(property('Zoya Quraishi', '00000-0000888-8', '99-Z'), 'property'), ['not_verified', 'not_verified'], 'nothing close');
  const reasons = Extraction.verifyAgainstRecords(Extraction.parseDocumentText(property('Ahmed Rasa', '00000-0000999-9', '99-Z'), 'property'), RECORDS, { ocr: true }).reasons.join(' ');
  assert.match(reasons, /very close/); assert.doesNotMatch(reasons, /Ahmed|Raza/, 'no record value in the reason');
});

test('D4: contradictions are not softened - a different owner, plot or CNIC against a matched record is still a proven mismatch under OCR', () => {
  assert.equal(status(property('Ahmed Raza', '00000-0000000-0', '34-C'), 'property', true), 'verified');
  assert.equal(status(edit('building_approval_matching', 'PLOT NUMBER 34-C', 'PLOT NUMBER 52-A'), 'building_approval', true), 'not_verified', 'plot of another record');
});

/* ---- D4 (found by the live-OCR check): nothing identifying could be read ------------------------------------------------------------------ */

test('D4: a document where no name, CNIC or plot could be read is unable to verify in both lanes, never "no record matches"', () => {
  const onlyAddress = 'UTILITY BILL\nPROPERTY ADDRESS House 12, Example Street, Demo Block, Karachi\nAMOUNT DUE 4,500\n';
  assert.deepEqual(both(onlyAddress, 'utility'), ['unable_to_verify', 'unable_to_verify']);
  assert.deepEqual(both('SALE DEED\nSURVEY NUMBER SRV-TEST-001\nPROPERTY ADDRESS House 12, Example Street, Demo Block, Karachi\n', 'sale_deed'), ['unable_to_verify', 'unable_to_verify']);
  const r = Extraction.verifyAgainstRecords(Extraction.parseDocumentText(onlyAddress, 'utility'), RECORDS, { ocr: true });
  assert.match(r.reasons.join(' '), /cannot be matched to a property\. This is not a mismatch/);
  assert.doesNotMatch(r.reasons.join(' '), /No property in the available records matches/);
});

test('D4: when an identifying field WAS read and matches nothing, it is still the proven "no record matches"', () => {
  assert.deepEqual(both(property('Zoya Quraishi', '00000-0000888-8', '99-Z'), 'property'), ['not_verified', 'not_verified']);
});

/* ---- integration with the display layer (D2) and the result contract ------------------------------------------------------------- */

test('integration: an inconclusive result is never shown as Verified (result screen and My Document Checks)', async () => {
  installDom();
  const { renderVerifyDocument } = await import('../../frontend/js/features/verifyDocument/views.js');
  const { docState, docHistory } = await import('../../frontend/js/state/store.js');
  const result = buildAutomaticResult(Extraction.parseDocumentText(approval('48 Sq. Yards'), 'building_approval'), { name: 'photo' }, 'ocr');
  assert.equal(result.status, 'unable_to_verify');
  assert.match(result.limitations.join(' '), /below the property size cannot be confirmed from OCR/);
  docState.step = 'result'; docState.result = result; docState.historyIndex = null; docState.showNotVerifiedModal = false;
  const screen = String(renderVerifyDocument());
  assert.match(screen, /UNABLE TO VERIFY/); assert.doesNotMatch(screen, /DOCUMENT VERIFIED|assess-banner assess-ok/);
  docHistory.length = 0; docHistory.push(result); docState.step = 'history';
  assert.match(String(renderVerifyDocument()), /status-badge status-unchecked[^"]*">– UNABLE TO VERIFY/);
  const exact = buildAutomaticResult(Extraction.parseDocumentText(approval('500 Sq. Yards'), 'building_approval'), { name: 'photo' }, 'ocr');
  assert.equal(exact.status, 'verified');
});

test('result contract: every status returned is one of the existing four, with the same result shape', () => {
  const allowed = new Set(['verified', 'not_verified', 'unable_to_verify', 'suspicious']);
  for (const area of ['500 Sq. Yards', '48 Sq. Yards', '4800 Sq. Yards', '500 Marla']) for (const ocr of [true, false]) {
    const r = Extraction.verifyAgainstRecords(Extraction.parseDocumentText(approval(area), 'building_approval'), RECORDS, { ocr });
    assert.ok(allowed.has(r.status), `${area}/${ocr}: ${r.status}`);
    assert.deepEqual(Object.keys(r).filter((k) => !['nearMiss'].includes(k)).sort(), ['cmp', 'earlyExit', 'matched', 'noMatch', 'reasons', 'status']);
  }
});
