# Final baseline audit (2026-11-02)

Taken in the merged tree (`merged_working_project/kpt`, commit `9240c7e`) **before** this session's changes.

## Inventory
571 files. Frontend: native HTML/CSS and ES modules (no build step), entry `frontend/index.html` + `js/main.js`; public static pages served by `backend/web.py`. Backend: Python 3.12, Flask, versioned JSON API under `/api/v1` (blueprints: chat, health, verification, auth, account, admin, admin_totp, messages), SQLite locally with a PostgreSQL adapter, 7 migrations (`0001_auth` ... `0007_admin_totp`). Price model: scikit-learn `HistGradientBoostingRegressor` (`backend/ml`). Assistant: Google Gemini via server-side key. Rate limiting: in-memory store or Upstash REST (`backend/security/ratelimit_store.py`). Documents are read in the browser (Tesseract.js, PDF.js from a CDN). Deployment config: `vercel.json`, `.vercelignore`, `.github/workflows/ci.yml`.

## Baseline test results
| Command | Result |
|---|---|
| `npm test` | 475 run, 475 pass |
| `python -m unittest discover -s tests/backend -t .` | 388 run, 0 failures, **1 error**: `test_admin_totp` cannot import `pyotp` (installation attempted, blocked: no network) |
| `python -m unittest tests.backend.test_ci_config` | 6 OK |
| `python -m unittest tests.backend.test_owner_verification` | **23 run**, OK (counted) |
| browser tests (26 `*_test.py` + `smoke.py`, real Chromium) | 22 pass; `creators_test` 2 FAIL, `g3_integration_test` 1 FAIL (A22), `g4_widget_test` timed out once and passed later (intermittent), `admin_totp_test` blocked (`pyotp`), `smoke` OK |
Environment: no network, Chromium 141 via Playwright 1.56, SQLite only (no PostgreSQL, no Redis, no Gemini key, no Google OAuth credentials).

## Known issues at baseline
`creators_test` (stale assertion, see below), `g3_integration_test` A22 (the login dialog lost its return path), `pyotp` missing, no live OCR/PDF test possible, private owner dataset provenance undecided, OCR/PDF libraries loaded from a CDN without Subresource Integrity.
