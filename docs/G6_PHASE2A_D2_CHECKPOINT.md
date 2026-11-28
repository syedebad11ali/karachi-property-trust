# G6.2a D2 - verification status and badge correction (checkpoint, 2026-11-01)

Scope: audit defect D2 only (`G6_PHASE2A_AUDIT.md`, not present in this archive; read from the copy inside the continuation RAR). D3, D4, D6 and D7 were not touched.

## Source state this was done on (read first)
The brief names GitHub `main` at commit `43b8816`. **That branch could not be inspected**: there is no network in this environment and the supplied archive carries no `.git`. The work was done on `karachi-property-trust-G6-integrated-to-date.zip` (SHA-256 `e4848ea5f7ebed5f52cb1e908709ceba7f63b7667f6eee4f4acdfb02581453e3`), the integrated G6.1 + G6.2a-1 + G6.2a-3 tree, which may differ from `main`. A throwaway local git repository and branch `g6-2a-d2-verified-badge` were created only to take a diff; they are not part of any deliverable and their hashes mean nothing for `main`. Before merging, check the diff against the real `main`.

## Defect found
**D2 (as audited):** `DEMO_PROPERTY_DISPLAY_STATUS = 'verified'` (a constant in `data/properties.js`) was used instead of `overallStatus(p)` at four display sites, and two more sites hard-coded the text. Result: every property showed a green **Verified** on the home card, the featured carousel, the detail page, "My Verifications"/"Saved" rows and the report's **Overall Result**, whatever its own checks said. Real overall statuses of the eight records: p1, p2, p3, p6, p7 review; p4, p8 unchecked; **p5 issue** (two issues, two reviews); **none verified**. `propertyDisplayStatus.test.js` asserted "Verified" on purpose (a recorded decision); that decision is reversed by this task.

**Second defect found while checking the document views (same family, not in the audit):** `renderDocHistoryList` ("My Document Checks") looked every stored result up in the *manual* table (`DOC_STATUS_META`). Upload-pipeline results use other words (`verified`, `not_verified`, `suspicious`, `unable_to_verify`, `ocr_failed`), so the list **threw** for every upload result and for any missing/invalid stored status, and would have printed `undefined` as the title (upload results carry the type in `extraction.documentType.type`, not `docType`). Separately, `AUTO_STATUS_META[r.status]` / `DOC_STATUS_META[r.status]` also resolved prototype names such as `constructor` and threw or printed `undefined` on the manual result screen. None of these produced a false Verified; they failed instead of showing the true result.

## Root cause
A deliberate display shortcut (the constant) bypassing the existing derivation, plus status lookups that assumed one pipeline's vocabulary and trusted the key without an own-property check.

## Fix (no new states; no schema, auth, backend or data change)
| File | Change |
|---|---|
| `frontend/js/domain/propertyStatus.js` | `overallStatus` now tolerates missing/invalid data. New `safeStatus`, `statusMeta`, `statusTone`, `categoryStatus`. Only the exact strings `verified/review/issue/unchecked` pass; anything else (undefined, null, wrong case, objects, `constructor` ...) is `unchecked` = "Not Checked". Overall `verified` still needs **every** category exactly `verified`. |
| `frontend/js/data/properties.js` | Constant removed (a comment explains why). |
| `frontend/js/features/home.js` | Card shows `STATUS_META[overallStatus(p)]` instead of fixed text; colour modifier per status. |
| `frontend/js/features/featured.js` | Same for the carousel line (a record with no checks reads Not Checked). |
| `frontend/js/features/property.js` | Detail, report overall, all lists use `overallStatus(p)`; report/verify rows, counts and notes use `categoryStatus` so a missing or invalid category cannot throw or read as verified. The report disclaimer gains one sentence: the statuses shown are demonstration values, not the result of a check on a real property. |
| `frontend/css/browse.css`, `featured.css` | `warn`/`bad` (and `mute` for the carousel) colour modifiers using existing `--warn/--bad/--mute` tokens. |
| `frontend/js/features/verifyDocument/views.js` | Own-property lookups; unknown/missing status falls back to the **existing** "unable" state of that pipeline (`unable_to_verify` / `unable_to_determine`), never to a verified one; history rows resolve each stored result in its own vocabulary and escape/derive the title. |

## Behaviour before and after
| Place | Before | After |
|---|---|---|
| Home card, every property | `✓ Verified` (green) | its own status, e.g. `⚠ Review Required` (amber), `– Not Checked` (grey), p5 `! Potential Issue` (red) |
| Featured carousel | `✓ Verified` | its own status |
| Detail page stat, list rows, report Overall Result | `Verified` (constant) | `overallStatus(p)`; p5 = Potential Issue |
| Report A Scam list | already correct | unchanged |
| Property with every check `verified` | would show Verified | still shows green Verified (tested with a temporary all-verified record) |
| Missing/invalid category or status | page throws, or constant hid it | Not Checked; overall never Verified |
| Upload result, history row, status `verified` | row crashed | `✓ DOCUMENT VERIFIED` (only because the result really is verified) |
| History row, `not_verified` vs `unable_to_verify` | crash | distinct rows (`⚠ DOCUMENT NOT VERIFIED` / `– UNABLE TO VERIFY`) |
| Missing/invalid document status | crash or `undefined` | `UNABLE TO VERIFY` (upload) / `Unable to Determine` (manual) |

## Tests
- `tests/frontend/propertyDisplayStatus.test.js` **rewritten** (was 4 tests asserting the constant, CRLF; now 13, LF per `.gitattributes`): all 8 properties at all 7 display sites, p5 specifically, genuinely verified record, worst-check precedence, 23 invalid/hostile values, missing category/status/verification, helper unit tests, a source scan that forbids the constant and hard-coded `✓ Verified` text, the report wording.
- `tests/frontend/documentStatusDisplay.test.js` **new** (12 tests): both result screens, both history pipelines, invalid and prototype-name statuses, title never `undefined`, escaping, vocabularies stay distinct.
- Twelve defect re-introductions (hard-coding each site, invalid-as-verified, missing-as-verified, "some" instead of "every", prototype lookup, manual fallback to Likely Original, old history lookup, `undefined` title) were each caught (1-8 failing tests each). The new tests were first run red against the unfixed code (16 of 25 failing).

## Results actually executed (this environment)
| Check | Result |
|---|---|
| `npm test` | **434 run, 434 pass, 0 fail, 0 skipped** (was 413) |
| the two new/rewritten test files | 25/25 |
| `python -m unittest tests.backend.test_ci_config` | Ran 6, OK |
| `tests/browser/csp_test.py` | 46 PASS, 0 FAIL |
| `tests/browser/a11y_basics_test.py` | 13 PASS, 0 FAIL |
| `tests/browser/guest_owner_privacy_test.py` | 22 passed, 0 failed (it exercises the detail page) |
| throwaway real-Chromium probe (not committed) | home cards show per-property statuses and colours; no "Verified" text on home; p5 Potential Issue (red) on detail and report; no page errors |

**Not run:** the full backend suite, the other browser tests, `scripts/manifest-report.mjs` (no extraction or verification-rule file changed), live OCR/PDF.

## Remaining D2 limitations
1. The property records' category statuses and notes are static demonstration strings (for example "Seller identity matches ownership record"). They are now displayed faithfully, but they are not results of checking a real property. Only the report page carries the "demonstration values" sentence; the detail and verification pages do not.
2. Marketing copy still says "verified": the home tagline (`home.js`) "Find verified properties in Karachi", `login.html` "Find Verified Properties in Karachi" and "Verified Listings & Document Verification / Real & verified docs". These are not badges and were left unchanged; whether to reword them is a copy decision.
3. A document status of `verified` is only as good as the comparison rules; D3 (digit drop in approved area) can still yield a false `verified`. This task changes display, not rules.
4. The manual pipeline's green "Likely Original" is existing behaviour; its text says it is not official authentication.
5. Source state is the integrated archive, not `main` at `43b8816` (see above).

## Not touched
D3, D4, D6, D7; authentication; database/migrations/Neon; Google sign-in; chatbot; extraction and verification rules; the private datasets, spreadsheets and notebooks. Nothing pushed, deployed or zipped.
