import test from 'node:test';
import assert from 'node:assert/strict';
import { installDom } from './helpers/domStub.js';

/* G6 final: a guest or signed-out visitor who is stopped by the document-check login dialog must come back to the document check after logging in
 * or signing up (the dialog used to fall back to the current page, "/", so the destination was lost; g3_integration_test A22/A23 caught it). */
const { document } = installDom();
globalThis.window.location = globalThis.location = { hash: '', pathname: '/', search: '' };
globalThis.history = { replaceState() {}, pushState() {} };
globalThis.requestAnimationFrame = (fn) => fn();
let dialogs = [];
document.activeElement = null;
document.removeEventListener = () => {};
document.body.appendChild = (node) => { dialogs.push(node); return node; };
const origCreate = document.createElement;
document.createElement = (tag) => { const e = origCreate(tag); e.isConnected = true; e.remove = () => { e.isConnected = false; dialogs = dialogs.filter((d) => d !== e); }; return e; };

const { gateThen, DOCUMENT_NEXT, DOCUMENT_FEATURE } = await import('../../frontend/js/features/verifyDocument/access.js');
const { safeNext, loginUrl, showLoginRequired } = await import('../../frontend/js/features/loginPrompt.js');
const { resetSessionUser, loadSessionUser } = await import('../../frontend/js/services/sessionUser.js');

const ROW = { id: 'u1', name: 'Sara', must_change_password: false };
async function sessionAs(user, failing = false) {
  resetSessionUser();
  showLoginRequired().close(); dialogs = [];   // close through the dialog's own API so its "already open" state is reset too
  globalThis.fetch = failing ? () => Promise.reject(new Error('offline')) : () => Promise.resolve({ ok: true, status: 200, text: async () => JSON.stringify({ user }) });
  await loadSessionUser().catch(() => null);
}
const primaryHref = () => {
  const find = (n) => (n && n.className && String(n.className).includes('login-prompt-primary') ? n : (n.children || []).map(find).find(Boolean));
  const link = dialogs.map(find).find(Boolean);
  return link && link.href;
};

test('the destination is the document-check deep link and survives the safe-path check unchanged', () => {
  assert.equal(DOCUMENT_NEXT, '/#verify-document');
  assert.equal(safeNext(DOCUMENT_NEXT), DOCUMENT_NEXT);
  assert.equal(loginUrl(DOCUMENT_NEXT), '/login?next=%2F%23verify-document');
  assert.equal(DOCUMENT_FEATURE, 'Document verification');
});

for (const [label, user, failing] of [['signed-out visitor', null, false], ['guest', { ...ROW, role: 'guest' }, false], ['unreachable session', null, true]]) {
  test(`${label}: the action does not run and the login dialog returns to the document check`, async () => {
    await sessionAs(user, failing);
    let ran = false;
    await gateThen(() => { ran = true; });
    assert.equal(ran, false);
    assert.equal(dialogs.length, 1, 'exactly one dialog');
    assert.equal(primaryHref(), '/login?next=%2F%23verify-document');
  });
}

test('a registered user and an administrator run the action and see no dialog', async () => {
  for (const role of ['user', 'admin']) {
    await sessionAs({ ...ROW, role });
    let ran = 0;
    await gateThen(() => { ran += 1; });
    assert.equal(ran, 1, role); assert.equal(dialogs.length, 0, role);
  }
});

test('the return path cannot be turned into an open redirect', () => {
  for (const bad of ['//evil.example', '/\\evil.example', 'https://evil.example', 'javascript:alert(1)', '/\u0000x', '', null, undefined, 5]) assert.equal(safeNext(bad), '/', String(bad));
});
