import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { codeBody, disableBody, isSixDigits, looksLikeRecoveryCode, regenerateBody, stepupBody } from '../../frontend/js/admin/code-input.js';
import { GENERIC_CODE_ERROR, GENERIC_FAILURE, safeError, secondFactorError } from '../../frontend/js/admin/error-text.js';

/* The admin page's second-factor UI: (1) which single field is sent for what was typed; (2) static guards that the recovery-code code never
 * parses markup, never writes to browser storage and never logs; (3) the markup contract the browser tests rely on. */
const FE = fileURLToPath(new URL('../../frontend/', import.meta.url));
const ADMIN_JS = readFileSync(`${FE}js/admin/admin.js`, 'utf8');
const INPUT_JS = readFileSync(`${FE}js/admin/code-input.js`, 'utf8');
const ERROR_JS = readFileSync(`${FE}js/admin/error-text.js`, 'utf8');
const norm = (v) => String(v ?? '').toLowerCase().replace(/[^a-z0-9]/g, '');
const ADMIN_HTML = readFileSync(`${FE}admin.html`, 'utf8');

test('a 6-digit code is sent as `code` only, with or without spaces', () => {
  assert.deepEqual(codeBody('123456'), { code: '123456' });
  assert.deepEqual(codeBody('  123 456 '), { code: '123456' });
  assert.deepEqual(codeBody('123-456'), { code: '123456' });
  // the real request bodies for step-up and disable
  assert.deepEqual(stepupBody('123 456', 'csv_export'), { code: '123456', action: 'csv_export' });
  assert.deepEqual(disableBody('pw', '123456'), { password: 'pw', code: '123456' });
});

test('a recovery code is sent as `recovery_code` only, in any typing variant', () => {
  for (const typed of ['ABCD-2345-EFGH-6789', 'abcd-2345-efgh-6789', 'ABCD23 45EFGH6789', ' ABCD2345EFGH6789 ']) {
    const body = codeBody(typed);
    assert.deepEqual(Object.keys(body), ['recovery_code'], typed);
    assert.equal(body.recovery_code, typed.trim());
  }
  // the real request bodies for step-up and disable carry the recovery code and NO `code` field
  assert.deepEqual(stepupBody('ABCD-2345-EFGH-6789', 'moderation'), { recovery_code: 'ABCD-2345-EFGH-6789', action: 'moderation' });
  assert.deepEqual(disableBody('pw', 'abcd 2345 efgh 6789'), { password: 'pw', recovery_code: 'abcd 2345 efgh 6789' });
});

test('exactly one field is ever sent, whatever is typed', () => {
  for (const typed of ['', ' ', '12345', '1234567', 'ABCD', 'x'.repeat(40), '12345A', '<script>', null, undefined, 123456, 'ABCD-2345-EFGH-678', 'ABCD-2345-EFGH-67890', 'ABCD-2345-EFGH-6789', '123456']) {
    const keys = Object.keys(codeBody(typed));
    assert.equal(keys.length, 1, String(typed));
    assert.ok(keys[0] === 'code' || keys[0] === 'recovery_code');
    // the complete request bodies: exactly one kind of code, never both, and regenerate never carries a recovery code
    for (const body of [stepupBody(typed, 'csv_export'), disableBody('pw', typed)]) {
      assert.ok(!('code' in body && 'recovery_code' in body), `both fields sent for ${String(typed)}`);
      assert.equal(['code', 'recovery_code'].filter((k) => k in body).length, 1);
    }
    const regen = regenerateBody('pw', typed);
    assert.ok(regen === null || (Object.keys(regen).sort().join() === 'code,password' && /^\d{6}$/.test(regen.code)), `regenerate payload for ${String(typed)}`);
  }
  assert.deepEqual(codeBody('12345'), { code: '12345' }, 'a malformed value goes as `code` so the server answers with its generic refusal');
});

test('shape helpers agree with the 6-digit and 16-symbol formats', () => {
  assert.ok(isSixDigits('000000') && !isSixDigits('00000') && !isSixDigits('ABCDEF') && !isSixDigits('1234567'));
  assert.ok(looksLikeRecoveryCode('ABCD-2345-EFGH-6789') && !looksLikeRecoveryCode('123456') && !looksLikeRecoveryCode('ABCD-2345-EFGH'));
});

test('the admin page code never parses markup, never touches browser storage and never logs', () => {
  for (const [name, src] of [['admin.js', ADMIN_JS], ['code-input.js', INPUT_JS], ['error-text.js', ERROR_JS]]) {
    for (const bad of [/innerHTML/, /outerHTML/, /insertAdjacentHTML/, /document\.write/, /\beval\s*\(/, /new Function/, /localStorage/, /sessionStorage/, /document\.cookie/, /indexedDB/, /console\./, /history\.(push|replace)State/]) {
      assert.ok(!bad.test(src), `${name} must not contain ${bad}`);
    }
  }
});

test('plaintext recovery codes are rendered with textContent and held in one variable only', () => {
  const show = ADMIN_JS.slice(ADMIN_JS.indexOf('function showRecoveryCodes'), ADMIN_JS.indexOf('function hideRecoveryCodes'));
  assert.match(show, /code\.textContent = c/);
  assert.match(show, /createElement\('li'\)/);
  const hide = ADMIN_JS.slice(ADMIN_JS.indexOf('function hideRecoveryCodes'), ADMIN_JS.indexOf('function selectRecoveryList'));
  assert.match(hide, /shownCodes = null/);
  assert.match(hide, /replaceChildren\(\)/);
  assert.equal((ADMIN_JS.match(/let shownCodes/g) || []).length, 1);
});

test('hiding the codes requires the acknowledgement, and regeneration sends the password and the 6-digit code only', () => {
  assert.match(ADMIN_JS, /if \(!\$\('#recovery-ack'\)\.checked\) return;/);
  // behaviour, not source text: the real payload for the regenerate endpoint
  assert.deepEqual(regenerateBody('pw', '123456'), { password: 'pw', code: '123456' });
  assert.deepEqual(regenerateBody('pw', ' 123 456 '), { password: 'pw', code: '123456' });
  assert.equal(regenerateBody('pw', 'ABCD-2345-EFGH-6789'), null, 'a recovery code must make no regenerate request at all');
  assert.equal(regenerateBody('pw', 'abcd23 45efgh6789'), null);
  assert.equal(regenerateBody('pw', ''), null);
  assert.equal(regenerateBody('pw', '12345'), null);
  // wiring: each handler sends exactly what its builder returned
  assert.match(ADMIN_JS, /const body = regenerateBody\(password, typed\);/);
  assert.match(ADMIN_JS, /totp\/recovery\/regenerate`, \{ method: 'POST', body \}\)/);
  assert.match(ADMIN_JS, /totp\/stepup`, \{ method: 'POST', body: stepupBody\(code, action\) \}\)/);
  assert.match(ADMIN_JS, /totp\/disable`, \{ method: 'POST', body: disableBody\(password, code\) \}\)/);
});

test('error text for the second-factor operations is fixed and can never echo what was typed', () => {
  const typedValues = ['123456', '123 456', '135790', 'ABCD-2345-EFGH-6789', 'abcd2345efgh6789', 'ABCD 2345 EFGH 6789'];
  const known = ['invalid_code', 'reauth_failed', 'rate_limited', 'totp_unavailable', 'totp_not_active', 'already_enrolled', 'enrolment_in_progress', 'recovery_in_progress',
    'csrf_failed', 'forbidden'];
  const hostile = [undefined, null, 'stepup_required', 'invalid_action', 'internal_error', 'x'.repeat(50), 'constructor', '__proto__', 'toString', 'hasOwnProperty', 'valueOf',
    'INVALID_CODE', ' invalid_code', '', { nested: 1 }, ['invalid_code'], 12, true];
  const FIXED = new Set();   // every fixed message the function can produce, collected from the legitimate inputs
  for (const op of ['enroll', 'stepup', 'regenerate', 'disable']) for (const code of known) FIXED.add(secondFactorError(op, 403, code));
  FIXED.add(secondFactorError('stepup', 429, undefined)); FIXED.add(GENERIC_FAILURE); FIXED.add(GENERIC_CODE_ERROR);
  for (const op of ['enroll', 'stepup', 'regenerate', 'disable']) {
    for (const status of [400, 403, 409, 429, 500, 503, undefined, null, 'x', NaN]) {
      for (const code of [...known, ...hostile]) {
        const msg = secondFactorError(op, status, code);
        assert.equal(typeof msg, 'string', `${op}/${status}/${String(code)} returned a ${typeof msg}`);
        assert.ok(FIXED.has(msg), `${op}/${status}/${String(code)} produced text that is not one of the fixed messages: ${msg}`);
        for (const typed of typedValues) assert.ok(!norm(msg).includes(norm(typed)), `${op}/${status}/${String(code)} can echo ${typed}`);
      }
    }
  }
  // an unknown or hostile OPERATION also falls back safely (inherited properties such as 'constructor' must not be found)
  for (const op of ['constructor', '__proto__', 'toString', undefined, null, 5, {}]) assert.equal(secondFactorError(op, 403, 'invalid_code'), GENERIC_CODE_ERROR, String(op));
  // the guard never returns anything but a string, whatever it is given
  for (const m of [function () {}, {}, [], 5, null, undefined, '', true]) assert.equal(safeError(m, '123456'), GENERIC_CODE_ERROR);
  assert.equal(secondFactorError.length, 3, 'the function takes operation, status and code only: server text cannot reach its output');
  assert.equal(secondFactorError('stepup', 403, 'invalid_code'), GENERIC_CODE_ERROR);
  assert.match(secondFactorError('enroll', 403, 'invalid_code'), /not valid/, 'admin_totp_test.py relies on this phrase');
  assert.match(secondFactorError('regenerate', 403, 'invalid_code'), /6-digit/);
  assert.match(secondFactorError('disable', 429, 'rate_limited'), /Too many attempts/);
  assert.match(secondFactorError('stepup', 403, 'reauth_failed'), /password/i);
  assert.equal(secondFactorError('stepup', 500, 'anything'), GENERIC_FAILURE);
  // the final guard catches every typing variant of the typed value
  for (const [typed, echo] of [['123456', 'The code 123456 is not valid.'], ['123 456', 'Invalid code 123456.'], ['135790', 'The code 135790 was rejected.'],
    ['abcd2345efgh6789', 'Unknown recovery code ABCD-2345-EFGH-6789.'], ['ABCD-2345-EFGH-6789', 'Bad code ABCD2345EFGH6789.'], ['ABCD 2345 EFGH 6789', 'Rejected: abcd-2345-efgh-6789']]) {
    assert.equal(safeError(echo, typed), GENERIC_CODE_ERROR, `${typed} echoed as ${echo}`);
  }
  assert.equal(safeError('That recovery code is not valid.', 'ABCD-2345-EFGH-6789'), 'That recovery code is not valid.', 'an unrelated message passes the guard');
  assert.equal(safeError('', '123456'), GENERIC_CODE_ERROR);
  // wiring: all four paths use the fixed wording, no dialog callback passes server text through, and the guard still runs on what the dialog shows
  for (const op of ['stepup', 'regenerate', 'disable']) assert.match(ADMIN_JS, new RegExp(`secondFactorError\\('${op}', status, data && data\\.code\\)`));
  assert.match(ADMIN_JS, /\}, 'enroll'\);/);
  assert.ok(!/error: data && data\.error/.test(ADMIN_JS), 'no dialog callback may pass server text through');
  assert.match(ADMIN_JS, /err\.textContent = safeError\(r\.error, typed\)/);
  // a request that THROWS (network error, timeout) shows the fixed fallback in the dialog and in the confirm path, never the thrown message
  assert.match(ADMIN_JS, /try \{ r = await submit\(typed\); \} catch \(_\) \{ r = \{ ok: false, error: GENERIC_FAILURE \}; \}/);
  assert.match(ADMIN_JS, /say\(GENERIC_FAILURE\);/);
});

test('admin.html markup contract: warning, list, copy, acknowledgement gate, count, regenerate, dual-purpose dialog', () => {
  const must = [
    /id="totp-recovery"[^>]*\bhidden\b/, /id="recovery-heading"/, /Save these codes now\. They will not be shown again\./,
    /<ol id="totp-recovery-list"/, /id="recovery-copy"/, /id="recovery-copy-status"[^>]*role="status"/,
    /<input type="checkbox" id="recovery-ack">/, /id="recovery-done"[^>]*\bdisabled\b/,
    /id="totp-recovery-manage"[^>]*\bhidden\b/, /id="recovery-count"/, /id="recovery-regen"/, /stop working/,
    /id="su-hint"/, /recovery codes? instead/i, /Enter only one code/, /never replaces your password/,
    /id="su-code"[^>]*maxlength="24"/,
  ];
  for (const re of must) assert.match(ADMIN_HTML, re, String(re));
  assert.ok(!/id="totp-recovery-list"[^>]*>\s*<li/.test(ADMIN_HTML), 'the list must be empty in the markup: codes are only ever rendered from a server response');
});
