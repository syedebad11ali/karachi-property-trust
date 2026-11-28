# G6 master test report (2026-11-01)

All results below were produced in this environment on the final tree (Python 3.12, Node, Playwright 1.56 with Chromium 141, no network, no `pyotp`, no live Redis). Earlier reports by previous sessions were not carried over; the baseline was re-run first. Raw outputs were written to temporary files outside the project and are not packaged.

## Stage A - baseline (before this task's changes)
| Command | Result |
|---|---|
| `npm test` | 455 run, 455 pass |
| `python -m unittest tests.backend.test_ci_config` | 6 OK |
| `python -m unittest discover -s tests/backend -t .` | 365 run, 0 failures, **1 error**: `tests.backend.test_admin_totp` cannot import `pyotp` |

## Stage C - final regression (final tree)
| Group | Command | Result |
|---|---|---|
| Frontend | `npm test` | **475 run, 475 pass, 0 fail, 0 skipped** |
| Backend | `python -m unittest discover -s tests/backend -t .` | **388 run, 0 failures, 1 error** (`pyotp` import; the TOTP tests did **not** run) |
| CI config | `python -m unittest tests.backend.test_ci_config` | 6 OK |
| Cookies/privacy page | `python -m unittest tests.backend.test_cookies` | 31 OK (run after the privacy page change) |
| Manifest | `node scripts/manifest-report.mjs` | OCR lane anchored **17/29** (was 18/29), PDF 28/28; application path OCR **16/29** (was 17/29), PDF 28/28; verified although the manifest expects otherwise = **0** (before and after). The change is the intended D3 trade-off (see D3/D4 checkpoint). |

Focused groups: D3/D4 `ocrNumericInconclusive` 17; D2 `propertyDisplayStatus` 13 + `documentStatusDisplay` 12; D7 `propertyManualDetails` 21; disclosure `documentDisclosure` 3; owner privacy `propertyOwnerVisibility` 18; synthetic-data scanner `syntheticOwnerData` 12; D6 backend `test_owner_verification` 23 - all pass inside the totals above.

## Browser tests (real Chromium, throwaway database, `python tests/browser/<name>.py`)
Pass: `csp_test` 46/0, `a11y_basics_test` 13/0, `guest_owner_privacy_test` 22/22, `camera_upload_test` OK, `cookies_test` OK, `developer_login_test` OK, `featured_test` OK, `g4_chatbot_test` 31/0, `g5_account_data_test` 23/0, `google_button_responsive_test` 35/0, `guest_entry_test` 28/0, `guest_entry_failures_test` 6/0, `listing_lifecycle_test` OK, `listings_test` OK, `login_busy_test` OK, `login_test` OK, `messaging_test` 12/0, `prefs_test` OK, `property_images_test` OK, `signup_single_click_test` 8/0, `widget_auth_test` 58/58.

**Failed (pre-existing, reproduced identically on the original archive `ba08f0b` before any change in this series; not fixed, not investigated):**
* `creators_test`: 10 pass, 2 FAIL ("names and initial avatars are shown").
* `g3_integration_test`: 23 pass, 1 FAIL (`A22 verify-document keeps its own destination`).
* `g4_widget_test`: 8 pass, then a 15 s Playwright timeout (exit 1).
**Blocked:** `admin_totp_test` (`pyotp` not installed). **Not run:** `smoke.py` (a script, not a `*_test`).

## Throwaway real-browser probes (not committed)
D2 (home/detail/report statuses and colours), D7 (guest refused with the login dialog; registered user typing three fields: storage/cookies unchanged, no requests; Clear fields empties them). No page errors.

## Integrity checks
Mutation checks (each re-introduced defect must make a test fail): D2 12/12, D7 10/10, D3/D4 12/12, D6 backend 14/14 caught. Red-first runs on unfixed code: D2 16/25 failing, D7 11/17, D3/D4 7/17 (clean clone), D6 12/23.

## Security and privacy review (what was checked, with evidence)
Authentication/authorisation, CSRF and Origin on the owner check (tests); guests refused the Verify, Report and Owner-check views (router gate, browser-confirmed); session handling unchanged; three fail-closed limiters (tests, injected failing store); forwarded-for spoofing (tests); input validation unchanged (400 cases); no CNIC/owner name in logs or responses (tests); no sensitive manual data in storage or network (D7 tests, real browser); no new inline handlers or styles (tests; CSP 46/0); unsafe HTML: new markup uses static strings or existing escaping; no secrets, `.env` or nested archives in the tree (scan); fixtures and tests contain only synthetic data (scanner test in `npm test`). **Not verified:** live Upstash/Redis behaviour; stale-async races beyond the existing G6.1b generation counter; CSRF/limits on endpoints other than the owner check; OCR upload safety (no live OCR); production deployment settings; the private dataset's provenance.
