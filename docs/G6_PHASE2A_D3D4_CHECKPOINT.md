# G6.2a D3 + D4 - OCR comparison correctness (checkpoint, 2026-11-01)

## Problem (reproduced before changing anything)
Under OCR, a property with an approved area of 500 verified against a document reading `480`, `48` or `4` Sq. Yards (a lost digit); a one-character OCR misread in a survey number or address, and a document whose name/CNIC/plot were each slightly misread, gave `not_verified` ("proven mismatch") instead of `unable_to_verify`. An OCR-confusable plot on a document type that does not require a plot was silently ignored.

## Root cause
`compareToProperty` accepted any approved area `<=` the property size (right for an exact PDF text layer, wrong for OCR); survey, address and area had no OCR-uncertain tier (only name, CNIC and plot did); `crossCheckDescriptors` only acted on `mismatch`, never on `uncertain`; and `verifyAgainstRecords` called any no-match "no record matches".
Also found: `confusableBoundary` keys the record lower-case and the document upper-case, and `confusionKey` maps only upper-case S/B/Z/D/G, so two values differing in case could never be "confusable". It is not changed (it would alter name and plot behaviour); a case-insensitive key (`confusionKeyCI`) is used only by the new survey and address rules.

## Rules now (`frontend/js/domain/extraction.js`; no new status; no arbitrary tolerance)
* **Area, OCR lane:** equal after exact unit conversion = match; smaller = `uncertain` (may be a dropped digit); larger = proven mismatch. Unknown unit, no unit, split or garbled number = not comparable = `unable_to_verify`. **Text lane unchanged:** up to the property size is consistent (a product decision, see REMAINING).
* **Survey, OCR lane:** equal after folding confusable characters, or a fragment of 4+ characters = `uncertain`; anything else = mismatch. Text lane: any difference = mismatch.
* **Address, OCR lane:** confusable-equal/contained, or exactly one letter off = `uncertain`; **a one-character difference that involves a digit (house/block number) is a mismatch**.
* **Descriptors a document type does not require** (plot, survey, address): an OCR-uncertain one now adds doubt instead of being ignored.
* **No record matches:** under OCR, if the document is very close to a record (OCR-confusable CNIC or a name within one character) the result is `unable_to_verify`; otherwise still `not_verified`. Reasons never contain record values.
* `documentVerification.js`: the OCR limitation text states these rules accurately; the near-miss result carries its own limitation text.

## Cost, stated plainly
A photographed document whose approved area is below the record's can no longer be confirmed from the photo. The pinned manifest baseline moved: OCR lane (anchored) 18/29 -> 17/29 and (application path) 17/29 -> 16/29 (`building_approval_matching`: verified -> unable_to_verify). PDF lane 28/28 unchanged; **false verified results: 0** before and after. `pipeline.test.js` records the new pins with the reason.

## Tests
`tests/frontend/ocrNumericInconclusive.test.js` (17): exact and formatted 500 (decimals, `sq yds`, 4500 Sq. Ft.), 480/48/4/499.99/0 under OCR, text-lane rule, larger/contradictory/unit-converted mismatches, unknown units, split or garbled numbers, missing area, survey, address, descriptors, no-record near miss, contradictions not softened, no record value in reasons, UI integration (result screen and history never show Verified), result contract. Red first on a clean clone of the unfixed code: 7 of 17 failing. 12 mutations (area counted as match again, tolerance 10%, unknown unit compared, each tier removed or over-widened, near-record always true or applied to the text lane ...) all caught. `npm test` 475/475 includes D2 and D7.

## Limits
Transposed letters in a name/address are not "close"; survey fragments under 4 characters are mismatches; `confusionKey` lacks lower-case letter mappings (unchanged); live OCR was not exercised (fixture text with hand-made errors only); a document `verified` is still only as good as the records (demo data).
