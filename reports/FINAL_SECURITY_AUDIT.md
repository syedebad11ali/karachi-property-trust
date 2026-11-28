# Final security and privacy audit (2026-11-02)

Scope: the merged tree as delivered. Method: code reading, the project's own tests, new targeted tests, static pattern scans, and real-browser checks. **A scanner or a test suite does not prove the application is secure**; this lists what was checked and what was not.

## Findings
| # | Severity | Finding | Status |
|---|---|---|---|
| S1 | **Medium** | The OCR and PDF libraries are loaded from `cdn.jsdelivr.net` with **no Subresource Integrity** and a floating `tesseract.js@5` version (`index.html` lines 101-102). A compromised CDN or release could run script in the app origin (the CSP allows that host). | **Open.** Fix = vendor and pin both libraries (blocked: no network here). |
| S2 | Low | The owner-name check's `unable_to_verify` for near variants tells a prober their guess is close. | Accepted trade-off, bounded by login and three fail-closed limits (user, 5x IP, 6 per 10 min per user+property). Reverting is one line. |
| S3 | Low | Fail-closed limiter: an Upstash outage refuses owner checks with the generic 429 text. Without Upstash the limits are per server process. | Documented (`docs/API.md`, `.env.example`). Confirm the production setting. |
| S4 | Low | The chat limiter's store fails open by design (availability over strictness). | Unchanged, documented. |
| S5 | Info | `developer-login` / dev-skip routes exist; gated by `dev_skip_enabled`, "never in production". | Not re-audited beyond the existing tests. |
| S6 | Info | **Privacy:** the private 16,000-row dataset (owner names) is still in the archive; public `properties.js` holds synthetic records; guest hiding of owner cards is display-only. | **Owner decision required** (provenance and distribution). |
| S7 | Info | The new public endpoint `GET /api/v1/site/info` is intentional; it returns only owner-configured, validated values, nothing by default. | Added to the route-permission allow-list deliberately; tested. |
| S8 | Info | A fixed this session: the document-check login dialog dropped its return path (functional defect, no security impact; the return path is passed through the open-redirect-safe `safeNext`). | Fixed, tested. |
No critical or high findings were identified in the code reviewed. That is not a statement that none exist.

## Checked, with evidence
* **Authentication and authorisation:** route-permission matrix over the real URL map (every route outside an explicit public list refuses anonymous and guest users; 14 tests, now including `/site/info`); admin and ban endpoints role-checked; account views refused to guests by the router and the server; document-check login return path tested.
* **Sessions, cookies, CSRF:** existing suite plus `cookies_test`; the new owner-check tests assert CSRF/Origin refusal. Cookie table on `/cookies` = `/privacy` = `docs/COOKIES.md` (tested).
* **Rate limiting and proxy trust:** owner check limited per user, per IP and per user+property; forged `X-Forwarded-For` ignored without `TRUSTED_PROXY_HOPS`; failing store refuses (tests with an injected failing store).
* **Input validation / output encoding:** new site-info validators (plain emails, https URLs without credentials, control characters stripped, length limits); pages write configured text with `textContent`, never `innerHTML` (test + a hostile name in a real browser created no element and ran no script). 7 f-string SQL sites reviewed: fixed literals and `?` placeholders only, values bound (also covered by `test_bandit_hardening`).
* **CSP:** every new page is in the strict-style list; no inline script, style or handler (`strictStyles` test over each page's module graph; `csp_test` 46; no CSP violation in the new browser test).
* **File uploads:** none exist server-side (`request.files` absent); documents are read in the browser and not uploaded (test pins the wizard's only network call to a bundled sample).
* **Sensitive data:** no secrets or `.env` in the tree (pattern scan, names only); `.env.example` has blank placeholders; logs and responses carry no owner name (tests); test fixtures are synthetic (scanner test in `npm test`); no CNIC stored in browser storage by the manual notes form (D7 tests).
* **Dangerous primitives scan (backend):** no `eval`, `exec`, `shell=True`, `os.system`, `pickle.load`, `yaml.load`, `verify=False`, unsafe template filters.

## Not verified
Live Redis/Upstash behaviour; PostgreSQL; real TOTP; bandit and dependency scanners (not installed); CSRF and rate limits on every endpoint other than the owner check (existing tests cover them, not re-derived); stale-async races beyond the existing G6.1b generation counter; production headers behind the real proxy; any penetration test.
