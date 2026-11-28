"""scripts/verify_integrations.py must be HONEST: nothing configured is never a PASS, secrets never reach the output, a failing store is a FAIL, and
the header check really detects missing or misconfigured protections.

What these tests are and are not: they exercise the script's decisions. The Upstash cases use a LOCAL FAKE REST server (a mock of the documented pipeline
reply) and the header cases use the REAL application over a real socket; none of this is a live Upstash, Postgres, Gemini or Google verification.
Those need real credentials: run the script itself where they exist."""
import contextlib
import dataclasses
import importlib.util
import io
import json
import os
import sys
import threading
import unittest
import warnings
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("verify_integrations", ROOT / "scripts" / "verify_integrations.py")
vi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vi)

from werkzeug.serving import make_server  # noqa: E402

from backend.app import create_app  # noqa: E402
from backend.config import Settings  # noqa: E402

CLEAN_ENV = {k: "" for k in vi.SECRET_ENV}


def run(argv=(), env=None):
    buf = io.StringIO()
    with mock.patch.dict(os.environ, {**CLEAN_ENV, **(env or {})}), contextlib.redirect_stdout(buf):
        code = vi.run(list(argv))
    lines = buf.getvalue().splitlines()
    status = {ln[17:30].strip(): ln[1:15].strip() for ln in lines if ln.startswith("[")}   # name -> status
    return code, status, buf.getvalue()


@contextlib.contextmanager
def fake_upstash(counts):
    """A local stand-in for Upstash's /pipeline endpoint; `counts` is a generator of INCR results (a MOCK, see the module docstring)."""
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            n = next(counts)
            body = json.dumps([{"result": n}, {"result": 1}, {"result": 20}]).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def log_message(self, *a): pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{srv.server_port}"
    finally:
        srv.shutdown(); srv.server_close()


@contextlib.contextmanager
def real_app(**overrides):
    base = dict(gemini_api_key=None, google_client_id=None, local_db_path=":memory:", rate_limit_per_min=1000, login_rate_limit_per_min=1000)
    app = create_app(dataclasses.replace(Settings.from_env(), **{**base, **overrides}))
    srv = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{srv.server_port}"
    finally:
        srv.shutdown()


class NotConfiguredTests(unittest.TestCase):
    def test_an_empty_environment_is_never_reported_as_passing(self):
        code, status, out = run()
        self.assertEqual(status, {"postgres": "NOT CONFIGURED", "upstash": "NOT CONFIGURED", "gemini": "NOT CONFIGURED", "google-oauth": "NOT CONFIGURED", "headers": "NOT CONFIGURED"})
        self.assertEqual(code, 0)
        self.assertIn("0 passed, 0 failed, 5 not fully verified", out)

    def test_require_all_turns_anything_unverified_into_a_failing_exit_code(self):
        self.assertEqual(run(["--require-all"])[0], 1)


class SecretHygieneTests(unittest.TestCase):
    SECRETS = {"DATABASE_URL": "postgresql://dbuser:Sup3rSecretPw@db.example.com/kpt", "GEMINI_API_KEY": "AIzaSyFAKE-SECRET-KEY-1234567890",
               "UPSTASH_REDIS_REST_URL": "http://127.0.0.1:9", "UPSTASH_REDIS_REST_TOKEN": "tok-SECRET-value-abcdef", "GOOGLE_CLIENT_ID": "123456-secretid.apps.googleusercontent.com"}

    def test_no_secret_value_ever_appears_in_the_output(self):
        with mock.patch.dict(sys.modules, {"psycopg": None, "google": None, "google.oauth2": None, "google.oauth2.id_token": None}):
            code, status, out = run(env=self.SECRETS)
        for value in ("Sup3rSecretPw", "dbuser", "FAKE-SECRET-KEY", "SECRET-value-abcdef", "secretid"):
            self.assertNotIn(value, out)
        self.assertEqual(status["postgres"], "BLOCKED"); self.assertEqual(status["gemini"], "BLOCKED"); self.assertEqual(status["google-oauth"], "BLOCKED")
        self.assertEqual(status["upstash"], "FAIL")
        self.assertEqual(code, 1)

    def test_scrub_removes_configured_values_userinfo_and_key_value_pairs(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "AIzaTOPSECRET99"}):
            self.assertNotIn("TOPSECRET", vi.scrub("error calling with AIzaTOPSECRET99 now"))
        self.assertNotIn("pw123", vi.scrub("could not reach postgresql://admin:pw123@host/db"))
        self.assertNotIn("abc999", vi.scrub("GET /x?key=abc999&token=abc999"))
        self.assertLessEqual(len(vi.scrub("x" * 1000)), 160)


class IndividualCheckTests(unittest.TestCase):
    def test_postgres_rejects_a_non_postgres_url_and_reports_a_missing_driver(self):
        self.assertEqual(run(env={"DATABASE_URL": "mysql://u:p@h/db"})[1]["postgres"], "FAIL")
        with mock.patch.dict(sys.modules, {"psycopg": None}):
            self.assertEqual(run(env={"DATABASE_URL": "postgresql://u:p@h/db"})[1]["postgres"], "BLOCKED")

    def test_google_oauth_rejects_a_malformed_client_id_and_reports_a_missing_library(self):
        self.assertEqual(run(env={"GOOGLE_CLIENT_ID": "not-a-client-id"})[1]["google-oauth"], "FAIL")
        with mock.patch.dict(sys.modules, {"google": None, "google.oauth2": None, "google.oauth2.id_token": None}):
            self.assertEqual(run(env={"GOOGLE_CLIENT_ID": "1234-abc.apps.googleusercontent.com"})[1]["google-oauth"], "BLOCKED")

    def test_gemini_with_a_key_but_no_library_is_blocked_not_passing(self):
        with mock.patch.dict(sys.modules, {"google": None, "google.genai": None}):
            self.assertEqual(run(env={"GEMINI_API_KEY": "AIzaSomething12345"})[1]["gemini"], "BLOCKED")

    def test_upstash_passes_only_when_the_store_counts_1_2_3_and_never_when_it_is_unreachable(self):
        with fake_upstash(iter([1, 2, 3])) as url:
            self.assertEqual(run(env={"UPSTASH_REDIS_REST_URL": url, "UPSTASH_REDIS_REST_TOKEN": "t"})[1]["upstash"], "PASS")
        with fake_upstash(iter([1, 1, 1])) as url:   # a store that does not accumulate cannot rate-limit
            self.assertEqual(run(env={"UPSTASH_REDIS_REST_URL": url, "UPSTASH_REDIS_REST_TOKEN": "t"})[1]["upstash"], "FAIL")
        self.assertEqual(run(env={"UPSTASH_REDIS_REST_URL": "http://127.0.0.1:9", "UPSTASH_REDIS_REST_TOKEN": "t"})[1]["upstash"], "FAIL")
        self.assertEqual(run(env={"UPSTASH_REDIS_REST_URL": "http://example.com", "UPSTASH_REDIS_REST_TOKEN": "t"})[1]["upstash"], "FAIL", "plain http to a remote host is refused")


class HeaderCheckTests(unittest.TestCase):
    def test_the_real_app_passes_over_http(self):
        with real_app() as url:
            code, status, out = run(["--base-url", url])
        self.assertEqual(status["headers"], "PASS", out)
        self.assertIn("5 routes", out)

    def test_the_real_app_behind_one_trusted_proxy_passes_over_simulated_https(self):
        with real_app(trusted_proxy_hops=1, cookie_secure=True) as url:
            code, status, out = run(["--base-url", url, "--header", "X-Forwarded-Proto: https"])
        self.assertEqual(status["headers"], "PASS", out)
        self.assertIn("https", out)

    def test_an_https_deployment_whose_cookies_are_not_marked_secure_is_caught(self):
        """The misconfiguration that matters: served over https (simulated by the proxy header) but COOKIE_SECURE is off, so the CSRF cookie lacks Secure."""
        with real_app(trusted_proxy_hops=1, cookie_secure=False) as url:
            code, status, out = run(["--base-url", url, "--header", "X-Forwarded-Proto: https"])
        self.assertEqual(status["headers"], "FAIL")
        self.assertIn("lacks Secure", out)
        self.assertEqual(code, 1)

    def test_missing_and_unsafe_headers_are_each_reported(self):
        class Bare(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'")
                self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"ok")
            def log_message(self, *a): pass
        srv = HTTPServer(("127.0.0.1", 0), Bare)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            code, status, out = run(["--base-url", f"http://127.0.0.1:{srv.server_port}"])
        finally:
            srv.shutdown(); srv.server_close()
        self.assertEqual(status["headers"], "FAIL")
        for problem in ("unsafe-inline", "X-Content-Type-Options", "Referrer-Policy", "clickjacking", "cacheable"):
            self.assertIn(problem, out)

    def test_an_unreachable_site_is_a_failure_not_a_pass(self):
        self.assertEqual(run(["--base-url", "http://127.0.0.1:9"])[1]["headers"], "FAIL")


if __name__ == "__main__":
    unittest.main()
