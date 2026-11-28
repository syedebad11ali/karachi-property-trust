# Final test report (2026-11-02)

## TOTP / QR / recovery codes: final verification (Session 13, 2026-11-24)
| Command (run individually, merged working tree) | Result |
|---|---|
| `node --test tests/frontend/adminRecoveryUi.test.js` | 9/9 pass, 0 skipped |
| `python -m unittest tests.backend.test_admin_totp_recovery -v` | 33 OK, 0 skipped |
| `python -m unittest tests.backend.test_admin_totp -v` | 27 OK, 0 skipped |
| `python tests/browser/admin_totp_recovery_test.py` | `admin_totp_recovery: OK` |
| `python tests/browser/admin_totp_test.py` | `admin_totp: OK` |
| `python tests/browser/admin_totp_qr_test.py` | `admin_totp_qr: OK` |
| `python tests/browser/admin_totp_recovery_edge_test.py` x2 (after the 1st dev pass) | `admin_totp_recovery_edge: OK` both, 0 findings, identical summaries |
Failures met on the way (all resolved): 3 stale expectations in the first edge run; a CSP-blocked string-eval wait in the new test; a harness that lost its findings on a timeout. Application defects found and fixed: normalised echoes shown, inherited-property lookups returning a function or object, a silent dialog on a thrown request. Negative controls: 44 findings against the pre-fix `admin.js`, 18 against the pre-hardening files (clean FAIL). Clipboard denial was simulated (not a real permission prompt). BFCache: the control page was restored; `/admin` was not (`no-store`), so no real BFCache restoration of `/admin` was tested; Chromium 153 only. No Session 13 results ZIP was supplied; these are this sandbox's own logs. Not covered: a real authenticator app, PostgreSQL concurrency, non-Chromium browsers, assistive technology. Evidence: `/mnt/user-data/outputs/session13/final_verification/`.

## Admin TOTP recovery-code UI (Session 12, 2026-11-20): built and verified
| Command | Result |
|---|---|
| `node --test tests/frontend/adminRecoveryUi.test.js` x10, isolated, files unchanged between runs | 10/10 runs, 9/9 each |
| `node --test` strictStyles + infoPages + cookies + messaging + adminRecoveryUi | 73/73 |
| `python -m unittest tests.backend.test_admin_totp_recovery -v` | 33 OK, 0 skipped |
| `python -m unittest tests.backend.test_admin_totp -v` | 27 OK |
| `python tests/browser/admin_totp_recovery_test.py` | `admin_totp_recovery: OK` x2 (the first-ever run failed on a wrong wait-state in the test, fixed) |
| `python tests/browser/admin_totp_test.py` / `admin_totp_qr_test.py` | `admin_totp: OK` / `admin_totp_qr: OK` |
The "8/9" frontend run was the earlier assertion `!/recovery_code/.test(regen)` (it matches the response field `data.recovery_codes`); the failing log (12:19:47) predates the test edit (12:19:52) and the passing logs (12:19:57); re-running the old expression against the unchanged source matched 3/3, the corrected one 0/3. The hashes before the three original runs were not recorded then (reconstructed from mtimes). The source-text assertion was then replaced by tests of the real payload builders (`stepupBody`, `disableBody`, `regenerateBody`) and by a browser capture of the real requests: step-up `{action, code}` x1 and `{action, recovery_code}` x3, regenerate `{code, password}` x3, enroll start `{password}`, confirm `{code}`, never both code fields; a recovery code typed into the regenerate dialog sends nothing. Mutation controls on a scratch copy (regenerate also sending a recovery code, accepting one, step-up sending both, handler bypassing the builder): all caught; baseline and restored 9/9. Not covered: real authenticator app, PostgreSQL, assistive technology, clipboard-blocked fallback, non-Chromium browsers, `disable` payload in a browser. Evidence: `/mnt/user-data/outputs/session12/recovery_ui/`.

## Admin TOTP recovery codes (Session 11, 2026-11-20): backend verified, four test failures resolved (UI added in Session 12)
| Command | Result |
|---|---|
| `python -m unittest tests.backend.test_admin_totp_recovery -v` | **33 tests OK**, 0 skipped, 3 consecutive runs |
| each of the 4 formerly failing tests, alone in a fresh process | all OK (before the fix: all 4 failed alone as well) |
| `python -m unittest tests.backend.test_admin_totp -v` | 27 OK |
| `python -m unittest tests.backend.test_sql_portability tests.backend.test_dependencies -v` | 7 OK |
| `python tests/browser/admin_totp_test.py` / `admin_totp_qr_test.py` | `admin_totp: OK` / `admin_totp_qr: OK` |
The first run had 30 tests: 26 passed, 4 failed. All four were test defects: (1) `assertNotIn("recovery_codes", ...)` also matched the allowed `recovery_codes_remaining` count, the status contract is a count only; (2) and (4) the tests sent more than the 8 counted attempts the real limiter allows per user and IP in 5 minutes (the enrolment confirm already counts), proven with a second app instance that is not limited; (3) HTTP 200 from `POST /auth/login` was the documented `/nice-try` decoy: no session cookie, 0 new session rows, `/auth/me` null, admin endpoints 401, while the real password creates a session. No application code changed in this step; production limits unchanged. Tests added: 2 guards (limit pinned at 8 / 300 s, no leakage between app instances) and 1 for the pointer layer of invalidation (found by mutation control M2). Mutation controls (in memory): one-time, pointer, atomicity, hashing, rate limit, status leak and password re-auth regressions are all detected (8, 2, 4, 3, 3, 1, 2 failing tests; baseline 0).
Not covered: the admin page does not display the codes yet (no UI, no browser test for it); PostgreSQL concurrency (reasoned, not run); a real authenticator app; the full suites. Evidence: `/mnt/user-data/outputs/session11/recovery_codes/`.

## TOTP enrolment QR display (Session 10, 2026-11-18): IMPLEMENTED, tests pass
Segno 1.6.6 (wheel SHA-256 `28c7d081ed0cf935e0411293a465efd4d500704072cdb039778a2ab8736190c7` verified, installed offline, pinned `segno==1.6.6`); PyOTP 2.10.0 unchanged. Changed: `pyproject.toml`, `backend/services/totp_qr.py` (new), `backend/api/admin_totp.py`, `frontend/admin.html`, `frontend/js/admin/admin.js`, `frontend/css/auth.css`, `docs/ADMIN.md`, `docs/KNOWN_ISSUES.md`, plus new `tests/backend/test_admin_totp_qr.py` and `tests/browser/admin_totp_qr_test.py` (diff: `/mnt/user-data/outputs/session10/totp_qr_impl/totp_qr_code.diff`).
| Command | Result |
|---|---|
| `python -m unittest tests.backend.test_admin_totp_qr -v` | 13 tests OK, 0 skipped, 3 consecutive runs |
| `python -m unittest tests.backend.test_admin_totp -v` | 27 tests OK (unchanged) |
| `python -m unittest tests.backend.test_dependencies -v` | 4 OK |
| `python tests/browser/admin_totp_test.py` | `admin_totp: OK` (52 s) |
| `python tests/browser/admin_totp_qr_test.py` | `admin_totp_qr: OK`, 6 of 6 runs |
| `node --test tests/frontend/{strictStyles,infoPages,cookies,messaging}.test.js` | 64/64 pass |
Negative controls for the new browser test: segno unimportable -> fails (timeout, exit 1); wrong QR text -> `PROBLEM: the rendered QR does not decode to the displayed provisioning URI`.
Covered: QR from the correct URI (parsed by PyOTP, issuer/secret/6 digits/30 s), independent decode (OpenCV classic then Aruco decoder; the API's SVG rebuilt without Segno, and the Chromium-rendered element), three finder patterns + quiet zone, inert SVG (no script/style/href/title), unauthorised (anonymous, non-admin, no CSRF, wrong password, GET) get nothing and create no secret, a second admin gets only their own, no secret/URI/QR in 7 unrelated API responses or in logs/stdout/stderr or the server's output, `no-store` and no ETag/Last-Modified, CSP violations 0, QR and key cleared after confirm and absent after reload, fail-soft when Segno is missing or errors (class-name-only log). Finding: OpenCV's classic decoder alone misses about 2% of valid codes (11/600); both decoders never failed together (0/600); tests use both and seeded secrets.
Not verified: a real authenticator app, PostgreSQL, Vercel production headers, the full suites. Recovery codes not implemented.

## TOTP enrollment QR display (Session 9, 2026-11-18): was BLOCKED (superseded by Session 10 above)
No code or tests were changed, so no test results exist for this feature. Blocker: no QR encoder available (`qrcode`, `segno`, `pyqrcode`, `qrcodegen` not installed; `python -m pip download ... segno` exit 1 "No matching distribution found"; PyPI DNS fails). The existing TOTP results (backend 27 OK, `admin_totp: OK`, Session 8) are unaffected and were not re-run. Existing enrollment flow already has `Cache-Control: no-store`, an audit event without the secret, no logging, and a manual setup key (`#totp-secret`); the QR image is the only gap. Details and options: `/mnt/user-data/outputs/session9/totp_qr/` and the Session 9 block in `AI_EXECUTION_STATE.md`.

## Real `pyotp` verification (Session 8, 2026-11-18): PASS
Pin `pyotp==2.10.0` unchanged. Wheel SHA-256 `1df2f6a1bcc3bb0716172a5215ddc2f8c7c7fd26a13df9927d52e1746934836c` verified, installed offline: `python -m pip install --no-index --no-deps --break-system-packages .../pyotp-2.10.0-py3-none-any.whl` (exit 0). Genuine: `importlib.metadata` 2.10.0, `pyotp.__file__` = `/usr/local/lib/python3.12/dist-packages/pyotp/__init__.py`, installed files byte-identical to the wheel, RFC 6238 vector correct, no stand-in. (This release defines no `pyotp.__version__`.)
Tests: `python -m unittest tests.backend.test_admin_totp -v` **27 tests OK** (exit 0, 9 s); `python tests/browser/admin_totp_test.py` **`admin_totp: OK`** (exit 0, 60 s; no per-check output). Failed 0, blocked 0. No mocks. Not covered: QR rendering and recovery codes (not implemented), `test_totp_missing_library.py` (not run), clean-install-from-PyPI behaviour. Evidence: `/mnt/user-data/outputs/session8/pyotp_real/`.

## Real `pyotp` verification (Session 7, 2026-11-18): was BLOCKED (superseded by Session 8 above)
Pin: `pyotp==2.10.0` (`pyproject.toml`). Environment: system Python 3.12.3, `find_spec("pyotp")` = None, no `pyotp*`/`pyotp_standin*` on disk. Command: `python -m pip install --break-system-packages --retries 1 --timeout 8 pyotp==2.10.0` -> exit 1 (name resolution failure, "No matching distribution found"); `pypi.org` and `files.pythonhosted.org` unreachable (network disabled). No import version or location exists to report.
Tests: `tests/browser/admin_totp_test.py` **BLOCKED** (not run); `tests/backend/test_admin_totp.py` **BLOCKED** (not run); `tests/backend/test_totp_missing_library.py` not run (missing-library behaviour only, not genuine TOTP). Passed 0, failed 0. No stand-in or mock was used, so **genuine TOTP functionality remains unverified.** Log: `/mnt/user-data/outputs/session7/pyotp_verify/install_attempt.txt`.

## `csp_test.py` and `widget_auth_test.py` chatbot-toggle fix (Session 6, 2026-11-17)
Test files only; application code unchanged. Each file gained `ensure_open(pg)` (same detect-then-click logic as the g4 helper; the opacity wait polls plain `evaluate()`), replacing three unconditional launcher clicks: `csp_test.py` x2 (anonymous and registered-user `/chatbot-demo`), `widget_auth_test.py` `open_widget` x1. No assertion changed (`check(` sites 22 -> 22, 29 -> 29). Diff: `/mnt/user-data/outputs/session6/chatbot_toggle_fix/csp_widget_auth.fix.diff`.
Results, sequential on an idle machine: `csp_test.py` first run 46/46 (exit 0, 32 s) and 5 more runs 46/46 each (29-30 s); `widget_auth_test.py` first run 58/58 (exit 0, 15 s) and 5 more runs 58/58 each (14-15 s). **12 of 12 pass, 0 failed.** The earlier recorded `csp_test` result was 46/0, unchanged.
Limit: idle runs only; neither test was run under load, and in both tests the widget starts closed on a fresh page, so the old click was a latent risk rather than an observed failure. Logs: `/mnt/user-data/outputs/session6/chatbot_toggle_fix/runs/`.

## `g4_widget_test` fix under load (Session 5, 2026-11-17)
Test, application and ZIP unchanged. 12 invocations of `python tests/browser/g4_widget_test.py`, 3 batches of 4 concurrent (max 4), each instance with its own ports and temp DB, all overlapping; 1-CPU sandbox, peak 1-minute load average 10.55, runs took 50.4-51.7 s (about 16 s alone). **Result: 12 of 12 exit 0, 252 of 252 checks passed, 0 failed.**
  b1a: exit 0, 21 passed / 0 failed, 50.7 s
  b1b: exit 0, 21 passed / 0 failed, 50.9 s
  b1c: exit 0, 21 passed / 0 failed, 50.4 s
  b1d: exit 0, 21 passed / 0 failed, 50.4 s
  b2a: exit 0, 21 passed / 0 failed, 51.1 s
  b2b: exit 0, 21 passed / 0 failed, 51.2 s
  b2c: exit 0, 21 passed / 0 failed, 51.3 s
  b2d: exit 0, 21 passed / 0 failed, 51.2 s
  b3a: exit 0, 21 passed / 0 failed, 51.6 s
  b3b: exit 0, 21 passed / 0 failed, 51.7 s
  b3c: exit 0, 21 passed / 0 failed, 51.4 s
  b3d: exit 0, 21 passed / 0 failed, 51.6 s
Before the fix, 17 of 24 runs at 4 concurrent failed (Session 3). This shows the fix held in 12 controlled load runs; it does not prove the test can never fail. Only each run's stdout/stderr was kept (the test discards server output); no failures occurred, so there is no failure evidence. Secret scan of logs: 0 hits. Logs: `/mnt/user-data/outputs/session4/load_verify/`.

## `g4_widget_test` test-state fix (Session 4, 2026-11-17)
Change (test only): `ensure_open(pg)` clicks `.pc-launcher` only when `.pc-root.pc-open` is absent, then waits for the open class, visible `.pc-panel`/`.pc-compose`/`.pc-input` and panel opacity 1; `open_widget` = `goto` + `ensure_open`; the three unconditional clicks (old lines 57, 85, 108) now use it. No assertion changed (21 checks still run). Diff: `/mnt/user-data/outputs/session4/g4_widget_fix/g4_widget_test.fix.diff`. Application code unchanged.
Commands: `python tests/browser/g4_widget_test.py` once, then 10 sequential runs. Results: single run 21/21 (20 s); sequential seq01-seq10 each exit 0, 21 passed / 0 failed (14-16 s each). **11 of 11 pass.**
Limit: the unfixed test also passed 17/17 idle, so idle passes do not prove the fix. It was NOT run under load in Session 4 (excluded by that task); see the Session 5 section for the load verification. Siblings with the same pattern (`csp_test.py` 2 clicks, `widget_auth_test.py` 1 click) were fixed in Session 6, see below. Still unexplained: the originally reported "stuck on /login" signature. Logs: `/mnt/user-data/outputs/session4/g4_widget_fix/runs/`.

## `g4_widget_test` intermittent failure: investigation (Session 3, 2026-11-17)
49 runs of this one test (the other 26 browser tests were not run): 25 pass, 24 fail. Idle: 17/17 pass (7 unmodified, 10 passive). Under 4 concurrent instances: passive 6/20 pass; **unmodified original 1/4 pass**; under 8 concurrent: 1/8 pass. 23 failures are a 30 s timeout on `fill(".pc-input")` after the post-login launcher click, 1 is `wait_for_selector(".pc-compose")` hidden; none stayed on /login. Server logs were identical for pass and fail (login 200, no 5xx, no errors). Root cause (observed signature): the test's unconditional launcher click closes an already-open widget (state restored from `sessionStorage`) and the next `fill` succeeds only within the ~200 ms CSS closing window; established from DOM snapshots in 12/12 traced runs plus paired timings (limit: no controlled experiment). It is a test defect, not an application fault. **Fixed in Session 4 (below);** the originally described "stuck on /login" signature was not reproduced and remains unexplained. Details: `/mnt/user-data/outputs/session3/g4_widget_trace/INVESTIGATION_REPORT.md`. Earlier statements in this report that `g4_widget_test` passes (21 PASS) describe unloaded runs.

Final tree = merged baseline + this session's changes. Environment: Python 3.12, Node, Playwright 1.56 + Chromium 141, SQLite, **offline**, no `pyotp`, no Redis/PostgreSQL/Gemini/Google OAuth. Raw outputs were written to temporary files and are not packaged.

## Baseline versus final
| Group | Command | Baseline | Final |
|---|---|---|---|
| Frontend | `npm test` | 475/475 | **512/512**, 0 skipped |
| Backend | `python -m unittest discover -s tests/backend -t .` | 388 run, 1 error | **405 run, 0 failures, 1 error** (`pyotp` import: `test_admin_totp` did not run) |
| CI config | `python -m unittest tests.backend.test_ci_config` | 6 OK | 6 OK |
| Owner verification | `python -m unittest tests.backend.test_owner_verification` | 23 | 23 (counted) |
| Manifest | `node scripts/manifest-report.mjs` | OCR anchored 17/29, PDF 28/28; application path OCR 16/29, PDF 28/28; false verified 0 (the OCR figures already include the intended D3 trade-off, 18 -> 17 and 17 -> 16, see the D3/D4 checkpoint) | **unchanged**: no extraction or verification rule changed this session; false verified still **0** |
New this session: frontend `infoPages` 23, `documentLoginReturn` 6, +8 strict-style pages (475 -> 512); backend `test_site_pages` 17 (388 -> 405).

## Browser tests (`python tests/browser/<name>.py`)
**Pass (25 of 26 plus `smoke`):** `csp_test` 46, `a11y_basics_test` 13, `guest_owner_privacy_test` 22, `info_pages_test` **157 (new)**, `g3_integration_test` **71 (was failing at A22, fixed)**, `creators_test` **11 (was failing, stale assertion fixed)**, `g4_widget_test` 21 (passed on 3 consecutive final runs; it timed out once earlier under load: intermittent), `g4_chatbot_test` 31, `g5_account_data_test` 23, `google_button_responsive_test` 35, `guest_entry_test` 28, `guest_entry_failures_test` 6, `messaging_test` 12, `signup_single_click_test` 8, `widget_auth_test` 58, and `camera_upload`, `cookies`, `developer_login`, `featured`, `listing_lifecycle`, `listings`, `login_busy`, `login`, `prefs`, `property_images` (all OK), `smoke` OK.
**Blocked:** `admin_totp_test` (`pyotp` not installed). **Failed:** none in the final tree.
Tolerated in browser runs: failed requests to `cdn.jsdelivr.net` and `fonts.googleapis.com` only (offline sandbox); the information pages themselves load nothing external.

## New test coverage this session
* `tests/frontend/infoPages.test.js` (23): page scaffold, headings, unique ids, aria references, no inline script/style/handler, every internal link and anchor resolves, footer content and links, dynamic year (integer only), GitHub link only for a valid https URL, contact validators, `loadSiteInfo` never throws, `fillSiteFields` writes text and hides empty rows, overclaim and invented-contact guards, required honesty statements, cookie table equals privacy page equals `COOKIES.md`, About Us creators equal the app header's creators, **flowchart geometry (inside canvas, no overlap, text fits)**, flowchart content against code facts.
* `tests/backend/test_site_pages.py` (17): the eight routes (+`.html`), CSP without `unsafe-inline`, assets served, sitemap, 404 page, no invented contact in static pages, `/api/v1/site/info` (nothing configured -> all null; valid values returned; malformed emails/URLs dropped; control characters stripped; length limits; read-only; no legacy alias; exposes only nine approved fields).
* `tests/browser/info_pages_test.py` (157): see file header; registered in CI.
* `tests/frontend/documentLoginReturn.test.js` (6): the document-check login dialog returns to `/#verify-document`; open-redirect inputs rejected.
* Mutation checks: 15 re-introduced defects in the footer/pages code (hard-coded year, unvalidated GitHub link, permissive validators, `innerHTML`, link to a missing page or feature, overlapping flowchart boxes, overclaim, invented contact, missing route, page dropped from the strict CSP list) were each caught; 1 more for the return path (3 tests fail without the fix).

## Price model evaluation (independent re-run, metrics only)
`train_model` re-run on the 16,000-row dataset (13,009 priced rows, 4 property types), stratified 80/20 split, seed 42: R² **0.9240**, MAE **8,862,435 PKR**, RMSE **12,782,134**, MAPE **18.6%**, group-mean fallback R² 0.9205 - **identical to the stored metrics**. Estimator `HistGradientBoostingRegressor`; features `area_name, property_type, block_number, rooms`. Leakage check: no duplicate rows, but **99.9% of test rows (2,599 of 2,602) share an exact feature combination with training rows**; only 3 test rows had unseen combinations (too few to conclude anything). Reading: the figures describe accuracy for known area/type/block/room combinations; the model adds little over a lookup of those combinations (0.924 vs 0.9205) and has no size feature. Estimates must stay labelled as estimates.

## Not run / not verified
Live OCR and PDF reading; live Gemini request; live Google sign-in; PostgreSQL; live Upstash/Redis; TOTP with a real authenticator (`pyotp` missing); bandit and dependency scanners (not installed); production deployment; a real WinRAR open of the ZIP.
