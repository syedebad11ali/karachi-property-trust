/* Evaluates LIVE readings (scripts/live_ocr_check.py) with the project's real extraction/verification code, against tests/fixtures/manifest.json.
   Report only (exit 0). The safety property printed last is the one that matters: no document that should not verify may come out "verified". */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import E from '../frontend/js/domain/extraction.js';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const FIX = path.join(ROOT, 'tests', 'fixtures');
const manifest = JSON.parse(fs.readFileSync(path.join(FIX, 'manifest.json')));
const rawDb = JSON.parse(fs.readFileSync(path.join(FIX, 'property_database.json')));
const PROPS = Object.values(rawDb).map((p) => ({ id: p.property_id, owner: p.owner, cnic: p.cnic, plot: p.plot, survey: p.survey, address: p.address, size: p.size }));
const TYPE_KEY = { CNIC: 'cnic', 'Property Ownership Paper': 'property', 'Sale Deed': 'sale_deed', 'Lease Deed': 'lease_deed', 'Allotment Letter': 'allotment', 'Transfer Order': 'transfer_order', NOC: 'noc', 'Power of Attorney': 'poa', 'Building Approval': 'building_approval', 'Property Tax Document': 'property_tax', 'Utility Bill': 'utility' };
const typeKey = (e) => TYPE_KEY[e.type] || 'property';
// identical to normalizeExpected() in scripts/manifest-report.mjs
const norm = (str) => { const s = String(str).toUpperCase(); if (s.includes('INTERNAL CONFLICT')) return 'suspicious'; if (s.includes('INSUFFICIENT') || s.includes('UNABLE TO VERIFY')) return 'unable_to_verify'; if (s.includes('NOT VERIFIED')) return 'not_verified'; if (s.includes('VERIFIED')) return 'verified'; return 'unknown'; };
const byBase = {}; manifest.forEach((e) => { byBase[e.file.replace(/\.(png|jpg)\/\.pdf$/i, '').replace(/\.jpg$/i, '')] = e; });

const live = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
console.log('engine:', live.engine);
const lanes = {};
for (const row of live.rows) {
  const entry = byBase[row.base];
  const ocr = row.lane !== 'pdf-text-layer';
  const typ = entry ? typeKey(entry) : 'property';
  const ex = E.parseDocumentText(row.text, typ);
  const app = E.verifyAgainstRecords(ex, PROPS, { ocr }).status;
  const anchor = entry ? PROPS.find((p) => p.id === entry.property_id) : null;
  const anch = anchor ? E.decide(ex, anchor, { ocr, records: PROPS }).status : null;
  const expected = entry ? norm(entry.expected_result) : null;
  (lanes[row.lane] ||= []).push({ ...row, expected, app, anch, ok: expected === null ? null : expected === app, anchOk: expected === null ? null : expected === anch });
}
let falseVerified = 0;
for (const [lane, rows] of Object.entries(lanes)) {
  const graded = rows.filter((r) => r.expected);
  const sims = rows.map((r) => r.similarity_to_captured).filter((x) => x != null);
  console.log(`\n== ${lane}: ${rows.length} readings` + (sims.length ? ` | text similarity to the captured fixture text: mean ${(sims.reduce((a, b) => a + b, 0) / sims.length).toFixed(3)}, min ${Math.min(...sims).toFixed(3)}` : ''));
  if (graded.length) {
    const pass = graded.filter((r) => r.ok).length, apass = graded.filter((r) => r.anchOk).length;
    const matching = graded.filter((r) => r.expected === 'verified');
    console.log(`   application path: ${pass}/${graded.length} equal the manifest | anchored: ${apass}/${graded.length} | documents that should verify: ${matching.filter((r) => r.app === 'verified').length}/${matching.length} did`);
    const dist = {}; graded.forEach((r) => { const k = `${r.expected}->${r.app}`; dist[k] = (dist[k] || 0) + 1; });
    console.log('   expected->actual:', JSON.stringify(dist));
    for (const r of graded.filter((x) => x.expected !== 'verified' && x.app === 'verified')) { falseVerified += 1; console.log('   !! FALSE VERIFIED:', r.base); }
  } else {
    const dist = {}; rows.forEach((r) => { dist[r.app] = (dist[r.app] || 0) + 1; }); console.log('   no manifest expectation; statuses:', JSON.stringify(dist), rows.map((r) => `${r.base}:${r.app}`).join(', '));
  }
}
const special = Object.entries(lanes).filter(([l]) => /photo_style|quality_checks/.test(l)).flatMap(([, rs]) => rs);
const bad = special.filter((r) => r.base !== 'property_matching_photo_hard' && /quality|0[1-6]_/.test(r.base) && r.app === 'verified');
console.log(`\nSAFETY: documents that should NOT verify but came out verified: ${falseVerified} | degraded quality images that came out verified: ${bad.length}`);
