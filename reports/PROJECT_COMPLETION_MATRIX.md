# Project completion matrix (2026-11-02)

Labels: COMPLETE AND VERIFIED · IMPLEMENTED, NOT VERIFIED · PARTIALLY COMPLETE · NOT STARTED · BLOCKED · REQUIRES EXTERNAL CREDENTIALS · REQUIRES OWNER OR LEGAL APPROVAL · NOT APPLICABLE. "Verified" means exercised in this environment (SQLite, offline, no live third parties); see `FINAL_TEST_REPORT.md`.

| Feature | Existing implementation | Actual status | Test evidence | Remaining work |
|---|---|---|---|---|
| Homepage and navigation | SPA shell, drawer, header; **global footer added** | COMPLETE AND VERIFIED | `smoke`, `a11y_basics` 13, `csp` 46, `info_pages` 157 | none |
| Property listings | demo records, listing lifecycle, images | COMPLETE AND VERIFIED (demo data) | `listings`, `listing_lifecycle`, `property_images`, frontend suite | records are fictional |
| Property details | detail page, actions, owner card | COMPLETE AND VERIFIED | `guest_owner_privacy` 22, `propertyOwnerVisibility` 18 | - |
| Search and filters | filters and sorting on the home page | IMPLEMENTED, NOT VERIFIED in depth | indirect (`prefs`, `smoke`, frontend suite); no dedicated search audit this session | dedicated search/filter regression test |
| Registration and login | signup, login, logout, password rules, recovery | COMPLETE AND VERIFIED | `login`, `signup_single_click`, `login_busy`, `g5_account_data` 23, backend `test_auth` | - |
| Sessions | server-side, hashed cookie value, idle/absolute expiry, guest sessions | COMPLETE AND VERIFIED | backend `test_auth`, `test_guest*`, `guest_entry` 28 + 6 | - |
| Google authentication | server-side flow and UI button | REQUIRES EXTERNAL CREDENTIALS | button/UI `google_button_responsive` 35; backend tests use mocks; **no live sign-in tested** | credentials and one real sign-in test |
| Owner verification | server check, 3-way verdict, 3 fail-closed limiters | COMPLETE AND VERIFIED | `test_owner_verification` 23 + 14 mutations | live Redis not tested |
| Document upload | read in the browser; **no server upload exists** | NOT APPLICABLE server-side; browser flow IMPLEMENTED | `camera_upload_test` (graceful failure paths) | - |
| PDF extraction | PDF.js in the browser | IMPLEMENTED, NOT VERIFIED live | fixture text only (manifest PDF lane 28/28) | vendor PDF.js, test real PDFs |
| OCR | Tesseract.js in the browser | BLOCKED (no network; libraries not vendored) | fixture text only (manifest OCR 17/29, see rules) | vendor, pin, add SRI, test real photos |
| Verification rules | D3/D4 rules, 3 outcomes | COMPLETE AND VERIFIED against fixtures | `ocrNumericInconclusive` 17 + 12 mutations, manifest false-verified 0 | live OCR text not exercised |
| Price prediction | gradient-boosting model through the assistant | COMPLETE AND VERIFIED (metrics reproduced) with **documented accuracy limits** | training re-run: R² 0.9240, MAE 8.86M PKR, RMSE 12.78M, MAPE 18.6% (stored metrics reproduced exactly) | see `FINAL_SECURITY_AUDIT`/`REMAINING_WORK` note on 4 features |
| Main chatbot | assistant, history, feedback | IMPLEMENTED; live provider NOT VERIFIED | `g4_chatbot` 31, backend chat tests (mocked provider) | real Gemini request test |
| Embedded chatbot | widget with auth gate | COMPLETE AND VERIFIED (access control) | `widget_auth` 58/58, `g4_widget` 21 | live provider as above |
| Buyer/seller messaging | conversations, messages, reports | COMPLETE AND VERIFIED | `messaging_test` 12, backend messaging tests | not real-time (polling), as designed |
| Scam reporting | message/conversation reports + admin resolution | PARTIALLY COMPLETE | backend + `messaging_test`; the "Report A Scam" list is informational only | G6.2b scope undefined: listing reports need an owner decision |
| Admin dashboard | users, sessions, audit, reports, exports | IMPLEMENTED, partly verified | backend admin tests; `a11y`/`csp` load `/admin` | no dedicated admin browser journey |
| User management | status, role, logout, ban/unban | COMPLETE AND VERIFIED (API) | backend admin tests | - |
| TOTP | enrolment and verification service | BLOCKED | `test_admin_totp`, `admin_totp_test` cannot import `pyotp` | install `pyotp`, run both, test with a real authenticator |
| CSV export | admin-only `/admin/export/<kind>.csv` | IMPLEMENTED; covered by existing backend tests (not re-audited) | existing suite | formula-injection review not repeated this session |
| Cookies and preferences | consent, preferences, table | COMPLETE AND VERIFIED | `cookies_test`, `prefs_test`, `test_cookies` 31 | legal review of wording |
| Rate limiting | login, chat, owner check, messages | COMPLETE AND VERIFIED for the owner check; others by existing tests | `test_owner_verification`, existing limiter tests | chat limiter is fail-open by design (documented) |
| Privacy protection | synthetic public data, guest owner hiding | PARTIALLY COMPLETE | `syntheticOwnerData` 12, `propertyOwnerVisibility` 18 | **owner decision**: private 16,000-row dataset provenance; guest hiding is display-only |
| Footer and information pages | **new**: footer + 8 pages + 4 flowcharts | COMPLETE AND VERIFIED (code and behaviour) | `infoPages` 23, `test_site_pages` 17, `info_pages_test` 157 | **owner/legal review** of text; contact and developer details need owner input |
| Database migrations | 7 migrations | IMPLEMENTED; SQLite verified | applied in every backend test | PostgreSQL NOT VERIFIED |
| Security controls | CSP, CSRF, headers, rate limits, roles | see `FINAL_SECURITY_AUDIT.md` | route-permission matrix, bandit-style tests | SRI/vendoring, PostgreSQL |
| Automated tests | frontend + backend | COMPLETE AND VERIFIED | frontend 512/512, backend 405 run (1 env error) | - |
| Browser tests | 26 files + smoke | 25 pass, 1 BLOCKED (`pyotp`) | see test report | - |
| Deployment | `vercel.json`, CI | NOT VERIFIED | not deployed, by instruction | owner-authorised deployment |
| Documentation | README, HANDOFF, reports, VERIFICATION, flows | COMPLETE | this session | keep in sync |
