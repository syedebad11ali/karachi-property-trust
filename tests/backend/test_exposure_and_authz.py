"""Final-audit regression tests over the REAL application surface: nothing sensitive is served over HTTP, every admin route refuses an ordinary account,
and one account cannot change another account's listing (with a positive control, so the refusals mean something)."""
import re
import unittest
import uuid
import warnings

warnings.filterwarnings("ignore")
from tests.backend.test_auth import BASE, Client  # noqa: E402

SENSITIVE = ["/.env", "/.env.example", "/.git/config", "/.git/HEAD", "/.gitignore", "/backend/app.py", "/backend/config.py", "/backend/datasets/", "/backend/datasets/owners.csv",
             "/data-source/", "/notebooks/", "/tests/backend/test_auth.py", "/tests/fixtures/property_database.json", "/package.json", "/pyproject.toml", "/vercel.json",
             "/docs/KNOWN_ISSUES.md", "/reports/FINAL_SECURITY_AUDIT.md", "/HANDOFF.md", "/AI_EXECUTION_STATE.md", "/scripts/vendor_assets.py", "/.local/kpt.sqlite3",
             "/../backend/app.py", "/%2e%2e/backend/app.py", "/js/../../backend/app.py", "/assets/../../backend/app.py", "/css/%2e%2e/%2e%2e/backend/app.py",
             "/js/%2e%2e/%2e%2e/.env", "/api/v1/health/detail"]
LEAK = re.compile(r"SECRET_KEY|def create_app|\[project\]|schema_migrations|GEMINI_API_KEY=|BEGIN [A-Z ]*PRIVATE")


class Other:
    """A second signed-in browser on the SAME app (same database and limiters)."""
    def __init__(self, client):
        self.c = client.app.test_client()
        self.token = self.c.get("/api/v1/auth/csrf", base_url=BASE).get_json()["csrf_token"]
        r = self.c.post("/api/v1/auth/signup", json={"name": "Other User", "email": f"o-{uuid.uuid4().hex[:10]}@example.com", "password": "correct-horse-battery"},
                        headers={"Origin": BASE, "X-CSRF-Token": self.token}, base_url=BASE)
        assert r.status_code == 201, r.get_json()

    def post(self, path, body):
        return self.c.post(path, json=body, headers={"Origin": BASE, "X-CSRF-Token": self.token}, base_url=BASE)

    def get(self, path):
        return self.c.get(path, base_url=BASE)


class ExposureTests(unittest.TestCase):
    def test_no_source_data_config_or_traversal_path_is_served(self):
        anon = Client().app.test_client()
        served = []
        for path in SENSITIVE:
            r = anon.get(path, base_url=BASE)
            if r.status_code == 200 or LEAK.search(r.get_data(as_text=True)):
                served.append((path, r.status_code))
        self.assertEqual(served, [])

    def test_only_the_intended_public_files_answer_200(self):
        anon = Client().app.test_client()
        for path in ("/js/data/properties.js", "/robots.txt", "/sitemap.xml", "/about-us", "/privacy", "/login"):
            self.assertEqual(anon.get(path, base_url=BASE).status_code, 200, path)


class AdminAuthzMatrixTests(unittest.TestCase):
    def test_an_ordinary_account_is_refused_on_every_admin_route_and_method(self):
        c = Client(); assert c.signup().status_code == 201
        refused, leaked = 0, []
        rules = [(r.rule, m) for r in c.app.url_map.iter_rules() if re.match(r"^/api(/v1)?/admin", r.rule) for m in r.methods & {"GET", "POST", "PUT", "PATCH", "DELETE"}]
        self.assertGreaterEqual(len(rules), 19)
        for rule, m in rules:
            send = getattr(c.c, m.lower())
            r = send(re.sub(r"<[^>]+>", "x", rule), headers={"Origin": BASE, "X-CSRF-Token": c.token}, base_url=BASE, **({} if m == "GET" else {"json": {}}))
            if r.status_code in (401, 403, 404):
                refused += 1
            else:
                leaked.append((m, rule, r.status_code))
        self.assertEqual(leaked, [], "admin routes that did not refuse an ordinary account")
        self.assertEqual(refused, len(rules))

    def test_anonymous_requests_are_refused_on_every_admin_route_too(self):
        c = Client(); anon = c.app.test_client()
        for r in c.app.url_map.iter_rules():
            if re.match(r"^/api(/v1)?/admin", r.rule):
                for m in r.methods & {"GET", "POST"}:
                    resp = getattr(anon, m.lower())(re.sub(r"<[^>]+>", "x", r.rule), headers={"Origin": BASE}, base_url=BASE, **({"json": {}} if m == "POST" else {}))
                    self.assertIn(resp.status_code, (401, 403, 404), f"{m} {r.rule}")


class ListingOwnershipTests(unittest.TestCase):
    def test_one_account_cannot_edit_or_change_the_status_of_anothers_listing(self):
        a = Client(); assert a.signup().status_code == 201
        ref = a.post("/api/v1/listings", {"title": "Original title", "area": "DHA"}).get_json()["listing"]["ref"]
        b = Other(a)
        edit = b.post(f"/api/v1/listings/{ref}/edit", {"title": "HIJACKED", "area": "Elsewhere"})
        status = b.post(f"/api/v1/listings/{ref}/status", {"status": "closed"})   # a VALID value, so a refusal can only come from the ownership check
        self.assertEqual((edit.status_code, status.status_code), (404, 404), "refused as not-found: the answer does not reveal that the listing exists")
        self.assertEqual(a.get(f"/api/v1/listings/by-ref/{ref}").get_json()["listing"].get("status", "active"), "active")
        listing = a.get(f"/api/v1/listings/by-ref/{ref}").get_json()["listing"]
        self.assertEqual((listing["title"], listing["area"]), ("Original title", "DHA"), "the other account changed nothing")
        self.assertNotIn(ref, [x["ref"] for x in b.get("/api/v1/listings/mine").get_json()["listings"]])
        self.assertIn(ref, [x["ref"] for x in a.get("/api/v1/listings/mine").get_json()["listings"]])

    def test_positive_control_the_owner_can_edit_and_unknown_refs_are_refused(self):
        a = Client(); assert a.signup().status_code == 201
        ref = a.post("/api/v1/listings", {"title": "Original title", "area": "DHA"}).get_json()["listing"]["ref"]
        ok = a.post(f"/api/v1/listings/{ref}/edit", {"title": "Renamed by owner", "area": "DHA"})
        self.assertEqual(ok.status_code, 200, ok.get_data(as_text=True))
        self.assertEqual(a.get(f"/api/v1/listings/by-ref/{ref}").get_json()["listing"]["title"], "Renamed by owner")
        self.assertEqual(a.post(f"/api/v1/listings/{ref}/status", {"status": "closed"}).status_code, 200, "positive control: the owner can close it")
        self.assertIn(a.post("/api/v1/listings/u-doesnotexist/edit", {"title": "x" * 5, "area": "DHA"}).status_code, (403, 404))

    def test_the_public_listing_api_exposes_only_the_documented_fields(self):
        a = Client(); assert a.signup().status_code == 201
        a.post("/api/v1/listings", {"title": "Public title", "area": "DHA"})
        anon = a.app.test_client()
        for item in anon.get("/api/v1/listings", base_url=BASE).get_json()["listings"]:
            self.assertEqual(set(item), {"area", "created_at", "ref", "title", "verified"})
        raw = anon.get("/api/v1/listings", base_url=BASE).get_data(as_text=True)
        self.assertNotRegex(raw, r"@|owner|cnic|phone|user_id|email")


if __name__ == "__main__":
    unittest.main()
