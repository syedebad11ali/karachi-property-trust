# Dual-archive merge report (2026-11-02)

## The two archives (measured, not assumed)
| | Archive A (G6 completed) | Archive B (complete project, as uploaded) |
|---|---|---|
| File | `karachi-property-trust-G6-completed.zip` | `karachi-property-trust-G6-integrated-to-date.zip` |
| SHA-256 | `ebe455e803e69fbe89a66504bbd1b3002268b8fee9958946fb2641775d791f34` | `e4848ea5f7ebed5f52cb1e908709ceba7f63b7667f6eee4f4acdfb02581453e3` |
| Size | 109,875,643 bytes | 109,765,682 bytes |
| Files | 571 (no directory entries) | 558 (+54 directory entries) |
| `unzip -t` | no errors | no errors |
Both were extracted separately under `KPT_WORK/originals/`; neither was modified. The earlier baseline `karachi-property-trust-G6_1-integrated.zip` still has SHA-256 `ef8f7052...1a59` (unchanged).

## What the comparison showed
File-by-file SHA-256 comparison: **0 files exist only in B, 13 only in A, 26 are in both with different contents, 532 are byte-identical.** Archive A is therefore **a strict superset of Archive B**, not a partial G6 subset: it was produced from B by the earlier G6 sessions (D2, D7, D3, D4, D6, wording and documentation). Nothing in B is missing from A, so there is nothing to re-add and no deletion is possible.

**Only in A (13):** `docs/G6_MASTER_COMPLETION_PLAN.md`, `G6_MASTER_TEST_REPORT.md`, `G6_PHASE2A_D2_CHECKPOINT.md`, `G6_PHASE2A_D3D4_CHECKPOINT.md`, `G6_PHASE2A_D6_CHECKPOINT.md`, `G6_PHASE2A_D7_CHECKPOINT.md`, `G6_REMAINING_WORK.md`, `docs/VERIFICATION.md`, and the tests `test_owner_verification.py`, `documentDisclosure`, `documentStatusDisplay`, `ocrNumericInconclusive`, `propertyManualDetails`.
**Different (26):** `.env.example`, `CHANGELOG.md`, `HANDOFF.md`, `work.md`, `backend/api/verification.py`, `backend/app.py`, `backend/records/ownership.py`, `docs/API.md`, `docs/COOKIES.md`, `docs/G6_PROGRESS_TO_DATE.md`, `docs/KNOWN_ISSUES.md`, `frontend/css/{browse,featured,property}.css`, `frontend/js/data/properties.js`, `frontend/js/domain/{documentVerification,extraction,propertyStatus}.js`, `frontend/js/features/{featured,home,property}.js`, `frontend/js/features/verifyDocument/views.js`, `frontend/js/ui/actions.js`, `frontend/privacy.html`, `tests/frontend/{pipeline,propertyDisplayStatus}.test.js`.

## Compatibility and conflicts
Because A descends from B (same parent state, verified by the zero-only-in-B result and by the git history kept during those sessions), **no conflict exists and none needed resolving.** No migration differs (migrations are among the 532 identical files; the schema was not changed by any G6 work). No dependency file differs. The G6 changes depend only on code already present in B.
**Merge strategy applied:** B + A's verified changes = A's tree (extracted as `merged_working_project/kpt`, committed locally as baseline `9240c7e`). No file was copied individually; no patch was applied twice.
**Intentionally not merged:** nothing. Excluded from the packaged archive by rule (as in A): `.git`, `tests/.results/`, caches, bytecode, `.local/*.sqlite3`.

## Verification of the merge
Baseline re-run in the merged tree before any new work: `npm test` 475/475; backend 388 run, 0 failures, 1 error (`pyotp` not installed); `test_ci_config` 6 OK; `test_owner_verification` 23 OK (counted, not assumed). See `FINAL_BASELINE_AUDIT.md`.
