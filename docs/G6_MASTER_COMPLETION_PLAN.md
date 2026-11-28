# G6 master completion plan (2026-11-01)

Source of truth: the project's own documents (`HANDOFF.md`, `work.md`, `docs/G6_PROGRESS_TO_DATE.md`, `docs/G6_PHASE1_AUDIT.md`, `docs/G6_PHASE2A2_PRIVACY_AUDIT.md`, `docs/G6_PHASE2A3_REMEDIATION_COMPLETE.md`, the D2 and D7 checkpoints, `docs/KNOWN_ISSUES.md`) and the continuation audit `G6_PHASE2A_AUDIT.md` (supplied inside the continuation RAR). No requirement below was invented.

## Starting state (verified, not assumed)
Working directory `/home/claude/d2/proj/kpt`, built from `karachi-property-trust-G6-integrated-to-date.zip` (SHA-256 `e4848ea5f7ebed5f52cb1e908709ceba7f63b7667f6eee4f4acdfb02581453e3`) + the D2 change + the D7 change. GitHub `main` (`43b8816`) was never reachable (no network, no `.git` in the archive): **compatibility with `main` is not claimed.** A throwaway local git repository (branch `g6-2a-d2-verified-badge`; commits `ba08f0b` = archive import, `35c58df` = D2) exists only for diffs and is not packaged. Baseline re-run here: `npm test` 455/455; `test_ci_config` 6 OK; backend suite 365 run, 0 failures, 1 error (`pyotp` not installed). D2 and D7 were present and passing.

## Requirements inventory
| # | Requirement | Source | Depends on | Files | Completion criteria | Status |
|---|---|---|---|---|---|---|
| 1 | D2 status/badge | audit D2 | - | `propertyStatus.js`, `home.js`, `featured.js`, `property.js`, `views.js` | no hard-coded Verified; fail-closed statuses | done before this task; re-verified |
| 2 | D7 manual details | audit D7 | - | `property.js`, `actions.js` | no fake save; no storage | done before this task; re-verified |
| 3 | **D3** OCR digit-drop false positive | audit D3, R3 | - | `domain/extraction.js` | digit-dropped area never verifies; contradiction = mismatch | **done** |
| 4 | **D4** inconclusive vs mismatch | audit D4, R3 | 3 | `extraction.js`, `documentVerification.js` | survey/address/area/no-record follow the evidence | **done** |
| 5 | **D6** owner-name check + limiter | audit D6 | - | `backend/records/ownership.py`, `api/verification.py`, `app.py` | stricter names; fail-closed, per-user/IP/property limits | **done** (see limits) |
| 6 | Honest wizard wording | G6 audit step 4 | G6.1b history | `verifyDocument/views.js` | sentence shown | **done** |
| 7 | `docs/VERIFICATION.md` (new) | G6 audit step 4 | 3-5 | docs | exists, matches code | **done** |
| 8 | Correct `privacy.html`, `COOKIES.md`, `API.md` | G6 audit step 4 | 5, 6 | those files | match code | **done** |
| 9 | Optional injected-control browser case + CI registration | G6 audit step 4 ("optional") | - | `tests/browser` | - | **not done** (optional; see REMAINING) |
| 10 | Live OCR: vendor Tesseract.js, PDF.js, language data, CSP, manual real-document tests | G6 audit step 5 | network, owner decision | `index.html`, `services/ocr.js`, `headers.py`, `scripts/vendor_assets*.json` | real documents read | **blocked** (no network; separate task) |
| 11 | G6.2b, G6.3, G6.4 | named in the task brief only | **scope decisions** | - | - | **not started: no requirements exist in any project document** |
| 12 | Open decisions: manual entry behind login, who vendors OCR libraries, optional per-account owner-check limit | G6 progress report | owner | - | - | per-account limit now implemented (item 5); the rest need the owner |

Execution order followed: preserve D2/D7 -> baseline -> inventory -> D3 -> D4 -> integrate with D2/D7 -> D6 -> documented step-4 items -> security/privacy review -> regression and integration -> documentation -> package. Details: `G6_PHASE2A_D3D4_CHECKPOINT.md`, `G6_PHASE2A_D6_CHECKPOINT.md`, `G6_MASTER_TEST_REPORT.md`, `G6_REMAINING_WORK.md`.
