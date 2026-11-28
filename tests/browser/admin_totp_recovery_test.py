"""Browser test: the admin TOTP recovery-code UI in the real page (Playwright). Run:  python tests/browser/admin_totp_recovery_test.py

Covers: codes appear after enrolment and are all shown once with a prominent warning; the copy action; the acknowledgement gate; refresh / reopen does not
bring the codes back; the remaining COUNT is shown (not the codes); the step-up dialog accepts a 6-digit code or one recovery code; errors never echo what
was typed; regeneration needs the password and a 6-digit code (a recovery code is refused), shows a NEW set once and kills the old one; nothing is written to
browser storage, cookies, URLs, console or the server's own output. Uses real wall-clock TOTP codes and waits for the next 30 s window twice (about 100 s).
It spends 7 of the 8 code attempts the real rate limiter allows per user and IP in 5 minutes (it does not weaken or reset the limiter).
Not part of `npm run test:all` (needs a browser)."""
import json, os, re, socket, subprocess, sys, tempfile, time
from pathlib import Path
import pyotp
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright
sys.path.insert(0, str(Path(__file__).resolve().parent / "support"))
from session_entry import dismiss_consent  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ADMIN_PW = "Throwaway-Admin-Pw-2468!"
CODE_RE = re.compile(r"^[2-9A-HJ-NP-Z]{4}(-[2-9A-HJ-NP-Z]{4}){3}$")
SHAPE_RE = re.compile(r"[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


def next_totp_window():
    """Each TOTP code works once, so the next use needs a code from a LATER 30-second step."""
    time.sleep(30 - (time.time() % 30) + 1.0)


def variants(code):
    return {code, code.replace("-", ""), code.lower(), code.replace("-", "").lower()}


def main() -> int:
    port, tmp = free_port(), Path(tempfile.mkdtemp())
    env = {**os.environ, "PORT": str(port), "COOKIE_SECURE": "0", "GUEST_MAX_ACTIVE_PER_IP": "1000", "LOCAL_DB_PATH": str(tmp / "t.sqlite3"), "APP_ENV": "development",
           "ADMIN_001_PASSWORD": ADMIN_PW, "TOTP_ENCRYPTION_KEY": Fernet.generate_key().decode(), "PYTHONUNBUFFERED": "1",
           "LOGIN_RATE_LIMIT_PER_MIN": "100", "RATE_LIMIT_PER_MIN": "1000"}
    server_log = tmp / "server.log"
    with open(server_log, "w") as log:
        srv = subprocess.Popen([sys.executable, "-m", "backend.app"], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    base, problems = f"http://127.0.0.1:{port}", []
    secret, codes_a, codes_b = "", [], []

    def need(cond, what):
        if not cond: problems.append(what)

    try:
        for _ in range(60):
            try: socket.create_connection(("127.0.0.1", port), 0.2).close(); break
            except OSError: time.sleep(0.25)
        with sync_playwright() as p:
            b = p.chromium.launch()
            ctx = b.new_context(); ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
            pg = ctx.new_page()
            console, urls, page_errors, posts = [], [], [], []
            pg.on("console", lambda m: console.append(m.text))
            pg.on("pageerror", lambda e: page_errors.append(str(e.stack)[:300]))
            pg.on("request", lambda r: urls.append(r.url))

            def on_post(r):   # the REAL request bodies the page sends: only the key names are kept, never the values (password, codes)
                if r.method == "POST" and "/admin/totp/" in r.url:
                    try: body = r.post_data_json
                    except Exception: body = None
                    posts.append((r.url.split("/admin/totp/")[1], tuple(sorted(body)) if isinstance(body, dict) else None))
            pg.on("request", on_post)
            ctx.add_init_script("window.__csp = []; document.addEventListener('securitypolicyviolation', e => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI.slice(0, 60)));")

            def on_screen(): return pg.eval_on_selector_all("#totp-recovery-list li code", "els => els.map(e => e.textContent)")
            def body_text(): return pg.inner_text("body")
            def count(): return pg.inner_text("#recovery-count").strip()
            def storage_blob():
                inside = pg.evaluate("() => JSON.stringify({ls: {...localStorage}, ss: {...sessionStorage}, cookie: document.cookie})")
                return inside + json.dumps(ctx.cookies()) + json.dumps(ctx.storage_state())
            def reload_admin():
                pg.goto(f"{base}/admin"); pg.wait_for_selector("#users tbody tr"); pg.wait_for_selector("#totp-state:not(:empty)")
            def open_export():
                pg.click("#exportUsers"); pg.wait_for_selector("#stepup[open]")
            def dialog_submit(value):
                pg.fill("#su-code", value); pg.click("#su-form button[type=submit]")
            def dialog_error():
                pg.wait_for_selector("#su-err:not(:empty)"); return pg.inner_text("#su-err")
            def dialog_cancel():
                pg.click("#su-cancel"); pg.wait_for_selector("#stepup:not([open])", state="attached")
            def export_ok(value, label):
                open_export()
                try:
                    with pg.expect_download(timeout=10000):
                        dialog_submit(value)
                    pg.wait_for_selector("#stepup:not([open])", state="attached")
                except Exception as exc:  # noqa: BLE001
                    problems.append(f"{label}: no download ({type(exc).__name__}); dialog error: {pg.inner_text('#su-err')[:80]}")
                    if pg.locator("#stepup[open]").count(): dialog_cancel()

            pg.goto(f"{base}/login"); pg.wait_for_selector("#form-login")
            pg.fill("#login-id", "admin_001"); pg.fill("#login-pw", ADMIN_PW); pg.click("#form-login button[type=submit]")
            pg.wait_for_url(f"{base}/admin", wait_until="commit"); pg.wait_for_selector("#users tbody tr"); dismiss_consent(pg, wait_ms=3000)
            need(pg.locator("#totp-recovery").is_hidden() and pg.locator("#totp-recovery-manage").is_hidden(), "no recovery UI may show before two-factor is on")

            # ---- enrol (attempt 1) -------------------------------------------------------------------------------------------------------------------
            pg.fill("#reauth", ADMIN_PW)
            with pg.expect_response(lambda r: r.url.endswith("/admin/totp/enroll/start") and r.request.method == "POST") as started:
                pg.click("#totp-start")
            secret = started.value.json()["secret"]
            pg.wait_for_selector("#totp-enroll:not([hidden])")
            pg.fill("#totp-code", pyotp.TOTP(secret).now())
            with pg.expect_response(lambda r: r.url.endswith("/admin/totp/enroll/confirm") and r.request.method == "POST") as confirmed:
                pg.click("#totp-confirm")
            conf = confirmed.value
            need(conf.status == 200, f"confirm status {conf.status}")
            need("no-store" in (conf.headers.get("cache-control") or ""), "confirm response must be no-store")
            codes_a = conf.json().get("recovery_codes") or []

            # 1. + 2. codes appear after enrolment; all 10 shown, once, with the warning
            pg.wait_for_selector("#totp-recovery:not([hidden])")
            shown = on_screen()
            need(len(shown) == 10 and len(set(shown)) == 10 and shown == codes_a, f"all 10 codes from the server must be listed in order (shown {len(shown)})")
            need(all(CODE_RE.match(c) for c in shown), "codes must have the XXXX-XXXX-XXXX-XXXX shape")
            text = body_text()
            need(all(text.count(c) == 1 for c in codes_a), "each code must appear exactly once on the page")
            warn = pg.inner_text("#totp-recovery .totp-recovery-warning")
            need("will not be shown again" in warn and "Save these codes now" in warn, "the save-now warning is missing")
            need(pg.get_attribute("#totp-recovery .totp-recovery-warning", "role") == "alert", "the warning must be announced (role=alert)")
            need(pg.locator("#totp-enroll").is_hidden() and pg.locator("#totp-secret").inner_text().strip() == "", "the enrolment key/QR must be cleared")
            # 10. remaining COUNT is shown, not codes
            pg.wait_for_selector("#totp-recovery-manage:not([hidden])")
            need(count() == "10", f"remaining count should be 10, saw {count()!r}")
            need(not SHAPE_RE.search(pg.inner_text("#totp-recovery-manage")), "the management block must show a count, never codes")
            # nothing in storage while the codes are on screen
            blob = storage_blob()
            need(not any(v in blob for c in codes_a for v in variants(c)) and not SHAPE_RE.search(blob), "codes found in browser storage/cookies while displayed")
            # regenerate is blocked while an unsaved set is on screen (no dialog)
            pg.click("#recovery-regen")
            need(pg.locator("#stepup[open]").count() == 0 and "tick the box" in pg.inner_text("#msg"), "regenerating must wait until the shown codes are acknowledged")

            # 3. copy action
            pg.click("#recovery-copy")
            pg.wait_for_selector("#recovery-copy-status:not(:empty)")
            need("Copied" in pg.inner_text("#recovery-copy-status"), f"copy status: {pg.inner_text('#recovery-copy-status')!r}")
            need(pg.evaluate("() => navigator.clipboard.readText()") == "\n".join(codes_a), "the clipboard must hold exactly the 10 codes, one per line")

            # 4. acknowledgement gate
            need(pg.is_disabled("#recovery-done"), "the hide button must start disabled")
            pg.evaluate("() => document.getElementById('recovery-done').click()")       # a programmatic click on a disabled button must do nothing
            need(pg.locator("#totp-recovery").is_visible() and len(on_screen()) == 10, "the codes must stay visible until acknowledged")
            pg.check("#recovery-ack"); need(pg.is_enabled("#recovery-done"), "ticking the box must enable the hide button")
            pg.uncheck("#recovery-ack"); need(pg.is_disabled("#recovery-done"), "unticking must disable it again")
            pg.check("#recovery-ack"); pg.click("#recovery-done")
            need(pg.locator("#totp-recovery").is_hidden() and len(on_screen()) == 0, "the codes must be removed after acknowledgement")
            need("cannot be shown again" in pg.inner_text("#msg"), "the hide message is missing")
            need(not any(v in body_text() for c in codes_a for v in variants(c)) and not SHAPE_RE.search(body_text()), "codes must be gone from the page text")
            need(count() == "10", "the count stays visible after hiding the codes")
            blob = storage_blob()
            need(not any(v in blob for c in codes_a for v in variants(c)) and not SHAPE_RE.search(blob), "codes found in browser storage/cookies after hiding")

            # 5. refresh / reopen does not retrieve them
            pg.reload(); pg.wait_for_selector("#users tbody tr"); pg.wait_for_selector("#totp-state:not(:empty)")
            need(pg.locator("#totp-recovery").is_hidden() and len(on_screen()) == 0 and not SHAPE_RE.search(body_text()), "a refresh must not bring the codes back")
            tab = ctx.new_page(); tab.goto(f"{base}/admin"); tab.wait_for_selector("#users tbody tr"); tab.wait_for_selector("#totp-state:not(:empty)")
            need(tab.locator("#totp-recovery").is_hidden() and not SHAPE_RE.search(tab.inner_text("body")), "reopening the page must not show codes")
            need(tab.inner_text("#recovery-count").strip() == "10", "reopened page should still show the count")
            tab.close()

            # 8a. step-up dialog: the recovery-code alternative (attempt 2). The dialog explains both options.
            open_export()
            need(pg.inner_text("#su-title") == "Confirm with your authenticator", "step-up dialog title")
            hint = pg.inner_text("#su-hint")
            need("6-digit code" in hint and "recovery codes instead" in hint and "Enter only one code" in hint and "never replaces your password" in hint, f"dialog hint incomplete: {hint[:120]!r}")
            need(pg.get_attribute("#su-code", "maxlength") == "24", "the dialog input must be long enough for a recovery code")
            try:
                with pg.expect_download(timeout=10000):
                    dialog_submit(codes_a[0])
                pg.wait_for_selector("#stepup:not([open])", state="attached")
            except Exception as exc:  # noqa: BLE001
                problems.append(f"recovery code in the step-up dialog gave no download ({type(exc).__name__}): {pg.inner_text('#su-err')[:80]}")
                if pg.locator("#stepup[open]").count(): dialog_cancel()
            reload_admin()
            need(count() == "9", f"using a recovery code must lower the count to 9, saw {count()!r}")

            # 8b. step-up dialog: the TOTP alternative (attempt 3) from a later 30 s step
            next_totp_window()
            export_ok(pyotp.TOTP(secret).now(), "TOTP code in the step-up dialog")
            reload_admin()
            need(count() == "9", f"a TOTP step-up must not consume a recovery code, saw {count()!r}")

            # 6. regeneration needs the correct authentication
            next_totp_window()
            regen_calls = lambda: sum(1 for u in urls if u.endswith("/admin/totp/recovery/regenerate"))
            pg.fill("#reauth", ""); pg.click("#recovery-regen")
            need(pg.locator("#stepup[open]").count() == 0 and "password" in pg.inner_text("#msg").lower(), "regenerate without a password must not open the dialog")
            need("invalidates" in pg.inner_text("#totp-recovery-manage").lower() or "stop working" in pg.inner_text("#totp-recovery-manage"), "the invalidation warning must be visible next to the button")
            pg.fill("#reauth", "wrong-password-1"); pg.click("#recovery-regen"); pg.wait_for_selector("#stepup[open]")
            need(pg.inner_text("#su-title") == "Generate new recovery codes" and "A recovery code cannot be used here" in pg.inner_text("#su-hint"), "regenerate dialog wording")
            need(pg.get_attribute("#su-code", "maxlength") == "10", "the regenerate dialog takes the 6-digit code only")
            dialog_submit(pyotp.TOTP(secret).now())                                       # wrong password (server checks it first: not counted, step not used)
            err = dialog_error()
            need(pg.locator("#totp-recovery").is_hidden() and count() == "9", "a wrong password must not produce codes or change the count")
            need(not re.search(r"\b\d{6}\b", err), "an error must not echo the code that was typed")
            dialog_cancel()
            pg.fill("#reauth", ADMIN_PW); pg.click("#recovery-regen"); pg.wait_for_selector("#stepup[open]")
            dialog_submit("000000")                                                        # wrong code (attempt 4)
            err = dialog_error()
            need(pg.locator("#totp-recovery").is_hidden() and "000000" not in err, "a wrong code must not produce codes and must not be echoed")
            before = regen_calls()
            dialog_submit(codes_a[1])                                                      # a recovery code must be refused in this dialog (no request)
            pg.wait_for_function("document.getElementById('su-err').textContent.includes('cannot be used')")
            need(regen_calls() == before, "a recovery code must not even be sent to the regenerate endpoint")
            need(codes_a[1] not in pg.inner_text("#su-err") and pg.locator("#totp-recovery").is_hidden(), "the refusal must not echo the code or show codes")
            # 7. correct authentication: a NEW set is shown once, the old set is dead (attempt 5)
            with pg.expect_response(lambda r: r.url.endswith("/admin/totp/recovery/regenerate") and r.request.method == "POST" and r.status == 200) as regen:
                dialog_submit(pyotp.TOTP(secret).now())
            need("no-store" in (regen.value.headers.get("cache-control") or ""), "the regenerate response must be no-store")
            codes_b = regen.value.json().get("recovery_codes") or []
            pg.wait_for_selector("#totp-recovery:not([hidden])"); pg.wait_for_selector("#stepup:not([open])", state="attached")
            shown = on_screen()
            need(shown == codes_b and len(set(shown)) == 10 and not set(shown) & set(codes_a), "the NEW set (10, all different from the old) must be listed")
            need("NEW" in pg.inner_text("#recovery-heading") and "Every previous recovery code no longer works" in pg.inner_text("#totp-recovery"), "the new-set warning must say that the previous codes are invalid")
            need("will not be shown again" in pg.inner_text("#totp-recovery .totp-recovery-warning"), "the save-now warning must repeat for the new set")
            need(count() == "10", f"count after regeneration should be 10, saw {count()!r}")
            blob = storage_blob()
            need(not any(v in blob for c in codes_b for v in variants(c)) and not SHAPE_RE.search(blob), "new codes found in browser storage/cookies")
            pg.check("#recovery-ack"); pg.click("#recovery-done")
            need(pg.locator("#totp-recovery").is_hidden() and len(on_screen()) == 0, "the new codes must be removed after acknowledgement")
            # old codes are dead (attempt 6, must not echo), a new code works (attempt 7)
            open_export()
            dialog_submit(codes_a[2])
            err = dialog_error()
            need(codes_a[2] not in err and codes_a[2].replace("-", "") not in err and "ABCD" not in err, "an error must not echo the submitted recovery code")
            need(pg.locator("#stepup[open]").count() == 1, "an old recovery code must be refused and the dialog must stay open")
            try:
                with pg.expect_download(timeout=10000):
                    dialog_submit(codes_b[0])
                pg.wait_for_selector("#stepup:not([open])", state="attached")
            except Exception as exc:  # noqa: BLE001
                problems.append(f"a code from the new set was refused ({type(exc).__name__}): {pg.inner_text('#su-err')[:80]}")
                if pg.locator("#stepup[open]").count(): dialog_cancel()
            reload_admin()
            need(count() == "9", f"count after using one new code should be 9, saw {count()!r}")
            need(pg.locator("#totp-recovery").is_hidden() and not SHAPE_RE.search(body_text()), "no codes after the final reload")

            # payload shapes of the real requests: exactly ONE kind of code per request, a recovery code never goes to regenerate
            shapes = {}
            for endpoint, keys in posts: shapes.setdefault(endpoint, {}).setdefault(keys, 0); shapes[endpoint][keys] += 1
            need(set(shapes.get("enroll/start", {})) == {("password",)}, f"enroll/start payloads: {shapes.get('enroll/start')}")
            need(set(shapes.get("enroll/confirm", {})) == {("code",)}, f"enroll/confirm payloads: {shapes.get('enroll/confirm')}")
            need(shapes.get("recovery/regenerate") == {("code", "password"): 3}, f"regenerate must send code+password only, 3 requests (wrong password, wrong code, correct), saw {shapes.get('recovery/regenerate')}")
            need(shapes.get("stepup") == {("action", "recovery_code"): 3, ("action", "code"): 1}, f"stepup payloads: {shapes.get('stepup')}")
            need(not any(keys and "code" in keys and "recovery_code" in keys for _, keys in posts), "a request carried BOTH code and recovery_code")
            print("NOTE: request payload shapes (keys only):", json.dumps({e: {"+".join(k): n for k, n in v.items()} for e, v in shapes.items()}, sort_keys=True))

            # 9. nothing leaked anywhere
            everything = codes_a + codes_b
            blob = storage_blob()
            need(not any(v in blob for c in everything for v in variants(c)) and not SHAPE_RE.search(blob), "codes in browser storage or cookies at the end")
            need(not any(v in " ".join(console) for c in everything for v in variants(c)), "codes in the browser console")
            need(not any(v in " ".join(urls) for c in everything for v in variants(c)), "codes in a request URL")
            need(not page_errors, f"page errors: {page_errors[:2]}")
            need(pg.evaluate("window.__csp") == [], f"CSP violations: {pg.evaluate('window.__csp')}")
            b.close()
    finally:
        srv.terminate()
        try: srv.wait(10)
        except Exception: srv.kill()
    logged = server_log.read_text(errors="replace")
    need(len(codes_a) == 10 and len(codes_b) == 10, "both sets of 10 codes must have been captured")
    for c in codes_a + codes_b:
        need(not any(v in logged for v in variants(c)), "a recovery code appears in the server's own output")
    need(secret != "" and secret not in logged and ADMIN_PW not in logged, "the TOTP secret or the password appears in the server's output")
    for x in problems: print("PROBLEM:", x)
    print("admin_totp_recovery:", "FAIL" if problems else "OK")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
