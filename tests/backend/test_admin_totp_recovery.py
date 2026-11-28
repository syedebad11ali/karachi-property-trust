"""Admin TOTP recovery codes: generated once, stored only as keyed hashes, one-time and atomic, admin-only, rate limited, never logged or leaked.

A recovery code replaces ONLY the 6-digit code at the existing second-factor step (``/admin/totp/stepup`` and ``/admin/totp/disable``). It never
replaces the password, the session, CSRF or the admin role, and it never turns two-factor off by itself.
"""
import hashlib
import io
import logging
import re
import threading
import unittest
import warnings
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

warnings.filterwarnings("ignore")

import pyotp  # noqa: E402

from backend.errors import ApiError  # noqa: E402
from backend.services.totp_service import (RECOVERY_ALPHABET, RECOVERY_CODE_COUNT, TotpService, format_recovery_code,  # noqa: E402
                                           normalise_recovery_code)
from scripts import reset_admin_totp  # noqa: E402
from tests.backend.test_admin_totp import KEY, second_admin, setup  # noqa: E402
from tests.backend.test_auth import ADMIN_PW, BASE  # noqa: E402
from tests.backend.test_moderation_messaging import PW, Peer  # noqa: E402

T = "/api/v1/admin/totp/"
CODE_RE = re.compile(r"^[2-9A-HJ-NP-Z]{4}(-[2-9A-HJ-NP-Z]{4}){3}$")


def enrol_with_codes(client, clock, password=ADMIN_PW):
    started = client.post(T + "enroll/start", {"password": password})
    assert started.status_code == 200, started.get_json()
    secret = started.get_json()["secret"]
    confirm = client.post(T + "enroll/confirm", {"code": pyotp.TOTP(secret).at(clock())})
    assert confirm.status_code == 200, confirm.get_json()
    return secret, confirm


def variants(code):
    """The same code as a user might type it."""
    clean = code.replace("-", "")
    return {code, clean, clean.lower(), code.lower(), " ".join(code.split("-"))}


def clone_clients(client, n):
    """n independent test clients carrying the same session cookies, to send truly parallel requests."""
    clones = []
    for _ in range(n):
        c = client.app.test_client()
        for ck in client.c._cookies.values():
            c.set_cookie(ck.key, ck.value, domain=ck.domain, path=ck.path)
        clones.append(c)
    return clones


def post_as(c, client, path, body):
    return c.post(path, json=body, headers={"Origin": BASE, "X-CSRF-Token": client.token}, base_url=BASE)


class Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG); self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


class RecoveryBase(unittest.TestCase):
    def setUp(self):
        self.admin, self.people, self.kpt, self.clock = setup()
        self.db = self.kpt.database()
        self.secret, self.confirm = enrol_with_codes(self.admin, self.clock)
        self.codes = self.confirm.get_json()["recovery_codes"]
        self.me = self.db.one("SELECT user_id FROM admin_totp")["user_id"]

    def stepup(self, code, client=None, action="csv_export"):
        return (client or self.admin).post(T + "stepup", {"recovery_code": code, "action": action})

    def totp_code(self, advance=30):
        self.clock.t += advance
        return pyotp.TOTP(self.secret).at(self.clock())

    def remaining(self):
        return self.admin.get(T + "status").get_json()["recovery_codes_remaining"]

    def fresh_attempt_window(self):
        """For tests about something OTHER than rate limiting: every code attempt (the enrolment confirm included) spends one of the 8 allowed per
        user and per IP in 5 minutes, so a test that needs more starts a new window. The limiter is rebuilt by the app's own factory, so the
        production limit and code are untouched; the dedicated rate-limit tests below do not call this and the guard test pins 8 / 300 s."""
        self.kpt._totp_limiter = None
        limiter = self.kpt.totp_limiter()
        assert (limiter.limit, limiter.window) == (8, 300), "the production limit must not be changed to make a test pass"

    def audit_text(self):
        return str(self.db.all("SELECT * FROM audit_log"))

    def db_text(self):
        names = [r["name"] for r in self.db.all("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return "\n".join(str(self.db.all(f"SELECT * FROM {n}")) for n in names)


class GenerationTests(RecoveryBase):
    def test_confirmation_returns_ten_distinct_well_formed_codes_once_and_no_store(self):
        self.assertEqual(len(self.codes), RECOVERY_CODE_COUNT)
        self.assertEqual(len(set(self.codes)), RECOVERY_CODE_COUNT)
        for c in self.codes:
            self.assertRegex(c, CODE_RE)
            self.assertTrue(set(c.replace("-", "")) <= set(RECOVERY_ALPHABET))
        self.assertIn("no-store", self.confirm.headers.get("Cache-Control", ""))
        self.assertEqual(self.remaining(), 10)

    def test_codes_are_shown_only_once(self):
        needles = [v for c in self.codes for v in variants(c)]
        again = self.admin.post(T + "enroll/confirm", {"code": self.totp_code()})        # no longer pending
        self.assertIn(again.status_code, (403, 409))
        self.assertNotIn("recovery_codes", again.get_data(as_text=True))
        start = self.admin.post(T + "enroll/start", {"password": ADMIN_PW})              # already active
        self.assertEqual(start.status_code, 409)
        for path in ("status", "../users", "../audit", "../sessions"):
            text = self.admin.get(T + path).get_data(as_text=True)
            for n in needles:
                self.assertNotIn(n, text, path)
        r = self.admin.get(T + "status")                                                    # the contract: a COUNT only, never codes or hashes
        body = r.get_json()
        self.assertEqual(set(body), {"status", "configured", "required", "recovery_codes_remaining"})
        self.assertIs(type(body["recovery_codes_remaining"]), int)
        self.assertEqual(body["recovery_codes_remaining"], 10)
        self.assertNotIn("recovery_codes", body, "the plaintext list must never be in a status response")
        self.assertFalse(re.search(r"[0-9a-f]{64}", r.get_data(as_text=True)), "no stored hash may be exposed")

    def test_codes_are_random_80_bit_codes(self):
        svc, seen = self.kpt.totp(), set()
        for _ in range(30):
            for c in svc.generate_recovery_codes(self.me):
                self.assertEqual(len(c.replace("-", "")), 16)                              # 16 symbols x 5 bits = 80 bits
                seen.add(c)
        self.assertEqual(len(seen), 300, "300 generated codes must all be different")
        self.assertGreater(len({ch for c in seen for ch in c.replace("-", "")}), 25, "symbols should be spread over the alphabet")

    def test_normalisation_accepts_typing_variants_and_nothing_else(self):
        c = self.codes[0]
        for v in variants(c):
            self.assertEqual(normalise_recovery_code(v), c.replace("-", ""))
        for bad in ("", "123456", c[:-1], c + "A", c.replace("A", "0", 1) if "A" in c else c[:-1] + "0", "O" * 16, None, 5, ["x"], "x" * 100):
            self.assertIsNone(normalise_recovery_code(bad))
        self.assertEqual(format_recovery_code("ABCD2345EFGH6789"), "ABCD-2345-EFGH-6789")


class StorageTests(RecoveryBase):
    def test_only_keyed_hashes_are_stored_never_plaintext(self):
        rows = self.db.all("SELECT * FROM admin_recovery_codes")
        self.assertEqual(len(rows), 10)
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", r["code_hash"]) and r["used_at"] is None for r in rows))
        dump = self.db_text()
        for c in self.codes:
            for v in variants(c):
                self.assertNotIn(v, dump)
        # not a bare SHA-256 of the code (an offline guesser without the server key could not check guesses)
        plain_hashes = {hashlib.sha256(c.replace("-", "").encode()).hexdigest() for c in self.codes}
        self.assertFalse(plain_hashes & {r["code_hash"] for r in rows})

    def test_hash_is_bound_to_the_user_and_the_server_key(self):
        svc = self.kpt.totp()
        clean = self.codes[0].replace("-", "")
        self.assertNotEqual(svc._recovery_hash("user-a", clean), svc._recovery_hash("user-b", clean))
        other_key = TotpService(self.db, "A" * 43 + "=", "x", now=self.clock)
        self.assertNotEqual(svc._recovery_hash("user-a", clean), other_key._recovery_hash("user-a", clean))

    def test_fails_closed_without_a_key(self):
        keyless = TotpService(self.db, None, "KPT Test", now=self.clock)
        with self.assertRaises(ApiError):
            keyless.generate_recovery_codes(self.me)
        with self.assertRaises(ApiError):
            keyless.consume_recovery_code(self.me, self.codes[0])


class SecondFactorStepTests(RecoveryBase):
    def test_a_correct_code_passes_the_second_factor_step_and_the_proof_works(self):
        r = self.stepup(self.codes[0])
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIn("no-store", r.headers.get("Cache-Control", ""))
        ok = self.admin.post("/api/v1/admin/export/users.csv", {"stepup": r.get_json()["proof"]})
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.data.startswith(b"id,name"))
        self.assertEqual(self.remaining(), 9)

    def test_typing_variants_work_once_each(self):
        for code, variant in zip(self.codes, ("{c}", "{l}", "{n}", "{s}")):
            typed = variant.format(c=code, l=code.lower(), n=code.replace("-", ""), s=code.replace("-", " "))
            self.assertEqual(self.stepup(typed).status_code, 200, typed)
        self.assertEqual(self.remaining(), 6)

    def test_an_incorrect_code_is_rejected_with_a_generic_message_that_does_not_echo_it(self):
        self.fresh_attempt_window()      # this test sends 8 attempts; every attempt, valid or not, counts against the real limit
        wrong = "ABCD-2345-EFGH-6789"
        r = self.stepup(wrong)
        self.assertEqual((r.status_code, r.get_json()["code"]), (403, "invalid_code"))
        self.assertNotIn("ABCD", r.get_data(as_text=True))
        self.assertEqual(self.remaining(), 10)
        for bad in ("abc", "x" * 100, 12345678, ["ABCD"], {"a": 1}, ""):      # 6 more attempts
            r = self.stepup(bad)
            self.assertIn(r.status_code, (400, 403), bad)
            self.assertNotEqual(r.status_code, 500)
        both = self.admin.post(T + "stepup", {"recovery_code": self.codes[0], "code": "123456", "action": "csv_export"})
        self.assertEqual(both.status_code, 400)          # exactly one kind of code per request
        self.assertEqual(self.remaining(), 10, "a rejected request must not consume a code")

    def test_a_used_code_cannot_be_used_again(self):
        self.assertEqual(self.stepup(self.codes[0]).status_code, 200)
        for variant in (self.codes[0], self.codes[0].lower(), self.codes[0].replace("-", "")):
            r = self.stepup(variant)
            self.assertEqual((r.status_code, r.get_json()["code"]), (403, "invalid_code"))
        self.assertEqual(self.remaining(), 9)
        self.assertEqual(self.stepup(self.codes[1]).status_code, 200, "the other codes are unaffected")

    def test_another_administrators_code_is_rejected_and_not_consumed(self):
        other = second_admin(self.admin, self.people)
        _, b_confirm = enrol_with_codes(other, self.clock, PW)
        b_codes = b_confirm.get_json()["recovery_codes"]
        self.assertFalse(set(b_codes) & set(self.codes))
        r = self.stepup(b_codes[0])                                           # admin A submits admin B's code
        self.assertEqual((r.status_code, r.get_json()["code"]), (403, "invalid_code"))
        r = self.stepup(self.codes[0], client=other)                          # admin B submits admin A's code
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.remaining(), 10)                                # A's codes untouched
        self.assertEqual(other.get(T + "status").get_json()["recovery_codes_remaining"], 10)
        self.assertEqual(self.stepup(b_codes[0], client=other).status_code, 200)   # B's own code still works for B
        self.assertEqual(self.stepup(self.codes[0]).status_code, 200)

    def test_a_recovery_code_never_replaces_the_password_session_csrf_or_role(self):
        code = self.codes[0]
        for who in (Peer(self.admin), self.people["seller"]):                  # anonymous, signed-in non-admin
            self.assertIn(who.post(T + "stepup", {"recovery_code": code, "action": "csv_export"}).status_code, (401, 403))
        no_csrf = self.admin.post(T + "stepup", {"recovery_code": code, "action": "csv_export"}, token=None)
        self.assertEqual(no_csrf.status_code, 403)
        wrong_pw = self.admin.post(T + "disable", {"password": "wrong-password-1", "recovery_code": code})
        self.assertIn(wrong_pw.status_code, (400, 401, 403))
        no_pw = self.admin.post(T + "disable", {"recovery_code": code})
        self.assertIn(no_pw.status_code, (400, 401, 403))
        self.assertEqual(self.admin.get(T + "status").get_json()["status"], "active")
        self.assertEqual(self.remaining(), 10, "none of those attempts may consume the code")
        # and a code cannot log anyone in. HTTP 200 does NOT mean success here: for admin_001 a refused login answers the decoy
        # 200 {"redirect": "/nice-try"} (backend/api/auth.py), identical for every wrong secret, with no session. Check the real state.
        def sessions():
            return self.db.one("SELECT COUNT(*) AS n FROM sessions")["n"]
        before = sessions()
        as_password, as_wrong = Peer(self.admin), Peer(self.admin)
        r = as_password.post("/api/v1/auth/login", {"identifier": "admin_001", "password": code})
        decoy = as_wrong.post("/api/v1/auth/login", {"identifier": "admin_001", "password": "definitely-wrong-password-9"})
        self.assertEqual((r.status_code, r.get_json()), (200, {"redirect": "/nice-try"}))
        self.assertEqual(r.get_json(), decoy.get_json(), "a recovery code is treated exactly like any other wrong password")
        self.assertNotIn("ok", r.get_json()); self.assertNotIn("user", r.get_json())
        self.assertFalse([h for h in r.headers.getlist("Set-Cookie") if "session" in h.lower()], "no session cookie may be set")
        self.assertEqual(sessions(), before, "no session row may be created")
        self.assertEqual(as_password.get("/api/v1/auth/me").get_json(), {"user": None})
        for path in ("/api/v1/admin/users", "/api/v1/admin/totp/status", "/api/v1/admin/audit"):
            self.assertEqual(as_password.get(path).status_code, 401, path)
        # control: the real password DOES create a session for the same account
        ok = Peer(self.admin).post("/api/v1/auth/login", {"identifier": "admin_001", "password": ADMIN_PW})
        self.assertEqual((ok.status_code, ok.get_json().get("ok")), (200, True))
        self.assertEqual(sessions(), before + 1)

    def test_using_a_code_does_not_turn_two_factor_off_or_change_its_state(self):
        before = self.db.one("SELECT secret_enc, status, last_step FROM admin_totp")
        self.assertEqual(self.stepup(self.codes[0]).status_code, 200)
        self.assertEqual(self.db.one("SELECT secret_enc, status, last_step FROM admin_totp"), before)
        self.assertEqual(self.admin.get(T + "status").get_json()["status"], "active")
        sensitive = self.admin.post("/api/v1/admin/export/users.csv", {})
        self.assertEqual(sensitive.status_code, 403, "two-factor is still enforced for sensitive actions")

    def test_disable_with_password_and_a_recovery_code_removes_the_codes_with_it(self):
        r = self.admin.post(T + "disable", {"password": ADMIN_PW, "recovery_code": self.codes[0]})
        self.assertEqual((r.status_code, r.get_json()["status"]), (200, "none"))
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM admin_recovery_codes")["n"], 0)
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM admin_recovery_sets")["n"], 0)
        _, again = enrol_with_codes(self.admin, self.clock)                    # a new enrolment gets a new set
        self.assertEqual(self.stepup(self.codes[1]).status_code, 403, "the old set must not come back")
        self.assertEqual(self.stepup(again.get_json()["recovery_codes"][0]).status_code, 200)

    def test_operator_reset_invalidates_codes_even_if_rows_were_left_behind(self):
        self.assertTrue(reset_admin_totp.reset(self.db, self.kpt.audit(), self.kpt.sessions(), "admin_001", apply=True)["ok"])
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM admin_recovery_codes")["n"], 0)
        fresh = Peer(self.admin)
        self.assertEqual(fresh.login("admin_001", ADMIN_PW).status_code, 200)
        enrol_with_codes(fresh, self.clock)
        self.assertEqual(self.stepup(self.codes[0], client=fresh).status_code, 403)

    def test_existing_totp_code_and_password_login_still_work_and_do_not_use_up_recovery_codes(self):
        r = self.admin.post(T + "stepup", {"code": self.totp_code(), "action": "csv_export"})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.remaining(), 10)
        self.assertEqual(Peer(self.admin).login("admin_001", ADMIN_PW).status_code, 200)
        self.assertEqual(self.admin.post(T + "stepup", {"code": "000000", "action": "csv_export"}).status_code, 403)


class ExpiryTests(RecoveryBase):
    def with_ttl(self, days):
        self.kpt._totp = TotpService(self.db, KEY, "KPT Test", 120, now=self.clock, recovery_ttl_days=days)
        self.db.execute("DELETE FROM admin_totp")
        self.db.execute("DELETE FROM admin_recovery_codes")
        self.db.execute("DELETE FROM admin_recovery_sets")
        self.secret, confirm = enrol_with_codes(self.admin, self.clock)
        self.codes = confirm.get_json()["recovery_codes"]

    def test_expired_codes_are_rejected(self):
        self.with_ttl(1)
        self.assertEqual(self.stepup(self.codes[0]).status_code, 200)          # still valid before expiry
        self.clock.t += 2 * 86400
        r = self.stepup(self.codes[1])
        self.assertEqual((r.status_code, r.get_json()["code"]), (403, "invalid_code"))
        self.assertEqual(self.kpt.totp().recovery_remaining(self.me), 0)

    def test_by_default_codes_do_not_expire(self):
        self.clock.t += 400 * 86400
        self.assertEqual(self.stepup(self.codes[0]).status_code, 200)


class ConcurrencyTests(RecoveryBase):
    def test_parallel_service_calls_consume_a_code_exactly_once(self):
        svc, code, n = self.kpt.totp(), self.codes[0], 24
        gate, results = threading.Barrier(n), []

        def worker():
            gate.wait()
            results.append(svc.consume_recovery_code(self.me, code))

        threads = [threading.Thread(target=worker) for _ in range(n)]
        [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), n - 1)
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM admin_recovery_codes WHERE used_at IS NOT NULL")["n"], 1)

    def test_parallel_http_requests_with_the_same_code_issue_exactly_one_proof(self):
        clones, gate, results = clone_clients(self.admin, 6), threading.Barrier(6), []   # under the 8-attempt limit

        def worker(c):
            gate.wait()
            results.append(post_as(c, self.admin, T + "stepup", {"recovery_code": self.codes[0], "action": "csv_export"}).status_code)

        threads = [threading.Thread(target=worker, args=(c,)) for c in clones]
        [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual(sorted(results), [200] + [403] * 5, results)
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM admin_stepups")["n"], 1, "exactly one proof may be issued")
        self.assertEqual(self.remaining(), 9)

    def test_a_regeneration_that_loses_a_race_leaves_exactly_one_valid_set(self):
        svc, real_one, hooked = self.kpt.totp(), self.db.one, []
        winner = []

        def one(sql, params=()):
            row = real_one(sql, params)
            if "FROM admin_recovery_sets" in sql and not hooked:
                hooked.append(1)
                winner.extend(svc.generate_recovery_codes(self.me))             # another request regenerates in the gap
            return row

        with mock.patch.object(self.db, "one", side_effect=one):
            with self.assertRaises(ApiError) as caught:
                svc.generate_recovery_codes(self.me)                           # stale view of the pointer: must lose
        self.assertEqual((caught.exception.status, caught.exception.code), (409, "recovery_in_progress"))
        self.assertEqual(svc.recovery_remaining(self.me), 10)
        self.assertTrue(svc.consume_recovery_code(self.me, winner[0]), "the winner's set is the valid one")
        self.assertFalse(any(svc.consume_recovery_code(self.me, c) for c in self.codes), "the original set is dead")
        self.assertEqual(self.db.one("SELECT COUNT(DISTINCT set_id) AS n FROM admin_recovery_codes")["n"], 1, "the loser's rows were removed")


class RegenerationTests(RecoveryBase):
    def regen(self, body=None, client=None, **kw):
        body = {"password": ADMIN_PW, "code": self.totp_code(), **(body or {})}
        return (client or self.admin).post(T + "recovery/regenerate", body, **kw)

    def test_regeneration_invalidates_the_previous_set_and_returns_a_new_one_once(self):
        self.assertEqual(self.stepup(self.codes[0]).status_code, 200)
        r = self.regen()
        self.assertEqual(r.status_code, 200, r.get_json())
        new = r.get_json()["recovery_codes"]
        self.assertEqual(len(new), 10)
        self.assertFalse(set(new) & set(self.codes))
        self.assertIn("no-store", r.headers.get("Cache-Control", ""))
        self.assertEqual(self.remaining(), 10)
        self.fresh_attempt_window()                                     # 3 attempts so far; the checks below need a few more
        svc = self.kpt.totp()
        self.assertFalse(any(svc.consume_recovery_code(self.me, old) for old in self.codes), "every previous code (used or not) is dead")
        self.assertEqual(self.stepup(self.codes[0]).status_code, 403)   # the one that was used
        self.assertEqual(self.stepup(self.codes[5]).status_code, 403)   # one that never was
        self.assertEqual(self.stepup(new[0]).status_code, 200)
        self.assertEqual(self.db.one("SELECT COUNT(DISTINCT set_id) AS n FROM admin_recovery_codes")["n"], 1)
        text = self.db_text() + self.admin.get(T + "status").get_data(as_text=True)
        for c in new + self.codes:
            self.assertNotIn(c.replace("-", ""), text)

    def test_previous_codes_are_dead_even_if_the_cleanup_never_ran(self):
        """Invalidation is the ATOMIC pointer flip; deleting the old rows is only housekeeping. Simulate the cleanup being lost (for example a
        crash right after the flip): the old rows are still in the table, yet none of the old codes may work."""
        real_execute = self.db.execute

        def execute(sql, params=()):
            if sql.startswith("DELETE FROM admin_recovery_codes WHERE user_id = ? AND set_id <>"):
                return 0                                                    # the housekeeping statement is lost
            return real_execute(sql, params)

        svc = self.kpt.totp()
        with mock.patch.object(self.db, "execute", side_effect=execute):
            new = svc.generate_recovery_codes(self.me)
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM admin_recovery_codes")["n"], 20, "the old rows are still present")
        self.assertFalse(any(svc.consume_recovery_code(self.me, c) for c in self.codes), "but every old code is dead")
        self.assertEqual(svc.recovery_remaining(self.me), 10, "only the new set is counted")
        self.assertEqual(self.stepup(self.codes[0]).status_code, 403)
        self.assertTrue(svc.consume_recovery_code(self.me, new[0]))

    def test_regeneration_needs_fresh_authentication_admin_csrf_and_an_active_second_factor(self):
        before = self.kpt.totp().recovery_remaining(self.me)
        for body in ({"code": self.totp_code()},                                        # no password
                     {"password": "wrong-password-1", "code": self.totp_code()},        # wrong password
                     {"password": ADMIN_PW, "code": "000000"},                          # wrong second factor
                     {"password": ADMIN_PW},                                            # no second factor
                     {"password": ADMIN_PW, "recovery_code": self.codes[0]}):           # a recovery code cannot mint recovery codes
            r = self.admin.post(T + "recovery/regenerate", body)
            self.assertIn(r.status_code, (400, 401, 403), body)
            self.assertNotIn("recovery_codes", r.get_data(as_text=True))
        self.assertEqual(self.regen(token=None).status_code, 403)                      # CSRF
        for who in (Peer(self.admin), self.people["seller"]):
            self.assertIn(self.regen(client=who).status_code, (401, 403))
        self.assertEqual(self.kpt.totp().recovery_remaining(self.me), before)
        self.assertEqual(self.stepup(self.codes[0]).status_code, 200, "the original set is still valid after every refusal")

    def test_regeneration_is_refused_when_two_factor_is_not_active(self):
        other = second_admin(self.admin, self.people)
        r = other.post(T + "recovery/regenerate", {"password": PW, "code": "123456"})
        self.assertEqual(r.status_code, 409)

    def test_audit_has_safe_events_for_generation_use_and_regeneration(self):
        self.stepup(self.codes[0]); self.regen()
        rows = {r["action"]: r for r in self.db.all("SELECT * FROM audit_log")}
        self.assertTrue({"totp_recovery_generated", "totp_recovery_used", "totp_recovery_regenerated"} <= set(rows))
        text = self.audit_text()
        for c in self.codes:
            for v in variants(c):
                self.assertNotIn(v, text)
        self.assertIn("remaining=9", text)
        for h in (r["code_hash"] for r in self.db.all("SELECT code_hash FROM admin_recovery_codes")):
            self.assertNotIn(h, text)


class RateLimitTests(RecoveryBase):
    def test_failed_recovery_attempts_are_rate_limited_and_audited(self):
        def wrong(i):   # well-formed (alphabet only) but not one of the real codes
            clean = "".join(RECOVERY_ALPHABET[(i * 7 + j * 3) % 32] for j in range(16))
            return format_recovery_code(clean)
        self.assertFalse({wrong(i) for i in range(11)} & set(self.codes))
        statuses = [self.stepup(wrong(i)).status_code for i in range(11)]
        self.assertIn(429, statuses)
        self.assertNotIn(200, statuses)
        self.assertIn("totp_rate_limited", {r["action"] for r in self.db.all("SELECT action FROM audit_log")})
        self.assertEqual(self.stepup(self.codes[0]).status_code, 429, "even a correct recovery code is refused while tripped")
        self.assertEqual(self.admin.post(T + "stepup", {"code": self.totp_code(), "action": "csv_export"}).status_code, 429,
                         "recovery attempts and 6-digit attempts share one budget, so switching kinds buys nothing")
        self.assertEqual(self.remaining(), 10, "nothing was consumed while limited")


    def test_the_production_limit_is_unchanged_and_the_ninth_counted_attempt_is_refused(self):
        limiter = self.kpt.totp_limiter()
        self.assertEqual((limiter.limit, limiter.window), (8, 300))
        self.fresh_attempt_window()
        statuses = [self.stepup("ABCD-2345-EFGH-6789").status_code for _ in range(9)]
        self.assertEqual(statuses, [403] * 8 + [429], "8 counted attempts are allowed per user and IP in 5 minutes, the 9th is refused")

    def test_rate_limit_state_does_not_leak_between_app_instances(self):
        """Evidence for the 429s seen in the first run: they were this test's own attempts, not another test's."""
        self.fresh_attempt_window()
        self.assertEqual([self.stepup("ABCD-2345-EFGH-6789").status_code for _ in range(9)][-1], 429)
        other_admin, _people, other_kpt, other_clock = setup()
        self.assertIsNot(other_kpt.totp_limiter().store, self.kpt.totp_limiter().store)
        _secret, confirm = enrol_with_codes(other_admin, other_clock)
        self.assertEqual(confirm.status_code, 200, "a new app instance starts with a clean limiter")


class LeakageTests(RecoveryBase):
    def test_codes_are_not_in_unrelated_api_responses_cookies_or_urls(self):
        self.stepup(self.codes[0])
        needles = [v for c in self.codes for v in variants(c)]
        for path in ("/api/v1/admin/totp/status", "/api/v1/admin/users", "/api/v1/admin/audit", "/api/v1/admin/sessions",
                     "/api/v1/admin/login-events", "/api/v1/admin/reports", "/api/v1/auth/me"):
            r = self.admin.get(path)
            blob = r.get_data(as_text=True) + str(dict(r.headers))
            for n in needles:
                self.assertNotIn(n, blob, path)
        r = self.stepup(self.codes[1])
        self.assertNotIn("recovery", str(r.headers.getlist("Set-Cookie")).lower())
        cookies = " ".join(f"{k.key}={k.value}" for k in self.admin.c._cookies.values())
        for n in needles:
            self.assertNotIn(n, cookies)

    def test_codes_and_their_hashes_are_never_logged_or_printed(self):
        handler, root, out, err = Capture(), logging.getLogger(), io.StringIO(), io.StringIO()
        old_level = root.level
        root.addHandler(handler); root.setLevel(logging.DEBUG)
        try:
            with redirect_stdout(out), redirect_stderr(err):
                self.stepup(self.codes[0])                                        # success
                self.stepup("ABCD-2345-EFGH-6789")                               # failure
                new = self.admin.post(T + "recovery/regenerate", {"password": ADMIN_PW, "code": self.totp_code()}).get_json()["recovery_codes"]
                self.admin.post(T + "disable", {"password": ADMIN_PW, "recovery_code": new[0]})
        finally:
            root.removeHandler(handler); root.setLevel(old_level)
        hay = "\n".join(handler.lines) + out.getvalue() + err.getvalue()
        hashes = [r["code_hash"] for r in self.db.all("SELECT code_hash FROM admin_recovery_codes")]
        for c in self.codes + new + ["ABCD-2345-EFGH-6789"] + hashes:
            for v in variants(c):
                self.assertNotIn(v, hay)

    def test_responses_with_plaintext_codes_are_never_cacheable(self):
        regen = self.admin.post(T + "recovery/regenerate", {"password": ADMIN_PW, "code": self.totp_code()})
        for r in (self.confirm, regen):
            self.assertIn("no-store", r.headers.get("Cache-Control", ""))
            for key in ("ETag", "Last-Modified", "Expires"):
                self.assertNotIn(key, r.headers)


if __name__ == "__main__":
    unittest.main()
