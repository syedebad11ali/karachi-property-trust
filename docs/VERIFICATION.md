# How verification works in KPT

Kept in sync with the code. Everything here is **indicative**: a comparison with the records available in this application, not an official land-registry, bank or court authentication, and not proof of ownership.

## 1. Property status badges (`frontend/js/domain/propertyStatus.js`)
Each demo property carries five checks. Its displayed status is derived from them, in one place, and shown everywhere (home card, featured carousel, detail, lists, report):
`issue` if any check is `issue`; else `review` if any is `review`; else `verified` only if **every** check is exactly `verified`; else `unchecked` ("Not Checked"). A missing, misspelled, wrong-case or unknown value counts as `unchecked`, never as verified. The statuses and notes in `data/properties.js` are static demonstration values.

## 2. Document check (`domain/extraction.js`, `domain/documentVerification.js`)
Files are read **in the browser** (OCR for photos, PDF text for PDFs); nothing is uploaded. The check needs a signed-in account (guests get the login dialog). Results use four statuses plus an OCR-failure screen: `verified`, `not_verified` (a *proven* contradiction), `unable_to_verify` (missing, unreadable, truncated, ambiguous or insufficient evidence), `suspicious`; `ocr_failed` has its own screen.

Two input lanes: **OCR** (a character can be misread or dropped) and **text layer** (exact).
* Name, CNIC, plot: an OCR-confusable difference is `unable_to_verify` (it was already so).
* **Approved area (D3):** in the text lane an approved area up to the property size is consistent (a documented product decision, see KNOWN_ISSUES). Under OCR only an **equal** area (exact unit conversion, no tolerance) confirms; a **smaller** one may be a dropped digit (480, 48, 4) and is `unable_to_verify`; a **larger** one is a proven mismatch; an unknown unit or a split/garbled number is never compared.
* **Survey number and address (D4):** under OCR a difference that only involves OCR-confusable characters (a survey also when it is a 4+ character fragment) is `unable_to_verify`; an address may also be one letter off. A different number, or any digit difference in an address, is a proven mismatch. In the text lane any difference is a mismatch.
* An OCR-uncertain plot, survey or address on a document type that does not require it is reported as doubt, not ignored.
* A document that matches no record exactly but is very close to one (OCR-confusable CNIC, or a name within one character) is `unable_to_verify` under OCR; otherwise "no record matches" is `not_verified`.
* Missing required fields are never a mismatch. A document is verified only when every required field is present and consistent.
Results show their limitations; the UI never shows Verified unless the status is `verified`.

## 3. Owner-name check (`POST /verification/check`)
Server-side, login-required, CSRF-protected. See `docs/API.md` for the verdicts and the three fail-closed rate limits. The typed name is not stored or logged; answers never contain a name.

## 4. Manual property notes (G6.2a D7)
An on-page notepad. Nothing typed is saved, sent or checked; it is gone when the page is left or reloaded. It points to the checks above.

## 5. What is not verified
Live OCR and PDF reading (the libraries are not vendored), real phone cameras, and the demonstration data's relation to any real property.
