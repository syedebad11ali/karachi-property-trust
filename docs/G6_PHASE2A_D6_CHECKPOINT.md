# G6.2a D6 - owner-name verification and rate limiting (checkpoint, 2026-11-01)

## Problems found in the real code
* `verify_limiter` used the default shared store, which **fails open** if Upstash is unreachable, and was keyed on **client IP only** (one user can rotate IPs; a whole NAT shares 10 requests a minute).
* `_TITLES` stripped `syed`/`sayyid` **anywhere** in the name, so `Ali Raza` compared equal to `Syed Ali Raza`; `[^a-z\s]` deleted every non-ASCII letter and digit (`José` -> `jos`, `Ahmed2` -> `ahmed`).
* Matching was exact-only, so a near variant (`Mohammad`/`Muhammad`) was reported as a proven `mismatch`.
* A property id with conflicting owners silently kept the last one.
Dataset check (counts only): 16,000-row owner data has no digits, no non-ASCII letters, no title tokens and no duplicate property ids, so the stricter rules change no existing owner's result.

## Changes
`backend/records/ownership.py`: Unicode-aware normalisation (accents and full-width folded; any script kept); **leading** Mr/Mrs/Ms/Miss/Dr only; `syed`/`sayyid` kept; a digit makes a name unusable; ambiguous ids are never guessed. Verdicts: `match` (identical after normalisation), `unable_to_verify` (unknown/ambiguous property, unusable or <3-letter name, **near variant**: same parts reordered; one name containing all parts of the other (2+ parts); one part of 5+ letters a single letter off), `mismatch` (clearly different).
`backend/app.py`, `backend/api/verification.py`: three limiters on **fail-closed** shared stores (a store failure refuses attempts, never allows unlimited ones): per user (`VERIFY_RATE_LIMIT_PER_MIN`, default 10), per client IP at 5x that (so shared networks are not locked out), per user+property 6 per 10 minutes (stops guessing one property's owner). Keys come from the session user and `request.remote_addr`; `X-Forwarded-For` counts only via `TRUSTED_PROXY_HOPS` (existing `ProxyFix`). Same safe 429 body and `Retry-After` as elsewhere. `.env.example` and `docs/API.md` updated. No change to authentication, CSRF, the response shape (`result`, `indicative`, `note`), migrations or the dataset.

## Tests (`tests/backend/test_owner_verification.py`, 23; synthetic names only)
Normalisation, verdicts, ambiguity, real dataset loads and self-matches, response and audit log carry no name or IP, per-user/IP/property limits and boundaries, forged `X-Forwarded-For` ignored without a trusted proxy and honoured with one, 429 body safe, fail-closed wiring and a failing store refusing attempts, auth/CSRF/Origin unchanged. Red first: 12 of 23 failing. 14 mutations caught (syed stripped, titles anywhere, digits stripped, near->mismatch, near->match, last-owner-wins, ASCII-only, fail-open store, IP-only key, caps removed or loosened, unnormalised property key, forwarded header always trusted). Full backend suite: 388 run (365 + 23), 0 failures, 1 pre-existing environment error (`pyotp`).

## Limits and trade-offs (decisions for the owner)
* **Near-variant tier is a small oracle:** `unable_to_verify` tells a prober their guess is close. It is bounded by the three limits and by login, but it is more information than match/mismatch. Reverting a near variant to `mismatch` is a one-line change in `compare`.
* **Fail-closed means an Upstash outage refuses owner checks** (429 with the generic "Too many requests" text). Without Upstash configured the limits are per server process (weaker on serverless).
* The per-property cap and IP factor are code constants, not environment variables.
* A real Upstash/Redis was not available: store failure was tested with an unreachable loopback address and an injected failing store, not against a live Redis.
* `test_admin_totp` cannot run here (`pyotp` missing).
