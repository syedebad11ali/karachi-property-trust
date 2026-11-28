# G6 remaining work (2026-11-01)

## Not started - scope undefined in every project document
**G6.2b (scam reporting), G6.3 (seller listing management, buyer discovery, message blocking/reporting), G6.4 (final G6 completion)** appear only as names in the task briefs. No requirement, acceptance criterion or design exists in `HANDOFF.md`, `work.md`, the G6 audits or the checkpoints, so nothing was built and no product policy was invented. (The app already contains listings, messaging, moderation and a report flow from earlier phases; whether those satisfy G6.2b/G6.3 is exactly the decision needed.) **Needed from the owner:** the written scope for each, or confirmation that the existing features suffice.

## Decisions needed (none were made silently)
1. **Text-lane approved-area rule.** An exact PDF text layer still accepts an approved area up to the property size (480 or 48 against 500 verifies). Under OCR it is now inconclusive. Should the text lane also require equality?
2. **Owner-name near-variant tier.** Kept as `unable_to_verify` (more honest than "mismatch"), but it is a small oracle. Keep, or return `mismatch`?
3. **Manual property notes.** Currently an unsaved notepad. A real "compare my document with this property" feature, and any place to hold a CNIC, needs a retention/ownership design.
4. **"Verified" marketing copy** (home tagline, `login.html`) was not changed.
5. **Private dataset** (16,000 owner rows, spreadsheets, notebooks) provenance and distribution remain undecided; older archives still contain the earlier demo values.
6. **Limiter store in production.** Fail-closed means an Upstash outage refuses owner checks; without Upstash limits are per process. Confirm the production configuration.
7. Who vendors Tesseract.js / PDF.js / language data (item below).

## Blocked
* **Live OCR/PDF reading** (audit step 5): vendor and pin the libraries, update the CSP, test real documents. No network here; separate task.
* **`pyotp`** missing: `test_admin_totp` and `admin_totp_test` cannot run.
* **Live Upstash/Redis**: store failure was simulated, not tested against a real store.

## Optional / known gaps
* Injected-control browser case and its CI registration (audit step 4, optional).
* Pre-existing failing browser tests: `creators_test`, `g3_integration_test` (A22), `g4_widget_test` (identical on the original archive).
* Typed notes are lost on re-render; the owner shows on the verification page/report only after the next render for a late-resolving session.
* Static demo statuses and notes (only the report page says they are demonstration values).
* Not compared with GitHub `main` (`43b8816` unreachable).

## Recommended next steps
1. Owner decisions 1-4 and the G6.2b/G6.3/G6.4 scope.
2. Provide network and `pyotp`, run the full suite plus `admin_totp_test`; vendor OCR libraries and run the manual real-document tests.
3. Compare this tree with `main` and review the diff before merging.
