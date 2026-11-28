"""Browser test: the admin TOTP enrolment QR code in the real UI (Playwright). Run:  python tests/browser/admin_totp_qr_test.py
Checks: the QR is shown beside the manual setup key under the real CSP (no violations), what Chromium actually renders decodes (independent
OpenCV decoders) to the displayed provisioning URI, the response is no-store, confirming enrolment clears the QR and the key, a reload does not
bring them back, and the server's own output never contains the secret, the URI or the QR. Uses a real wall-clock TOTP code (about 20 s).
Not part of `npm run test:all` (needs a browser). The decode check is reported as skipped where OpenCV is not installed."""
import os, socket, subprocess, sys, tempfile, time
from pathlib import Path
import numpy as np
import pyotp
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright
sys.path.insert(0, str(Path(__file__).resolve().parent / "support"))
from session_entry import dismiss_consent  # noqa: E402
try:
    import cv2  # independent decoder; a test-only tool, not a project dependency
except ImportError:
    cv2 = None

ROOT = Path(__file__).resolve().parents[2]
ADMIN_PW = "Throwaway-Admin-Pw-2468!"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


def decode_png(png: bytes) -> str:
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
    return cv2.QRCodeDetector().detectAndDecode(img)[0] or cv2.QRCodeDetectorAruco().detectAndDecode(img)[0]


def main() -> int:
    port, tmp = free_port(), Path(tempfile.mkdtemp())
    env = {**os.environ, "PORT": str(port), "COOKIE_SECURE": "0", "GUEST_MAX_ACTIVE_PER_IP": "1000", "LOCAL_DB_PATH": str(tmp / "t.sqlite3"), "APP_ENV": "development",
           "ADMIN_001_PASSWORD": ADMIN_PW, "TOTP_ENCRYPTION_KEY": Fernet.generate_key().decode(), "PYTHONUNBUFFERED": "1",
           "LOGIN_RATE_LIMIT_PER_MIN": "100", "RATE_LIMIT_PER_MIN": "1000"}
    server_log = tmp / "server.log"
    with open(server_log, "w") as log:
        srv = subprocess.Popen([sys.executable, "-m", "backend.app"], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    base, problems, notes = f"http://127.0.0.1:{port}", [], []
    secret = uri = qr_uri = ""

    def need(cond, what):
        if not cond: problems.append(what)

    try:
        for _ in range(60):
            try: socket.create_connection(("127.0.0.1", port), 0.2).close(); break
            except OSError: time.sleep(0.25)
        with sync_playwright() as p:
            b = p.chromium.launch()
            ctx = b.new_context(); pg = ctx.new_page()
            pg.on("console", lambda m: problems.append(f"console error: {m.text[:200]}") if m.type == "error" and "Failed to load resource" not in m.text else None)
            pg.on("pageerror", lambda e: problems.append(f"pageerror: {str(e.stack)[:300]}"))
            ctx.add_init_script("window.__csp = []; document.addEventListener('securitypolicyviolation', e => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI.slice(0, 60)));")
            pg.goto(f"{base}/login"); pg.wait_for_selector("#form-login")
            pg.fill("#login-id", "admin_001"); pg.fill("#login-pw", ADMIN_PW); pg.click("#form-login button[type=submit]")
            pg.wait_for_url(f"{base}/admin", wait_until="commit"); pg.wait_for_selector("#users tbody tr"); dismiss_consent(pg, wait_ms=3000)
            need(pg.locator("#totp-qr-box").is_hidden(), "QR box must be hidden before enrolment starts")

            pg.fill("#reauth", ADMIN_PW)
            with pg.expect_response(lambda r: r.url.endswith("/admin/totp/enroll/start") and r.request.method == "POST") as started:
                pg.click("#totp-start")
            resp = started.value
            need(resp.status == 200, f"enroll/start status {resp.status}")
            need("no-store" in (resp.headers.get("cache-control") or ""), f"enroll/start Cache-Control: {resp.headers.get('cache-control')}")
            body = resp.json(); secret, uri, qr_uri = body["secret"], body["otpauth_uri"], body.get("qr_svg_data_uri") or ""
            need(qr_uri.startswith("data:image/svg+xml"), "response has no SVG data URI QR")

            pg.wait_for_selector("#totp-qr-box:not([hidden])")
            need(pg.locator("#totp-qr").get_attribute("src") == qr_uri, "the image must show exactly the QR returned by the server")
            need(pg.evaluate("() => { const i = document.getElementById('totp-qr'); return i.complete && i.naturalWidth > 100 && i.naturalHeight > 100; }"), "the QR image did not load (CSP or invalid image)")
            need(bool((pg.locator("#totp-qr").get_attribute("alt") or "").strip()), "the QR image needs alt text")
            need(pg.locator("#totp-qr-box figcaption").inner_text().strip() != "", "QR caption missing")
            # the manual setup key and URI are still shown beside the QR, with their accessible name
            need(pg.inner_text("#totp-secret").strip() == secret, "the manual setup key must still be shown")
            need(pg.get_attribute("#totp-secret", "aria-label") == "Setup key", "the setup key lost its accessible name")
            need(pg.inner_text("#totp-uri").strip() == uri, "the provisioning URI text changed")
            need(pg.locator("#totp-qr-box").bounding_box()["y"] < pg.locator("#totp-secret").bounding_box()["y"], "QR should be displayed above the manual key")

            # what Chromium really renders must decode to the displayed provisioning URI
            if cv2:
                decoded = decode_png(pg.locator("#totp-qr").screenshot())
                need(decoded == uri, "the rendered QR does not decode to the displayed provisioning URI")
                try: scanned = pyotp.parse_uri(decoded).secret
                except ValueError: scanned = None
                need(scanned == secret, "the scanned secret differs from the setup key (or the decoded text is not a valid provisioning URI)")
            else:
                notes.append("SKIPPED rendered-QR decode check: OpenCV is not installed")

            need(pg.evaluate("window.__csp") == [], f"CSP violations: {pg.evaluate('window.__csp')}")

            # confirm with a real code: the QR and the key disappear
            pg.fill("#totp-code", pyotp.TOTP(secret).now()); pg.click("#totp-confirm")
            pg.wait_for_selector("#totp-state:has-text('is on')")
            need(pg.locator("#totp-qr-box").is_hidden(), "QR must be hidden after confirmation")
            need(pg.locator("#totp-qr").get_attribute("src") is None, "QR image source must be cleared after confirmation")
            need(pg.inner_text("#totp-secret").strip() == "" and pg.inner_text("#totp-uri").strip() == "", "key/URI must be cleared after confirmation")

            # a reload brings nothing back
            pg.reload(); pg.wait_for_selector("#users tbody tr")
            need(pg.locator("#totp-qr-box").is_hidden() and pg.locator("#totp-enroll").is_hidden(), "reload must not show enrolment material")
            need(pg.locator("#totp-qr").get_attribute("src") is None, "reload must not restore the QR")
            need(pg.evaluate("window.__csp") == [], "CSP violations after reload")
            b.close()
    finally:
        srv.terminate()
        try: srv.wait(10)
        except Exception: srv.kill()
    logged = server_log.read_text(errors="replace")
    for name, needle in (("secret", secret), ("provisioning URI", uri), ("otpauth", "otpauth"), ("QR data", "svg+xml")):
        need(bool(needle) and needle not in logged, f"server output contains the {name}") if needle else problems.append(f"no {name} captured")
    for x in notes: print("NOTE:", x)
    for x in problems: print("PROBLEM:", x)
    print("admin_totp_qr:", "FAIL" if problems else "OK")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
