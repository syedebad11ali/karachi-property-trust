"""G6.2a D6: owner-name comparison rules and the rate limits on POST /api/v1/verification/check.

Name rules (synthetic names, temporary CSV; the private dataset is not used):
  match            identical after harmless normalisation (case, spacing, punctuation, accents, LEADING honorifics Mr/Mrs/Ms/Miss/Dr)
  unable_to_verify not enough evidence either way: unknown or ambiguous property, unusable name, or a NEAR variant (a name part missing,
                   the parts in another order, or one part one letter off) - never a proven mismatch, never a match
  mismatch         a clearly different name
Limits: per user, per IP (higher cap so a shared network is not locked out) and per user+property, all on the shared store in FAIL-CLOSED mode.
No test prints or asserts a real owner name."""
import csv
import dataclasses
import tempfile
import unittest
import uuid
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

from backend.app import create_app  # noqa: E402
from backend.config import Settings  # noqa: E402
from backend.records.ownership import OwnershipIndex, normalise_name  # noqa: E402
from backend.security.ratelimit_store import MemoryStore, UpstashStore  # noqa: E402
from backend.services.verification_service import VerificationService  # noqa: E402
from tests.backend.test_auth import ADMIN_PW, BASE, Client  # noqa: E402


def make_index(rows):
    d = Path(tempfile.mkdtemp())
    with open(d / "owners.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Owner ID", "Owner Name", "Property ID"])
        for i, (pid, owner) in enumerate(rows):
            w.writerow([f"O{i}", owner, pid])
    return d, OwnershipIndex(d)


ROWS = [("T-1", "Syed Ali Raza"), ("T-2", "Muhammad Usman"), ("T-3", "Sara Khan"), ("T-4", "Ahmed Raza"),
        ("T-5", "Owner One"), ("T-5", "Owner Two"),            # the same property id with two different owners: ambiguous
        ("T-6", "Zara Noor"), ("T-6", "ZARA   noor"),          # the same owner twice: not ambiguous
        ("T-7", "Mr. Bilal Hassan"), ("T-8", "Josè Núñez")]


class NormaliseNameTests(unittest.TestCase):
    def test_only_leading_honorifics_are_removed(self):
        self.assertEqual(normalise_name("Mr. Ahmed Raza"), "ahmed raza")
        self.assertEqual(normalise_name("  DR   ahmed   raza "), "ahmed raza")
        self.assertEqual(normalise_name("Mr Mrs Ahmed Raza"), "ahmed raza")
        self.assertEqual(normalise_name("Ahmed Dr Raza"), "ahmed dr raza", "a title in the middle is part of the name")
        self.assertEqual(normalise_name("Ahmed Raza Miss"), "ahmed raza miss")
        self.assertEqual(normalise_name("Miss"), "miss", "a lone word is not stripped to nothing")

    def test_syed_and_sayyid_are_name_components_not_honorifics(self):
        self.assertEqual(normalise_name("Syed Ali Raza"), "syed ali raza")
        self.assertEqual(normalise_name("Sayyid Ali"), "sayyid ali")
        self.assertNotEqual(normalise_name("Syed Ali Raza"), normalise_name("Ali Raza"))

    def test_formatting_accents_and_scripts(self):
        self.assertEqual(normalise_name("Ahmed-Raza"), "ahmed raza")
        self.assertEqual(normalise_name("O'Neil"), "o neil")
        self.assertEqual(normalise_name("José Núñez"), "jose nunez")
        self.assertEqual(normalise_name("ＡＨＭＥＤ  Raza"), "ahmed raza", "full-width letters")
        self.assertTrue(normalise_name("احمد رضا"), "a name in Urdu script is kept, not deleted")
        self.assertNotEqual(normalise_name("احمد رضا"), normalise_name("محمد رضا"))

    def test_digits_make_a_name_unusable(self):
        for bad in ("Ahmed2 Raza", "Ahmed Raza 3", "1234", "A1"):
            self.assertEqual(normalise_name(bad), "", bad)
        for bad in (None, 0, [], {}, "", "   ", "!!!"):
            self.assertEqual(normalise_name(bad), "")


class CompareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir, cls.index = make_index(ROWS)

    def v(self, pid, name):
        return self.index.compare(pid, name)

    def test_identical_after_harmless_formatting_is_a_match(self):
        for pid, name in [("T-1", "syed ali raza"), ("t-1 ", " MR  SYED  ali-raza "), ("T-2", "Muhammad Usman"), ("T-2", "dr. muhammad usman"),
                          ("T-6", "zara noor"), ("T-7", "Bilal Hassan"), ("T-7", "Dr Bilal Hassan"), ("T-8", "Jose Nunez")]:
            self.assertEqual(self.v(pid, name), "match", (pid, name))

    def test_a_missing_reordered_or_one_letter_off_name_is_unable_not_a_mismatch(self):
        cases = [("T-1", "Ali Raza"), ("T-1", "Syed Ali"), ("T-1", "Raza Ali Syed"), ("T-4", "Raza Ahmed"),
                 ("T-2", "Mohammad Usman"), ("T-2", "Muhammad Osman"), ("T-2", "Muhammad Usmann"), ("T-4", "Ahmad Raza"), ("T-2", "Muhammad Usman Khan"), ("T-2", "Usman Muhammad Khan Lodhi")]
        for pid, name in cases:
            self.assertEqual(self.v(pid, name), "unable_to_verify", (pid, name))

    def test_a_clearly_different_or_weak_variant_is_a_mismatch(self):
        for pid, name in [("T-1", "Bilal Hassan"), ("T-2", "Muhammad Umar"), ("T-3", "Sera Khan"), ("T-3", "Sarah Khan"), ("T-1", "Raza"),
                          ("T-4", "Ahmed Rizvi")]:
            self.assertEqual(self.v(pid, name), "mismatch", (pid, name))

    def test_insufficient_evidence_is_unable_never_mismatch(self):
        for pid, name in [("NOPE", "Sara Khan"), ("", "Sara Khan"), (None, "Sara Khan"), ("T-3", ""), ("T-3", "Al"), ("T-3", "Sara2 Khan"),
                          ("T-3", None), ("T-3", 42), ("T-3", "!!!"), ("T-5", "Owner One"), ("T-5", "Owner Two"), ("T-5", "Somebody Else")]:
            self.assertEqual(self.v(pid, name), "unable_to_verify", (pid, name))

    def test_every_verdict_is_one_of_the_three(self):
        for pid, _ in ROWS:
            for name in ("Sara Khan", "Syed Ali Raza", "x", "Mr", "Owner One"):
                self.assertIn(self.v(pid, name), ("match", "mismatch", "unable_to_verify"))

    def test_the_real_dataset_still_loads_and_matches_its_own_owners(self):
        idx = OwnershipIndex(Path(__file__).resolve().parents[2] / "backend" / "datasets")
        self.assertGreater(len(idx._owners), 15000)
        self.assertEqual(sum(1 for v in idx._owners.values() if v is None), 0, "the dataset has no ambiguous property id")
        pid, owner = next(iter(idx._owners.items()))
        self.assertEqual(idx.compare(pid, owner), "match")


class ServiceTests(unittest.TestCase):
    def test_response_has_only_the_verdict_and_logs_no_name(self):
        d, _ = make_index(ROWS)
        svc = VerificationService(d)
        with self.assertLogs("kpt.audit", level="INFO") as logs:
            out = svc.check("T-1", "Syed Ali Raza", actor="1.2.3.4")
        self.assertEqual(sorted(out), ["indicative", "note", "result"])
        self.assertEqual(out["result"], "match")
        text = " ".join(logs.output).lower()
        for secret in ("syed", "raza", "ali", "1.2.3.4"):
            self.assertNotIn(secret, text)


def second_session(client):
    """A second signed-in browser on the SAME app (same limiter state and same client IP)."""
    c = client.app.test_client()
    token = c.get("/api/v1/auth/csrf", base_url=BASE).get_json()["csrf_token"]
    r = c.post("/api/v1/auth/signup", json={"name": "Other User", "email": f"u-{uuid.uuid4().hex[:10]}@example.com", "password": "correct-horse-battery"},
               headers={"Origin": BASE, "X-CSRF-Token": token}, base_url=BASE)
    assert r.status_code == 201, r.get_json()

    def post(pid, name="Some Name", xff=None):
        headers = {"Origin": BASE, "X-CSRF-Token": token}
        if xff:
            headers["X-Forwarded-For"] = xff
        return c.post("/api/v1/verification/check", json={"property_id": pid, "owner_name": name}, headers=headers, base_url=BASE)
    return post


def signed_in(**overrides):
    c = Client(**overrides)
    assert c.signup().status_code == 201
    return c


def check(c, pid="A", name="Some Name"):
    return c.post("/api/v1/verification/check", {"property_id": pid, "owner_name": name})


class RateLimitTests(unittest.TestCase):
    def test_limit_is_per_user_so_one_users_use_does_not_block_another_on_the_same_ip(self):
        a = signed_in(verify_rate_limit_per_min=2)
        self.assertEqual([check(a).status_code for _ in range(3)], [200, 200, 429])
        b = second_session(a)
        self.assertEqual(b("A").status_code, 200, "a different account on the same IP still has its own budget")

    def test_a_429_is_safe_and_consistent(self):
        a = signed_in(verify_rate_limit_per_min=1)
        check(a)
        r = check(a)
        self.assertEqual(r.status_code, 429)
        self.assertEqual(sorted(r.get_json()), ["code", "error", "request_id"])
        self.assertEqual(r.get_json()["code"], "rate_limited")
        self.assertTrue(r.headers.get("Retry-After", "").isdigit())
        body = r.get_data(as_text=True).lower()
        for leak in ("traceback", "redis", "upstash", "owner", "127.0.0.1"):
            self.assertNotIn(leak, body)

    def test_ip_cap_is_higher_than_the_user_limit_but_still_exists(self):
        a = signed_in(verify_rate_limit_per_min=1)             # per-IP cap = 5 x the per-user limit
        sessions = [lambda pid, _a=a: check(_a, pid)] + [second_session(a) for _ in range(5)]
        codes = [s("A").status_code for s in sessions]          # six different accounts, one request each, one IP
        self.assertEqual(codes, [200, 200, 200, 200, 200, 429])

    def test_forwarded_for_is_ignored_without_a_trusted_proxy_and_honoured_with_one(self):
        a = signed_in(verify_rate_limit_per_min=1, trusted_proxy_hops=0)
        sessions = [lambda pid, xff=None, _a=a: check(_a, pid)] + [second_session(a) for _ in range(5)]
        codes = [s("A", xff=f"203.0.113.{i}").status_code for i, s in enumerate(sessions)]
        self.assertEqual(codes[-1], 429, "a forged X-Forwarded-For must not give each request a fresh IP budget")
        b = Client(verify_rate_limit_per_min=1, trusted_proxy_hops=1)
        self.assertEqual(b.signup().status_code, 201)
        sessions = [second_session(b) for _ in range(6)]
        codes = [s("A", xff=f"203.0.113.{i}").status_code for i, s in enumerate(sessions)]
        self.assertEqual(codes, [200] * 6, "behind exactly one trusted proxy the forwarded client address is used")

    def test_repeated_guessing_of_one_property_is_capped_per_user(self):
        a = signed_in(verify_rate_limit_per_min=1000)
        self.assertEqual([check(a, "P-ONE", f"Guess Name {chr(97 + i)}").status_code for i in range(7)], [200] * 6 + [429])
        self.assertEqual(check(a, "P-TWO").status_code, 200, "another property is unaffected")
        self.assertEqual(check(a, "p-one ").status_code, 429, "the property id is normalised, so a case or space change does not reset the cap")
        self.assertEqual(second_session(a)("P-ONE").status_code, 200, "another user is unaffected")

    def test_boundary_exactly_at_the_limit_is_allowed(self):
        a = signed_in(verify_rate_limit_per_min=3)
        self.assertEqual([check(a, f"B-{i}").status_code for i in range(4)], [200, 200, 200, 429])

    def test_unauthenticated_and_invalid_requests(self):
        anon = Client(verify_rate_limit_per_min=1)
        self.assertEqual(anon.post("/api/v1/verification/check", {"property_id": "A", "owner_name": "Some Name"}).status_code, 401)
        a = signed_in(verify_rate_limit_per_min=1000)
        self.assertEqual(check(a, "", "x").status_code, 400)
        self.assertEqual(a.post("/api/v1/verification/check", {"property_id": 5, "owner_name": "Some Name"}).status_code, 400)


class FailClosedTests(unittest.TestCase):
    UNREACHABLE = "http://127.0.0.1:9"   # nothing listens here, so every request to the shared store fails

    def test_all_three_verification_limiters_use_a_fail_closed_shared_store_when_one_is_configured(self):
        app = create_app(dataclasses.replace(Settings.from_env(), gemini_api_key=None, local_db_path=":memory:", redis_rest_url=self.UNREACHABLE, redis_rest_token="x"))
        kpt = app.extensions["kpt"]
        for lim in (kpt.verify_limiter, kpt.verify_ip_limiter(), kpt.verify_pair_limiter()):
            self.assertIsInstance(lim.store, UpstashStore)
            self.assertTrue(lim.store.fail_closed)
        self.assertFalse(kpt.rate_limiter.store.fail_closed, "(unchanged, out of scope) the chat limiter keeps its documented fail-open store")

    def test_a_failing_store_refuses_verification_attempts_instead_of_allowing_unlimited_ones(self):
        a = signed_in(verify_rate_limit_per_min=1000)
        kpt = a.app.extensions["kpt"]
        dead = UpstashStore(self.UNREACHABLE, "x", fail_closed=True, timeout_s=0.3)
        for lim in (kpt.verify_limiter, kpt.verify_ip_limiter(), kpt.verify_pair_limiter()):
            lim.store = dead
        with self.assertLogs("kpt.ratelimit", level="WARNING"):
            r = check(a)
        self.assertEqual(r.status_code, 429)
        self.assertNotIn("127.0.0.1:9", r.get_data(as_text=True))

    def test_the_fail_open_alternative_would_have_allowed_everything(self):
        open_store = UpstashStore(self.UNREACHABLE, "x", fail_closed=False, timeout_s=0.3)
        with self.assertLogs("kpt.ratelimit", level="WARNING"):
            self.assertEqual(open_store.hit("k", 60)[0], 0)   # a count of 0 never exceeds any limit: this is what D6 closed for verification
        self.assertIsInstance(MemoryStore(), MemoryStore)


class AuthorizationUnchangedTests(unittest.TestCase):
    def test_login_csrf_and_guest_rules_still_apply(self):
        a = signed_in(verify_rate_limit_per_min=1000)
        self.assertEqual(a.post("/api/v1/verification/check", {"property_id": "A", "owner_name": "Some Name"}, token=None).status_code, 403)
        self.assertEqual(a.post("/api/v1/verification/check", {"property_id": "A", "owner_name": "Some Name"}, origin="https://evil.example").status_code, 403)

    def test_admin_login_still_works_in_this_environment(self):
        c = Client()
        self.assertEqual(c.login("admin_001", ADMIN_PW).status_code, 200)


if __name__ == "__main__":
    unittest.main()
