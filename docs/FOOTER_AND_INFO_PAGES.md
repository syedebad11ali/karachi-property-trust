# Global footer and information pages

## What exists
| Route | File | Purpose |
|---|---|---|
| `/about-us` | `frontend/about-us.html` | what KPT is, creators (mirrors the app header), owner-approved developer profile, project and technology, contact |
| `/about-app` | `about-app.html` | plain-language guide, feature status, document checking, price estimates, assistant, reporting, technology, limits, **four flowcharts** |
| `/security` | `security.html` | implemented protections and what has not been verified (draft for review) |
| `/privacy` | `privacy.html` (existing) | cookie controls and table, device storage, **new data-handling policy section** (draft for review) |
| `/cookies` | `cookies.html` | the complete cookie table (identical to `/privacy` and `COOKIES.md`, tested) |
| `/terms` | `terms.html` | draft terms (draft for review) |
| `/help`, `/faq` | `help.html`, `faq.html` | usage help, 12 FAQ answers (native `<details>`, no JavaScript) |
| `/contact` | `contact.html` | owner-approved contact routes only; no contact form |
`/api/v1/site/info` (`backend/api/site.py`, `backend/site_info.py`) returns the approved details. Routes are registered from `INFO_PAGES` in `backend/web.py` (with `.html` aliases and sitemap entries); each page is in the strict-CSP list in `backend/security/headers.py`.

## The footer
One definition: `frontend/js/features/siteFooter.js`, styled by `css/footer.css`, mounted into `<footer id="site-footer">` by the app shell (`main.js`), the public pages (`js/info-page.js`), `privacy.html` and `404.html`. It is deliberately **not** on the sign-in, developer-login or admin screens. Four columns (identity, Explore, About KPT, Security & help), a bottom row with the current year (an integer, the only dynamic value), legal links, the demonstration note and the property disclaimer. Links point only at things that exist: there is no "Price Estimation" page (estimates come from the assistant) and no "Report a Scam" link (that list in the app is informational). A GitHub link appears only if `KPT_GITHUB_URL` is a valid https URL.

## Contact and developer details (nothing invented)
Set these environment variables with details you approve (blank = not published): `CONTACT_EMAIL`, `KPT_SUPPORT_EMAIL`, `KPT_CONTACT_NAME`, `KPT_DEVELOPER_NAME`, `KPT_DEVELOPER_ROLE`, `KPT_DEVELOPER_BIO`, `KPT_DEVELOPER_EMAIL`, `KPT_DEVELOPER_PROFILE_URL`, `KPT_GITHUB_URL`. The server validates them (plain email addresses, https URLs without credentials, control characters removed, length limits); invalid values are dropped, never published. The pages build links only from validated values and write text with `textContent`. With nothing configured the pages say so.

## Flowcharts
Hand-built SVG in `about-app.html` (generated once; the SVG is the source), styled by classes in `css/info.css`, each with `role="img"`, a title and description, a caption, a keyboard-focusable scroll box on narrow screens and a written explanation. Tests check that every box is inside the canvas, no boxes overlap, every arrow stays on the canvas and every label fits its box, and that the content matches the code: the document flow uses the three existing outcomes; the moderation flow says reports change no account automatically; the general flow shows the account requirements the router enforces; the architecture shows only components that exist (Gemini and Redis are marked external).

## Review needed before public release
The text of `/privacy`, `/terms`, `/security`, `/cookies` and the About pages is a draft written from how the application behaves today; it needs owner and legal review. Governing law and the operating entity are unconfirmed.
