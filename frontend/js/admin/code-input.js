/* Which field to send for what the administrator typed into the second-factor dialog.
 * The server accepts EXACTLY ONE of `code` (6 digits, from the authenticator app) or `recovery_code` (16 symbols, one-time) per request,
 * and rejects a request that carries both. Pure functions, no DOM, no storage and no logging, so they are unit-tested in Node. */

const compact = (raw) => String(raw ?? '').trim().replace(/[\s-]/g, '');

/** True for a 6-digit authenticator code, typed with or without spaces ("123 456"). */
export const isSixDigits = (raw) => /^\d{6}$/.test(compact(raw));

/** True for something shaped like a recovery code: 16 letters or digits, hyphens and spaces ignored (XXXX-XXXX-XXXX-XXXX). */
export const looksLikeRecoveryCode = (raw) => /^[A-Za-z0-9]{16}$/.test(compact(raw));

/** The single field to send: { code } or { recovery_code }. Anything else goes as `code` so the server answers with its generic refusal. */
export function codeBody(raw) {
  if (isSixDigits(raw)) return { code: compact(raw) };
  if (looksLikeRecoveryCode(raw)) return { recovery_code: String(raw).trim() };
  return { code: String(raw ?? '').trim() };
}

/* Request bodies for the second-factor endpoints, built here (pure, no DOM) so the exact payloads are unit-tested instead of grepped from source.
 * Every body carries exactly ONE kind of code. */

/** POST /admin/totp/stepup: { code | recovery_code, action }. */
export const stepupBody = (typed, action) => ({ ...codeBody(typed), action });

/** POST /admin/totp/disable: { password, code | recovery_code }. */
export const disableBody = (password, typed) => ({ password, ...codeBody(typed) });

/** POST /admin/totp/recovery/regenerate: { password, code } and nothing else. Anything that is not a 6-digit code (a recovery code
 * included) gives null, so no request is made: a recovery code cannot mint more recovery codes. */
export const regenerateBody = (password, typed) => (isSixDigits(typed) ? { password, code: compact(typed) } : null);
