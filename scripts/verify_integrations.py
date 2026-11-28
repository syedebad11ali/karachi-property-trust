"""Live integration readiness check. Run it where the real services and credentials exist; it changes nothing permanently.

    python scripts/verify_integrations.py                       # checks every integration that is configured
    python scripts/verify_integrations.py --require-all         # exit 1 unless every integration is configured AND passes
    python scripts/verify_integrations.py --base-url https://your-site --header "X-Forwarded-Proto: https"

Statuses: PASS (a real call succeeded) | FAIL (a real call failed) | NOT CONFIGURED (no credentials/URL in the environment) | BLOCKED (a required
library is missing) | PARTIAL (what can be automated passed; a person must finish it). A missing credential is never reported as PASS.

What each check does (all non-destructive):
  postgres      connects with DATABASE_URL (psycopg), runs SELECT 1 and READS schema_migrations; never migrates or writes.
  upstash       three INCR hits on a unique temporary key with a 20 s expiry, expecting counts 1, 2, 3 (the shared limiter store, fail-closed mode).
  gemini        one tiny generate_content request with the configured model(s); reports which model answered and the latency, never the key.
  google-oauth  checks GOOGLE_CLIENT_ID shape, that google-auth is installed and that Google's public signing keys can be fetched; the actual
                sign-in needs a person and a Google account (PARTIAL at best).
  headers       with --base-url: fetches pages and an API route and checks the security headers and cookie flags (HSTS and Secure only when https).
Secrets are never printed: every message is passed through a scrubber that removes the configured secret values."""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SECRET_ENV = ("DATABASE_URL", "UPSTASH_REDIS_REST_TOKEN", "UPSTASH_REDIS_REST_URL", "GEMINI_API_KEY", "OPENAI_API_KEY", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")
GOOGLE_CERTS = "https://www.googleapis.com/oauth2/v3/certs"


def scrub(text: str, limit: int = 160) -> str:
    """Remove every configured secret value (and URL userinfo) from a message, then shorten it to ``limit`` characters."""
    out = str(text)
    for name in SECRET_ENV:
        value = os.getenv(name)
        if value and len(value) >= 4:
            out = out.replace(value, "[hidden]")
    out = re.sub(r"(?i)(://)[^/\s:@]+:[^/\s@]+@", r"\1[hidden]@", out)
    out = re.sub(r"(?i)(key|token|secret|password)=([^&\s]+)", r"\1=[hidden]", out)
    return out[:limit]


def result(name: str, status: str, detail: str, limit: int = 160) -> dict:
    return {"name": name, "status": status, "detail": scrub(detail, limit)}


def check_postgres() -> dict:
    url = os.getenv("DATABASE_URL")
    if not url:
        return result("postgres", "NOT CONFIGURED", "DATABASE_URL is not set (the local SQLite file is used)")
    if not url.lower().startswith(("postgres://", "postgresql://")):
        return result("postgres", "FAIL", "DATABASE_URL is not a postgresql:// URL")
    try:
        import psycopg  # noqa: F401
    except ImportError:
        return result("postgres", "BLOCKED", "the psycopg driver is not installed (pip install 'psycopg[binary]')")
    try:
        from backend.db.connection import MIGRATIONS_DIR, PostgresDatabase
        db = PostgresDatabase(url)
        assert db.one("SELECT 1 AS ok")["ok"] == 1
        wanted = sorted(p.stem for p in MIGRATIONS_DIR.glob("*.sql"))
        try:
            applied = sorted(r["version"] for r in db.all("SELECT version FROM schema_migrations"))
        except Exception:  # noqa: BLE001 - the table does not exist yet
            return result("postgres", "PARTIAL", f"connected (SELECT 1 works) but schema_migrations is missing: run the app once to migrate; {len(wanted)} migrations expected")
        missing = [m for m in wanted if m not in applied]
        return result("postgres", "PASS" if not missing else "PARTIAL", f"connected; {len(applied)} of {len(wanted)} migrations applied" + (f"; missing {', '.join(missing)}" if missing else ""))
    except Exception as exc:  # noqa: BLE001
        return result("postgres", "FAIL", f"{type(exc).__name__}: {exc}")


def check_upstash() -> dict:
    url, token = os.getenv("UPSTASH_REDIS_REST_URL"), os.getenv("UPSTASH_REDIS_REST_TOKEN")
    if not (url and token):
        return result("upstash", "NOT CONFIGURED", "UPSTASH_REDIS_REST_URL / UPSTASH_REDIS_REST_TOKEN are not set (limits are per server process)")
    try:
        from backend.security.ratelimit_store import UpstashStore
        store = UpstashStore(url, token, fail_closed=True, timeout_s=5.0)
        key = f"kpt-integration-check:{secrets.token_hex(8)}"
        counts = [store.hit(key, 20)[0] for _ in range(3)]
        if counts != [1, 2, 3]:
            return result("upstash", "FAIL", f"expected counts [1, 2, 3], got {counts} (a count of 1000000000 means the store was unreachable or refused the token)")
        return result("upstash", "PASS", "three increments counted 1, 2, 3 on a temporary key that expires in 20 s")
    except Exception as exc:  # noqa: BLE001
        return result("upstash", "FAIL", f"{type(exc).__name__}: {exc}")


def check_gemini() -> dict:
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        return result("gemini", "NOT CONFIGURED", "GEMINI_API_KEY is not set (the assistant uses its offline engine)")
    try:
        from google import genai
    except ImportError:
        return result("gemini", "BLOCKED", "the google-genai library is not installed (pip install 'google-genai')")
    from backend.config import Settings
    errors = []
    try:
        client = genai.Client(api_key=key)
        for model in Settings.from_env().gemini_models:
            started = time.time()
            try:
                reply = client.models.generate_content(model=model, contents="Reply with the single word: ok")
                if (getattr(reply, "text", "") or "").strip():
                    return result("gemini", "PASS", f"model {model} answered in {time.time() - started:.1f} s")
                errors.append(f"{model}: empty reply")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{model}: {type(exc).__name__}")
        return result("gemini", "FAIL", "no configured model answered (" + "; ".join(errors) + ")")
    except Exception as exc:  # noqa: BLE001
        return result("gemini", "FAIL", f"{type(exc).__name__}: {exc}")


def check_google_oauth() -> dict:
    client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    if not client_id:
        return result("google-oauth", "NOT CONFIGURED", "GOOGLE_CLIENT_ID is not set (Google sign-in is disabled)")
    if not re.fullmatch(r"\d+-[a-z0-9]+\.apps\.googleusercontent\.com", client_id):
        return result("google-oauth", "FAIL", "GOOGLE_CLIENT_ID does not look like a Google OAuth web client id")
    try:
        import google.oauth2.id_token  # noqa: F401
    except ImportError:
        return result("google-oauth", "BLOCKED", "the google-auth library is not installed (pip install google-auth)")
    try:
        with urllib.request.urlopen(GOOGLE_CERTS, timeout=8) as resp:  # noqa: S310  # nosec B310 - fixed https URL
            keys = json.loads(resp.read()).get("keys", [])
        if not keys:
            return result("google-oauth", "FAIL", "Google's signing-key endpoint returned no keys")
        return result("google-oauth", "PARTIAL", f"client id well formed, google-auth installed, {len(keys)} Google signing keys fetched; a real sign-in must still be tested by a person")
    except Exception as exc:  # noqa: BLE001
        return result("google-oauth", "FAIL", f"could not fetch Google's signing keys: {type(exc).__name__}")


def _fetch(url: str, headers: dict):
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310  # nosec B310 - the operator supplies the URL
            return resp.status, resp.headers
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers


def check_headers(base_url: str | None, extra_headers: dict | None = None) -> dict:
    if not base_url:
        return result("headers", "NOT CONFIGURED", "no --base-url given (run it against the deployed site to check the real proxy)")
    base = base_url.rstrip("/")
    https = base.startswith("https://") or (extra_headers or {}).get("X-Forwarded-Proto", "").lower() == "https"
    problems = []
    for path, api in (("/login", False), ("/about-us", False), ("/privacy", False), ("/api/v1/health", True), ("/api/v1/auth/csrf", True)):   # the last one sets the CSRF cookie
        try:
            status, h = _fetch(base + path, extra_headers or {})
        except Exception as exc:  # noqa: BLE001
            return result("headers", "FAIL", f"{path}: {type(exc).__name__}")
        if status != 200:
            problems.append(f"{path} answered {status}")
            continue
        csp = h.get("Content-Security-Policy", "")
        if not csp:
            problems.append(f"{path}: no Content-Security-Policy")
        else:
            script = re.search(r"script-src([^;]*)", csp)
            if script and "'unsafe-inline'" in script.group(1):
                problems.append(f"{path}: script-src allows 'unsafe-inline'")
        if h.get("X-Content-Type-Options", "").lower() != "nosniff":
            problems.append(f"{path}: X-Content-Type-Options is not nosniff")
        if not h.get("Referrer-Policy"):
            problems.append(f"{path}: no Referrer-Policy")
        if not (h.get("X-Frame-Options") or "frame-ancestors" in csp):
            problems.append(f"{path}: no clickjacking protection")
        if https and not h.get("Strict-Transport-Security"):
            problems.append(f"{path}: no Strict-Transport-Security over https")
        if api and "no-store" not in (h.get("Cache-Control") or ""):
            problems.append(f"{path}: API response is cacheable")
        for cookie in h.get_all("Set-Cookie") or []:
            name = cookie.split("=", 1)[0]
            if https and "secure" not in cookie.lower():
                problems.append(f"{path}: cookie {name} lacks Secure")
            if "samesite" not in cookie.lower():
                problems.append(f"{path}: cookie {name} lacks SameSite")
    return result("headers", "FAIL" if problems else "PASS", "; ".join(problems) if problems else f"security headers and cookie flags correct on 5 routes ({'https' if https else 'http'}; HSTS/Secure checked only for https)", limit=900)


def run(argv=None, out=print) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--require-all", action="store_true", help="exit 1 unless every integration is configured and passes")
    ap.add_argument("--base-url", help="deployed site URL for the header check")
    ap.add_argument("--header", action="append", default=[], help='extra request header, e.g. "X-Forwarded-Proto: https" (simulates a proxy)')
    args = ap.parse_args(argv)
    headers = dict(h.split(":", 1) for h in args.header if ":" in h)
    headers = {k.strip(): v.strip() for k, v in headers.items()}
    results = [check_postgres(), check_upstash(), check_gemini(), check_google_oauth(), check_headers(args.base_url, headers)]
    for r in results:
        out(f"[{r['status']:14s}] {r['name']:13s} {r['detail']}")
    failed = [r for r in results if r["status"] == "FAIL"]
    incomplete = [r for r in results if r["status"] in ("NOT CONFIGURED", "BLOCKED", "PARTIAL")]
    out(f"{sum(r['status'] == 'PASS' for r in results)} passed, {len(failed)} failed, {len(incomplete)} not fully verified")
    return 1 if failed or (args.require_all and incomplete) else 0


if __name__ == "__main__":
    sys.exit(run())
