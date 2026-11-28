"""G6 final: the public information pages, their security headers, and GET /api/v1/site/info (approved contact/developer details).

The contract that matters: nothing is invented. With nothing configured every detail is null; a configured value is returned only if it is
well formed (plain email, https URL without credentials, length-limited text without control characters); the endpoint exposes nothing else."""
import re
import unittest
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

from backend.site_info import clean_email, clean_https_url, clean_text, public_site_info  # noqa: E402
from backend.web import INFO_PAGES  # noqa: E402
from tests.backend.test_auth import BASE, Client  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
EXPECTED = ("about-us", "about-app", "security", "cookies", "terms", "help", "faq", "contact")
KEYS = {"contact_name", "contact_email", "support_email", "developer_name", "developer_role", "developer_bio", "developer_email", "developer_profile_url", "github_url"}


class PageRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = Client()

    def get(self, path, **kw):
        return self.client.c.get(path, base_url=BASE, **kw)

    def test_the_route_table_is_exactly_the_documented_pages(self):
        self.assertEqual(tuple(INFO_PAGES), EXPECTED)

    def test_every_page_loads_directly_without_an_account_and_with_the_html_alias(self):
        for slug in EXPECTED:
            for path in (f"/{slug}", f"/{slug}.html"):
                r = self.get(path)
                self.assertEqual(r.status_code, 200, path)
                self.assertTrue(r.mimetype == "text/html", path)
                body = r.get_data(as_text=True)
                self.assertIn("<h1", body, path)
                self.assertIn('id="site-footer"', body, path)
                self.assertIn('lang="en"', body, path)
                self.assertRegex(body, r"<title>[^<]+· Karachi Property Trust</title>", path)

    def test_every_page_gets_the_strict_csp_with_no_unsafe_inline_style(self):
        for slug in EXPECTED:
            csp = self.get(f"/{slug}").headers.get("Content-Security-Policy", "")
            style = re.search(r"style-src([^;]*)", csp)
            self.assertIsNotNone(style, slug)
            self.assertNotIn("unsafe-inline", style.group(1), slug)
            self.assertNotIn("unsafe-inline", re.search(r"script-src([^;]*)", csp).group(1), slug)
            self.assertEqual(self.get(f"/{slug}").headers.get("X-Frame-Options"), "DENY")
            self.assertEqual(self.get(f"/{slug}").headers.get("X-Content-Type-Options"), "nosniff")

    def test_the_assets_the_footer_and_pages_need_are_served(self):
        for path in ("/css/footer.css", "/css/info.css", "/css/privacy.css", "/js/info-page.js", "/js/features/siteFooter.js", "/js/features/siteInfo.js", "/assets/logo-icon-trim.png"):
            self.assertEqual(self.get(path).status_code, 200, path)

    def test_the_pages_are_in_the_sitemap_and_post_is_not_allowed(self):
        xml = self.get("/sitemap.xml").get_data(as_text=True)
        for slug in EXPECTED:
            self.assertIn(f"/{slug}</loc>", xml)
        self.assertEqual(self.client.c.post("/about-us", base_url=BASE).status_code, 405)

    def test_an_unknown_page_still_gets_the_not_found_page_with_the_footer(self):
        r = self.get("/about-nothing")
        self.assertEqual(r.status_code, 404)
        self.assertIn('id="site-footer"', r.get_data(as_text=True))

    def test_the_static_pages_contain_no_invented_contact_details(self):
        for slug in EXPECTED + ("privacy",):
            html = (ROOT / "frontend" / f"{slug}.html").read_text(encoding="utf-8")
            html = re.sub(r'\b(viewBox|points|d|x|y|width|height|rx|markerWidth|markerHeight|refX|refY)="[^"]*"', "", html)   # SVG coordinates are not phone numbers
            self.assertNotRegex(html, r"mailto:|tel:|wa\.me|whatsapp", slug)
            self.assertNotRegex(html, r"[\w.+-]+@[\w-]+\.[\w.]+", slug)
            self.assertNotRegex(html, r"\+?\d[\d\s()-]{8,}\d", slug)


class SiteInfoEndpointTests(unittest.TestCase):
    def info(self, **overrides):
        c = Client(**overrides)
        r = c.c.get("/api/v1/site/info", base_url=BASE)
        self.assertEqual(r.status_code, 200)
        return r.get_json(), r

    def test_nothing_is_configured_by_default_so_nothing_is_published(self):
        body, r = self.info(contact_email=None)
        self.assertEqual(set(body["contact"]), KEYS)
        self.assertTrue(all(v is None for v in body["contact"].values()), body)
        self.assertIs(body["configured"], False)
        self.assertEqual(set(body), {"contact", "configured"})
        self.assertEqual(r.headers.get("Cache-Control"), "no-store", "the app-wide API caching policy applies")

    def test_valid_configured_details_are_returned(self):
        body, _ = self.info(contact_email="hello@example.com", kpt_support_email="help@example.org", kpt_developer_email="dev@example.com",
                            kpt_contact_name="  KPT   Team ", kpt_developer_name="A. Developer", kpt_developer_role="Engineer",
                            kpt_developer_bio="Builds KPT.", kpt_developer_profile_url="https://example.com/dev", kpt_github_url="https://github.com/example/repo")
        c = body["contact"]
        self.assertEqual((c["contact_email"], c["support_email"], c["developer_email"]), ("hello@example.com", "help@example.org", "dev@example.com"))
        self.assertEqual(c["contact_name"], "KPT Team", "whitespace is collapsed")
        self.assertEqual(c["github_url"], "https://github.com/example/repo")
        self.assertIs(body["configured"], True)

    def test_configured_is_false_unless_an_email_route_exists(self):
        body, _ = self.info(contact_email=None, kpt_developer_name="Only A Name", kpt_github_url="https://github.com/example/repo")
        self.assertIs(body["configured"], False)
        self.assertEqual(body["contact"]["developer_name"], "Only A Name")

    def test_malformed_emails_are_never_published(self):
        for bad in ("not-an-email", "a@b", "a b@example.com", "<x@example.com>", "Name <x@example.com>", "x@example.com\r\nBcc: y@example.com", "x@@example.com",
                    "x@exa mple.com", "mailto:x@example.com", "x@example..com", "@example.com", "x" * 300 + "@example.com", "javascript:alert(1)//@example.com"):
            body, _ = self.info(contact_email=bad)
            self.assertIsNone(body["contact"]["contact_email"], bad)
            self.assertIs(body["configured"], False, bad)

    def test_only_plain_https_urls_without_credentials_are_published(self):
        for bad in ("http://example.com/x", "javascript:alert(1)", "data:text/html,hi", "//example.com", "https://user:pw@example.com/", "https://localhost/", "https://exa mple.com",
                    "https://example.com/\nx", "ftp://example.com", "example.com", "https://" + "a" * 400 + ".com"):
            body, _ = self.info(kpt_github_url=bad, kpt_developer_profile_url=bad)
            self.assertIsNone(body["contact"]["github_url"], bad)
            self.assertIsNone(body["contact"]["developer_profile_url"], bad)

    def test_text_is_stripped_of_control_characters_and_length_limited(self):
        body, _ = self.info(kpt_developer_name="Name\x00With\x1fControl\u2028Chars", kpt_developer_bio="x" * 5000, kpt_developer_role="   ")
        self.assertEqual(body["contact"]["developer_name"], "Name With Control Chars")
        self.assertEqual(len(body["contact"]["developer_bio"]), 600)
        self.assertIsNone(body["contact"]["developer_role"], "blank is not published")

    def test_markup_in_text_is_returned_as_data_and_cannot_become_html_on_the_page(self):
        body, _ = self.info(kpt_developer_name="<img src=x onerror=alert(1)>")
        self.assertEqual(body["contact"]["developer_name"], "<img src=x onerror=alert(1)>", "kept as plain text; the page writes it with textContent")
        js = (ROOT / "frontend/js/info-page.js").read_text(encoding="utf-8")
        self.assertNotRegex(js, r"innerHTML|insertAdjacentHTML|outerHTML|document\.write")

    def test_the_endpoint_is_public_read_only_v1_only_and_exposes_no_other_setting(self):
        c = Client(contact_email="hello@example.com")
        self.assertEqual(c.c.get("/api/v1/site/info", base_url=BASE).status_code, 200)
        self.assertEqual(c.c.get("/api/site/info", base_url=BASE).status_code, 404, "no legacy alias")
        self.assertIn(c.c.post("/api/v1/site/info", base_url=BASE).status_code, (403, 405))
        raw = c.c.get("/api/v1/site/info", base_url=BASE).get_data(as_text=True)
        for secret in ("secret", "password", "api_key", "token", "redis", "database"):
            self.assertNotIn(secret, raw.lower())
        # public_site_info itself only ever reads the nine approved fields
        self.assertEqual(set(public_site_info(c.app.extensions["kpt"].settings)["contact"]), KEYS)


class ValidatorUnitTests(unittest.TestCase):
    def test_non_string_input_is_rejected_everywhere(self):
        for bad in (None, 0, 1.5, [], {}, b"x@example.com", True):
            self.assertIsNone(clean_email(bad)); self.assertIsNone(clean_https_url(bad)); self.assertIsNone(clean_text(bad, 10))

    def test_boundaries(self):
        self.assertEqual(clean_email("a@b.co"), "a@b.co")
        self.assertIsNone(clean_email("a@b"))
        self.assertEqual(clean_text("abcdef", 3), "abc")
        self.assertEqual(clean_https_url("https://example.com/path?q=1#f"), "https://example.com/path?q=1#f")
        self.assertIsNone(clean_https_url("https://example"))


if __name__ == "__main__":
    unittest.main()
