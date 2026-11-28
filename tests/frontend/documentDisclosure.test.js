import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { installDom } from './helpers/domStub.js';

/* G6 step 4 (documentation honesty): the words shown to people must match what the code does.
 * Code facts these statements rest on: the document wizard never uploads a file (its only fetch loads bundled samples); results are kept in
 * localStorage key kpt_doc_history, bound to the signed-in account and deleted at logout (state/store.js, G6.1b); the manual notes form
 * (D7) stores and sends nothing; the owner-name check sends the typed name to the server, which neither stores nor logs it (backend tests). */
const read = (p) => readFileSync(new URL(`../../${p}`, import.meta.url), 'utf8');

test('the wizard says files are read in the browser, results stay on this device and go at logout', async () => {
  installDom();
  const { renderVerifyDocument } = await import('../../frontend/js/features/verifyDocument/views.js');
  const { docState, docHistory } = await import('../../frontend/js/state/store.js');
  docState.step = 'choose'; docHistory.length = 0; docHistory.push({ status: 'unable_to_verify', docType: 'Sale Deed', timestamp: 1 });
  const html = String(renderVerifyDocument());
  assert.match(html, /1 result saved on this device while you are signed in/);
  assert.match(html, /Files are read in your browser, not uploaded/);
  assert.match(html, /removed from this device when you log out/);
});

test('the privacy page and COOKIES.md describe document history, browser-side reading, the notes form and the owner-name check', () => {
  const page = read('frontend/privacy.html');
  assert.match(page, /read in your browser and is not uploaded to our servers/);
  assert.match(page, /deleted when you log out/);
  assert.match(page, /property notes form is not saved or sent anywhere/);
  assert.match(page, /owner-name check sends the name you type to our server/);
  assert.match(page, /not stored or logged/);
  assert.doesNotMatch(page, /\son(click|load|error)\s*=|\sstyle\s*=/i, 'no inline handler or style was introduced');
  const cookies = read('docs/COOKIES.md');
  for (const needle of ['kpt_doc_history', 'kpt_favorite_properties', 'deleted', 'writes **nothing**']) assert.ok(cookies.includes(needle), needle);
});

test('the code facts behind those statements still hold', () => {
  const store = read('frontend/js/state/store.js');
  assert.match(store, /kpt_doc_history/);
  assert.match(store, /DELETED, never read or migrated/);
  const flow = read('frontend/js/features/verifyDocument/flow.js');
  const fetches = flow.match(/fetch\(([^)]*)\)/g) || [];
  assert.deepEqual(fetches, ['fetch(SAMPLES_URL+name)'], 'the only network call in the wizard loads a bundled sample file');
  assert.doesNotMatch(flow, /FormData|sendBeacon|XMLHttpRequest|postJson/);
});
