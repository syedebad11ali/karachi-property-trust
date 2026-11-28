"""CSRF must cover EVERY state-changing route, not a sample.

Found in the final audit: the guard's pattern required a trailing slash after the resource name, so the collection route ``POST /api/v1/listings``
(create a listing) was outside CSRF protection and succeeded with no token and a hostile Origin. This matrix enumerates the real URL map, so a new
mutating route that escapes the guard fails here. The only exemption is the documented public chat family (anonymous widget, no cookies used for
authority); it must be listed explicitly, and a stale entry fails too."""
import re
import unittest
import warnings

warnings.filterwarnings("ignore")
from backend.security.csrf import PROTECTED  # noqa: E402
from tests.backend.test_auth import BASE, Client  # noqa: E402

EXEMPT = {("POST", "/chat"), ("POST", "/chat/feedback")}   # documented in backend/security/csrf.py
MUTATING = {"POST", "PUT", "PATCH", "DELETE"}


def mutating_routes(app):
    out = set()
    for rule in app.url_map.iter_rules():
        if rule.rule.startswith("/api/"):
            rel = re.sub(r"^/api(?:/v1)?", "", rule.rule)
            for m in rule.methods & MUTATING:
                out.add((m, rel, rule.rule))
    return sorted(out)


class CsrfMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = Client()
        assert cls.c.signup().status_code == 201

    def send(self, method, rule, **headers):
        return getattr(self.c.c, method.lower())(re.sub(r"<[^>]+>", "x", rule), json={}, headers=headers, base_url=BASE)

    def test_the_matrix_sees_the_real_routes(self):
        routes = mutating_routes(self.c.app)
        self.assertGreater(len(routes), 35)
        rels = {(m, rel) for m, rel, _ in routes}
        for item in EXEMPT:
            self.assertIn(item, rels, f"exempt entry no longer exists: {item}")
        self.assertIn(("POST", "/listings"), rels)

    def test_every_mutating_route_refuses_a_request_without_a_token_with_csrf_failed(self):
        bad = []
        for m, rel, rule in mutating_routes(self.c.app):
            if (m, rel) in EXEMPT:
                continue
            r = self.send(m, rule, Origin=BASE)               # a valid signed-in session cookie, but no X-CSRF-Token
            if r.status_code != 403 or (r.get_json(silent=True) or {}).get("code") != "csrf_failed":
                bad.append((m, rule, r.status_code))
        self.assertEqual(bad, [], "state-changing routes outside the CSRF guard")

    def test_every_mutating_route_refuses_a_hostile_origin_even_with_a_valid_token(self):
        bad = []
        for m, rel, rule in mutating_routes(self.c.app):
            if (m, rel) in EXEMPT:
                continue
            r = self.send(m, rule, Origin="https://evil.example", **{"X-CSRF-Token": self.c.token})
            if r.status_code != 403 or (r.get_json(silent=True) or {}).get("code") != "csrf_failed":
                bad.append((m, rule, r.status_code))
        self.assertEqual(bad, [])

    def test_creating_a_listing_needs_the_token_and_a_forged_request_creates_nothing(self):
        body = {"title": "Test house", "price": 1000000, "area": "DHA", "description": "a valid description text"}
        before = self.c.get("/api/v1/listings").get_json()
        forged = self.c.c.post("/api/v1/listings", json=body, headers={"Origin": "https://evil.example"}, base_url=BASE)
        no_token = self.c.c.post("/api/v1/listings", json=body, headers={"Origin": BASE}, base_url=BASE)
        self.assertEqual((forged.status_code, no_token.status_code), (403, 403))
        self.assertEqual(self.c.get("/api/v1/listings").get_json(), before, "no listing was created by the forged requests")
        ok = self.c.post("/api/v1/listings", json=body)
        self.assertEqual(ok.status_code, 201, ok.get_data(as_text=True))

    def test_the_guard_pattern_matches_collection_routes_and_nothing_it_should_not(self):
        for path in ("/api/v1/listings", "/api/listings", "/api/v1/listings/abc", "/api/v1/auth/login", "/api/v1/admin/users", "/api/v1/messages", "/api/v1/verification/check"):
            self.assertTrue(PROTECTED.match(path), path)
        for path in ("/api/v1/chat", "/api/v1/chat/feedback", "/api/v1/health", "/api/v1/listingsx", "/api/v1/authx/y", "/api/v1/site/info"):
            self.assertFalse(PROTECTED.match(path), path)


if __name__ == "__main__":
    unittest.main()
