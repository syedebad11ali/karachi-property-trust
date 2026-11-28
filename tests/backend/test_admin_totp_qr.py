"""Admin TOTP enrolment QR code: correct URI, independently decoded, admin-only, not logged or leaked, no-store, fail-soft.

The QR the API returns is rasterised here from its own SVG (no Segno involved) and decoded with OpenCV's QR decoder, which shares no code with
the encoder. Those decode tests are skipped (visibly) where OpenCV is not installed; everything else runs without it.
"""
import base64
import io
import logging
import random
import re
import sys
import unittest
import urllib.parse
import warnings
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

warnings.filterwarnings("ignore")

import numpy as np  # noqa: E402
import pyotp  # noqa: E402

from backend.services import totp_qr  # noqa: E402
from tests.backend.test_admin_totp import second_admin, setup  # noqa: E402
from tests.backend.test_auth import ADMIN_PW  # noqa: E402
from tests.backend.test_moderation_messaging import PW, Peer  # noqa: E402

try:
    import cv2  # independent decoder; a test-only tool, not a project dependency
except ImportError:  # pragma: no cover
    cv2 = None
needs_decoder = unittest.skipUnless(cv2, "OpenCV (independent QR decoder) is not installed")

START = "/api/v1/admin/totp/enroll/start"
CONFIRM = "/api/v1/admin/totp/enroll/confirm"


def svg_of(data_uri: str) -> str:
    head, payload = data_uri.split(",", 1)
    assert head.startswith("data:image/svg+xml"), head
    return urllib.parse.unquote(payload)


def module_matrix(svg: str):
    """Rebuild the module grid from the SVG path (absolute M, relative h/m/v only) without using Segno. Returns (matrix, scale, border)."""
    root = ET.fromstring(svg)
    ns = "{http://www.w3.org/2000/svg}"
    group = root.find(f"{ns}g")
    scale = int(re.fullmatch(r"scale\((\d+)\)", group.get("transform")).group(1))
    background, dark = group.findall(f"{ns}path")
    assert background.get("fill") in ("#fff", "#ffffff"), "the quiet zone must be an opaque white rectangle"
    total = int(re.fullmatch(r"M0 0h(\d+)v\1h-\1z", background.get("d")).group(1))
    grid = np.zeros((total, total), dtype=bool)
    x = y = 0.0
    for cmd, a, b in re.findall(r"([MmHhVv])\s*(-?\d+(?:\.\d+)?)(?:[ ,]+(-?\d+(?:\.\d+)?))?", dark.get("d")):
        a = float(a)
        if cmd == "M": x, y = a, float(b)
        elif cmd == "m": x, y = x + a, y + float(b)
        elif cmd == "h":
            grid[int(y), int(x):int(x + a)] = True; x += a
        elif cmd == "v":
            grid[int(y):int(y + a), int(x)] = True; y += a
    assert int(root.get("width")) == total * scale
    return grid, scale


def decode_image(img):
    """OpenCV's classic QR decoder first, then its algorithmically different Aruco-based one. Measured on 600 random secrets: the classic one
    alone misses about 2% of perfectly valid synthetic codes (11/600), the Aruco one decoded all 600 and they never failed together."""
    text = cv2.QRCodeDetector().detectAndDecode(img)[0]
    return text or cv2.QRCodeDetectorAruco().detectAndDecode(img)[0]


def decode(data_uri: str):
    grid, scale = module_matrix(svg_of(data_uri))
    return decode_image(np.where(np.kron(grid, np.ones((scale, scale), dtype=bool)), 0, 255).astype(np.uint8))


def seeded_secret(seed: int) -> str:
    """A reproducible 32-character base32 secret (same shape as pyotp.random_base32()), so no test depends on a lucky or unlucky random secret."""
    return base64.b32encode(random.Random(seed).randbytes(20)).decode()


def has_finder(grid, r0, c0):
    """The 7x7 finder pattern: dark ring, light ring, 3x3 dark centre."""
    block = grid[r0:r0 + 7, c0:c0 + 7]
    want = np.ones((7, 7), dtype=bool); want[1:6, 1:6] = False; want[2:5, 2:5] = True
    return bool((block == want).all())


class Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG); self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


class QrBase(unittest.TestCase):
    def setUp(self):
        self.admin, self.people, self.kpt, self.clock = setup()
        counter = iter(range(1000, 2000))   # deterministic, different secret on every enrolment start
        patcher = mock.patch("pyotp.random_base32", side_effect=lambda *a, **k: seeded_secret(next(counter)))
        patcher.start(); self.addCleanup(patcher.stop)

    def start(self, client=None, password=ADMIN_PW):
        r = (client or self.admin).post(START, {"password": password})
        self.assertEqual(r.status_code, 200, r.get_json())
        return r, r.get_json()


class QrContentTests(QrBase):
    def test_enrolment_response_carries_a_qr_for_the_existing_provisioning_uri(self):
        r, j = self.start()
        self.assertTrue(j["qr_svg_data_uri"].startswith("data:image/svg+xml"))
        # the URI is still the PyOTP one, unchanged: right type, issuer and secret, default 6 digits / 30 s
        parsed = pyotp.parse_uri(j["otpauth_uri"])
        self.assertEqual((parsed.secret, parsed.issuer, parsed.digits, parsed.interval), (j["secret"], "KPT Test", 6, 30))
        self.assertEqual(urllib.parse.urlsplit(j["otpauth_uri"]).scheme + "://" + urllib.parse.urlsplit(j["otpauth_uri"]).netloc, "otpauth://totp")
        # the manual setup key is still returned alongside the QR
        self.assertGreaterEqual(len(j["secret"]), 16)

    def test_svg_is_inert_and_a_standard_qr(self):
        _, j = self.start()
        svg = svg_of(j["qr_svg_data_uri"])
        for bad in ("<script", "style=", "href", "<title", "<image", "foreignObject", "onload", "<!DOCTYPE", "<!ENTITY"):
            self.assertNotIn(bad, svg)
        grid, _scale = module_matrix(svg)
        n = grid.shape[0]
        border = 4
        # three finder patterns (a Micro QR has one), inside the 4-module quiet zone
        self.assertTrue(has_finder(grid, border, border))
        self.assertTrue(has_finder(grid, border, n - border - 7))
        self.assertTrue(has_finder(grid, n - border - 7, border))
        self.assertFalse(grid[:border].any() or grid[-border:].any() or grid[:, :border].any() or grid[:, -border:].any())

    @needs_decoder
    def test_qr_decodes_independently_to_exactly_the_provisioning_uri(self):
        _, j = self.start()
        self.assertEqual(decode(j["qr_svg_data_uri"]), j["otpauth_uri"])

    @needs_decoder
    def test_scanned_secret_completes_enrolment(self):
        """What a phone would scan is enough to enrol: parse the DECODED text, make a code, confirm it."""
        _, j = self.start()
        scanned = pyotp.parse_uri(decode(j["qr_svg_data_uri"]))
        code = scanned.at(self.clock())
        r = self.admin.post(CONFIRM, {"code": code})
        self.assertEqual((r.status_code, r.get_json()["status"]), (200, "active"))
        self.assertEqual(self.admin.get("/api/v1/admin/totp/status").get_json()["status"], "active")

    @needs_decoder
    def test_many_secrets_and_labels_all_decode_to_their_uri(self):
        """Different secrets and account labels give different QR versions; every one must decode to exactly its own URI."""
        labels = ("a@b.co", "admin_001@kpt.example", "a.very.long.administrator.name@subdomain.example-company.example.org")
        sizes = set()
        for seed in range(90):
            uri = pyotp.TOTP(seeded_secret(seed)).provisioning_uri(name=labels[seed % 3], issuer_name="KPT Test")
            data = totp_qr.provisioning_qr_data_uri(uri)
            self.assertEqual(decode(data), uri, f"seed {seed}")
            sizes.add(module_matrix(svg_of(data))[0].shape[0])
        self.assertGreater(len(sizes), 1, "the sample should cover more than one QR version")

    def test_only_totp_provisioning_uris_are_rendered(self):
        for bad in ("https://evil.example/?x=1", "otpauth://hotp/x?secret=ABC", "", None, 5):
            self.assertIsNone(totp_qr.provisioning_qr_data_uri(bad))


class QrAccessTests(QrBase):
    def assert_no_enrolment_material(self, r):
        text = r.get_data(as_text=True)
        for needle in ("qr_svg_data_uri", "otpauth", "data:image/svg", '"secret"'):
            self.assertNotIn(needle, text)

    def test_unauthorised_callers_get_no_qr_and_start_nothing(self):
        for who in (Peer(self.admin), self.people["seller"]):     # anonymous browser, signed-in non-admin
            r = who.post(START, {"password": PW})
            self.assertIn(r.status_code, (401, 403))
            self.assert_no_enrolment_material(r)
        r = self.admin.post(START, {"password": ADMIN_PW}, token=None)   # CSRF still enforced
        self.assertEqual(r.status_code, 403); self.assert_no_enrolment_material(r)
        r = self.admin.post(START, {"password": "wrong-password-1"})     # recent re-authentication still enforced
        self.assertIn(r.status_code, (400, 401, 403)); self.assert_no_enrolment_material(r)
        r = self.admin.post(START, {})
        self.assertIn(r.status_code, (400, 401, 403)); self.assert_no_enrolment_material(r)
        r = self.admin.get(START)
        self.assertIn(r.status_code, (404, 405)); self.assert_no_enrolment_material(r)
        self.assertIsNone(self.kpt.database().one("SELECT 1 AS x FROM admin_totp"), "a refused request must not create a secret")

    def test_each_admin_only_ever_gets_their_own_qr_and_secret(self):
        _, first = self.start()
        other = second_admin(self.admin, self.people)
        _, second = self.start(other, PW)
        self.assertNotEqual(first["secret"], second["secret"])
        self.assertNotEqual(first["qr_svg_data_uri"], second["qr_svg_data_uri"])
        if cv2:
            self.assertEqual(decode(second["qr_svg_data_uri"]), second["otpauth_uri"])
            self.assertNotIn(first["secret"], decode(second["qr_svg_data_uri"]))
        # the second admin's view of every status/list endpoint carries nothing of the first admin's enrolment
        for path in ("/api/v1/admin/totp/status", "/api/v1/admin/users", "/api/v1/admin/audit", "/api/v1/admin/sessions", "/api/v1/auth/me"):
            text = other.get(path).get_data(as_text=True)
            for needle in (first["secret"], first["otpauth_uri"], first["qr_svg_data_uri"], urllib.parse.quote(first["otpauth_uri"], safe=""), "otpauth"):
                self.assertNotIn(needle, text, path)


class QrLeakAndCacheTests(QrBase):
    def test_secret_uri_and_qr_are_not_in_unrelated_api_responses(self):
        _, j = self.start()
        needles = (j["secret"], j["otpauth_uri"], j["qr_svg_data_uri"], urllib.parse.quote(j["otpauth_uri"], safe=""), "otpauth", "qr_svg")
        for path in ("/api/v1/admin/totp/status", "/api/v1/admin/users", "/api/v1/admin/audit", "/api/v1/admin/sessions",
                     "/api/v1/admin/login-events", "/api/v1/admin/reports", "/api/v1/auth/me"):
            r = self.admin.get(path)
            self.assertIn(r.status_code, (200, 404), path)
            text = r.get_data(as_text=True)
            for n in needles:
                self.assertNotIn(n, text, path)

    def test_secret_uri_and_qr_are_never_logged_or_printed(self):
        handler, root, out, err = Capture(), logging.getLogger(), io.StringIO(), io.StringIO()
        old_level = root.level
        root.addHandler(handler); root.setLevel(logging.DEBUG)
        try:
            with redirect_stdout(out), redirect_stderr(err):
                _, j = self.start()
                self.admin.get("/api/v1/admin/totp/status")
                code = pyotp.TOTP(j["secret"]).at(self.clock())
                self.assertEqual(self.admin.post(CONFIRM, {"code": code}).status_code, 200)
        finally:
            root.removeHandler(handler); root.setLevel(old_level)
        haystack = "\n".join(handler.lines) + out.getvalue() + err.getvalue()
        for n in (j["secret"], j["otpauth_uri"], urllib.parse.quote(j["otpauth_uri"], safe=""), "otpauth", "data:image/svg", "svg+xml", j["qr_svg_data_uri"][:80]):
            self.assertNotIn(n, haystack)

    def test_enrolment_responses_are_not_cacheable(self):
        r, _ = self.start()
        self.assertIn("no-store", r.headers.get("Cache-Control", ""))
        r2 = self.admin.post(START, {"password": ADMIN_PW})
        self.assertEqual(r2.status_code, 200)
        self.assertIn("no-store", r2.headers.get("Cache-Control", ""))
        self.assertTrue(r2.headers.get("Content-Type", "").startswith("application/json"))
        for key in ("ETag", "Last-Modified", "Expires"):
            self.assertNotIn(key, r2.headers, "a cacheable validator on a response that carries the secret")


class QrFailSoftTests(QrBase):
    def test_missing_segno_still_allows_enrolment_with_the_manual_key(self):
        handler, root = Capture(), logging.getLogger()
        root.addHandler(handler)
        try:
            with mock.patch.dict(sys.modules, {"segno": None}):   # `import segno` now raises ImportError
                r, j = self.start()
        finally:
            root.removeHandler(handler)
        self.assertIsNone(j["qr_svg_data_uri"])
        self.assertGreaterEqual(len(j["secret"]), 16)
        self.assertTrue(j["otpauth_uri"].startswith("otpauth://totp/"))
        self.assertIn("no-store", r.headers.get("Cache-Control", ""))
        self.assertTrue(any("ModuleNotFoundError" in line for line in handler.lines))   # only the exception class is logged
        for line in handler.lines:
            self.assertNotIn(j["secret"], line)

    def test_a_rendering_error_is_logged_by_class_only(self):
        uri = "otpauth://totp/KPT%20Test:a%40b.c?secret=JBSWY3DPEHPK3PXP&issuer=KPT%20Test"
        handler, root = Capture(), logging.getLogger()
        root.addHandler(handler)
        try:
            with mock.patch("segno.make_qr", side_effect=RuntimeError("boom " + uri)):
                self.assertIsNone(totp_qr.provisioning_qr_data_uri(uri))
        finally:
            root.removeHandler(handler)
        joined = "\n".join(handler.lines)
        self.assertIn("RuntimeError", joined)
        self.assertNotIn("JBSWY3DPEHPK3PXP", joined)
        self.assertNotIn("otpauth", joined)


if __name__ == "__main__":
    unittest.main()
