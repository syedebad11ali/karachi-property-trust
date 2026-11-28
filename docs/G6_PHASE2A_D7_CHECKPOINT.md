# G6.2a D7 - the misleading "Save Details" button (checkpoint, 2026-11-01)

Scope: audit defect D7 only. D3, D4 and D6 were not touched; D2 was preserved.

## Source state (read first)
Built on the D2-completed working tree (`g6-phase2a-d2.patch` over the integrated G6 archive, SHA-256 `e4848ea5f7ebed5f52cb1e908709ceba7f63b7667f6eee4f4acdfb02581453e3`). GitHub `main` (`43b8816`) was **not** reachable (no network; the archive has no `.git`), so this was not compared with `main`. The throwaway local git repository exists only to take diffs.

## Original problem
On the property verification page the Documents category held a form ("Enter property & owner details": Owner CNIC, Plot / Survey Number, Owner Name) ending in **Save Details** and a green **"✓ Saved"** that appeared for 2.2 seconds.

## Root cause
`saveManualInfo(id)` read none of the three inputs and made no request and no storage write; it only showed the hidden message element. Nothing in the application consumes those three values either. A user could type a private CNIC and be told it was saved when it was not.

## Inspection findings
1. **Where values are read:** nowhere. 2. **Existing persistence:** none suitable. `POST /verification/check` is login-required but only compares a claimed owner name and stores nothing; the tables (`users`, `sessions`, `user_prefs`, `listings`, `messages`, ...) hold no CNIC / plot / owner details, and no endpoint accepts them. Browser storage is used by other features but not for this data, and storing a CNIC there would be readable by anyone using the same browser profile. 3. **One-time or reuse:** no consumer exists, so neither. 4. **Cross-account exposure:** none today (nothing was stored); a new store would have created it. 5. **Guests:** the router refuses the `verify` view to guests and signed-out visitors (`GUEST_BLOCKED_VIEWS`; they get the login dialog), so the form is not reachable to them (confirmed in a real browser).

## Decision: do not persist
No new table, endpoint or storage was added and the button was not kept. Persisting a CNIC would need a design decision about retention, ownership and sensitivity that nobody has made, and no feature would use the stored value.

## What changed
| File | Change |
|---|---|
| `frontend/js/features/property.js` | Form re-titled "Notes to compare with your document" with a visible note: *Nothing typed here is saved, sent or checked. It stays on this page only and is gone when you leave or reload it.* **Save Details**, the "✓ Saved" element and `saveManualInfo` are removed. New `clearManualInfo(id)` (a real action: empties the three inputs). The three inputs and labels are kept (`autocomplete="off"`, CNIC `inputmode="numeric"`, synthetic placeholder); **Owner Name is no longer pre-filled** with the listing's owner; the plot keeps its public listing value. Under the form, next to the existing "Open document check" button, a short explanation and an **Open owner-name check** button (existing Owner Verification view, which has its own account-gated server-side check). The verification-page header and the report row show the owner only for an account session; otherwise "Listed by: <seller type>" (defence in depth: the router already blocks guests from both views). |
| `frontend/js/ui/actions.js` | `saveManualInfo` replaced by `clearManualInfo` in the action table (a stale `saveManualInfo(...)` attribute is ignored by the dispatcher). |
| `frontend/css/property.css` | Removed the unused `.saved-msg` rule. |

Not changed: D2 status/badge code, OCR/extraction, comparison rules, authentication, database, migrations, Neon, Google sign-in, chatbot, secrets, main.js.

## Tests
New `tests/frontend/propertyManualDetails.test.js` (21 tests): no Save Details / "Saved" / save action; honest note on all 8 properties and no success wording; a stale `saveManualInfo` attribute does nothing; inputs and labels preserved, plot kept, owner and CNIC empty; owner never pre-filled for signed-out, guest, user or admin; owner hidden from the verification page and report for signed-out and guest sessions, shown to user and admin; typing the three fields then **Clear fields** empties exactly that property's inputs and tolerates missing or empty inputs; with sensitive values typed and every control used, **zero** storage writes, requests or beacons for all four session kinds; source scan (no storage, network or cookie API in `property.js`); both existing check buttons present; no inline handler or style; the G6.2a-1 honest-upload wording still present. "Successful save" and "failed save" cases do not exist because there is no save; they are covered by proving nothing can be saved, sent or claimed.
Run red first against the unfixed code (11 of 17 failing; the 6 passing confirmed the old code never wrote anywhere, it only claimed to). Ten re-introduced defects (Save button back, owner pre-fill, header/report owner for guests, Clear does nothing, Clear wipes another property, hidden `localStorage` write of the CNIC, hidden request, note removed, inline style) were each caught (1-7 failing tests each).

## Results actually executed
| Check | Result |
|---|---|
| `propertyManualDetails.test.js` | 21/21 |
| `npm test` | **455 run, 455 pass, 0 fail, 0 skipped** (D2 baseline 434, +21) |
| D2 tests (`propertyDisplayStatus`, `documentStatusDisplay`) | pass inside the full run, unchanged |
| `python -m unittest tests.backend.test_ci_config` | Ran 6, OK |
| `csp_test.py` | 46 PASS, 0 FAIL |
| `a11y_basics_test.py` | 13 PASS, 0 FAIL |
| `guest_owner_privacy_test.py` | 22/22 |
| `camera_upload_test.py` | OK |
| throwaway real-Chromium probe (not committed) | guest: Verify refused, login dialog shown, form not rendered. Registered user: no Save Details; owner field empty; note shown; typing 3 fields then Clear fields leaves storage and cookies unchanged, makes no request, empties all three; no "✓ Saved"; both check buttons present; no page errors. |

**Not run:** the full backend suite, the other browser tests, `manifest-report.mjs`, live OCR/PDF. No claim is made about them.

## Remaining limitations
1. The form is an on-page notepad: its values feed nothing. Whether a real "compare my document with this property" feature should exist (and where such data could be held) is an unmade product and privacy decision.
2. Re-rendering the page (for example a session answer arriving) would clear typed notes; the form does not preserve them by design.
3. For an account whose session answers after the verification page or report first rendered, the owner appears only after the next render (it fails closed to "Listed by"); `main.js` only re-renders the detail page.
4. `properties.js` is still public, so hiding owner values anywhere in the UI is display-only (G6.2a-3).
5. The category's static demo notes (for example "uploaded and internally consistent") are still demonstration strings (D2 limitation).
6. Source state is the integrated archive plus D2, not `main`.
