"""Browser test: four edge cases of the admin recovery-code UI that the main test (admin_totp_recovery_test.py) does not exercise. Run:
    python tests/browser/admin_totp_recovery_edge_test.py

1. CLIPBOARD FALLBACK: clipboard access denied / absent -> the list is selected, the instructions say how to copy by hand (and copying by hand works), nothing is
   written to the clipboard by the page, and the codes are neither hidden nor lost (a later copy still works).
2. BACK / FORWARD with an UNACKNOWLEDGED panel, in REAL Chromium with the back/forward cache enabled (Playwright switches it off by default; a control page proves it
   is active, otherwise this part reports NOT TESTED). Plaintext codes must never reappear. Chromium's own reasons are printed.
3. safeError: a (simulated) server error that echoes the submitted TOTP or recovery code, exactly or normalised (case, hyphens, spaces), must never be shown: the
   dialogs, the regenerate dialog and the enrolment-confirm message show a generic text instead; an error that does not echo is still shown as is.
4. PERSISTENCE: localStorage, sessionStorage, cookies, IndexedDB (in-page dump and Playwright's own storage_state), the Cache API and service-worker registrations are
   inspected while the codes are displayed, after hiding, and after a reload. The inspector is proven first with a canary planted in every store.
No TOTP wait is needed (two throwaway servers). Not part of `npm run test:all` (needs a browser)."""
import json, os, re, socket, subprocess, sys, tempfile, time
from contextlib import contextmanager
from pathlib import Path
import pyotp
from cryptography.fernet import Fernet
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright
sys.path.insert(0, str(Path(__file__).resolve().parent / "support"))
from session_entry import dismiss_consent  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ADMIN_PW = "Throwaway-Admin-Pw-2468!"
SHAPE = re.compile(r"[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}")
GENERIC = "That code was not accepted."
BF_FLAG = "--disable-back-forward-cache"
problems, notes = [], []
LAST_LOG = {}
ERROR_TEXT_JS = (ROOT / "frontend/js/admin/error-text.js").read_text(encoding="utf-8")
# The fixed wording of frontend/js/admin/error-text.js. Each string is checked to exist in that file (drift guard), so the expectations cannot silently diverge.
MSG = {
    "rate": "Too many attempts. Wait a few minutes and try again.",
    "failure": "That could not be completed. Please try again.",
    "stepup_invalid": GENERIC,
    "disable_invalid": GENERIC,
    "enroll_invalid": "That code is not valid. Check the time on your device and try again.",
    "regenerate_invalid": "That code was not accepted. Enter the current 6-digit code from your authenticator app.",
    "reauth": "Your password was not accepted.",
    "not_active": "Two-factor authentication is not turned on.",
}


def norm(text):
    return re.sub(r"[^0-9a-z]", "", str(text).lower())


def echoes(text, typed):
    """True if `text` contains the typed value in ANY typing variant (case, spaces, hyphens)."""
    n = norm(typed)
    return len(n) >= 6 and n in norm(text)


def on_page(page_text, typed):
    """The typed value anywhere on the page. A 6-digit code is matched with digit boundaries so unrelated numbers on the page do not count."""
    n = norm(typed)
    if len(n) >= 16: return n in norm(page_text)
    return typed in page_text or re.search(rf"(?<![0-9]){re.escape(n)}(?![0-9])", page_text) is not None


def check_no_echo(pg, label, typed):
    """The typed value must be in none of: the dialog error, the status line, the dialog text, the whole page."""
    for where, text in (("#su-err", pg.text_content("#su-err") or ""), ("#msg", pg.text_content("#msg") or ""), ("#stepup", pg.text_content("#stepup") or "")):
        need(not echoes(text, typed), f"[3 safeError] {where} echoed the submitted value ({label}): {text[:90]!r}")
    need(not on_page(pg.inner_text("body"), typed), f"[3 safeError] the submitted value is on the page ({label})")


def need(cond, what):
    if not cond: problems.append(what)


def wait_shown(pg, selector, label, timeout=8000):
    """Wait for text to appear in `selector`. Silence is reported as a FAILURE with a precise label: it must not become a generic 30 s timeout that aborts the run
    and discards every finding collected before it (that is what happened when the aborted-request case met code that has no fallback for a thrown error)."""
    try:
        pg.wait_for_selector(f"{selector}:not(:empty)", timeout=timeout)
    except PlaywrightTimeout:
        problems.append(f"[3 safeError] nothing was displayed in {selector} within {timeout // 1000}s ({label}): the UI is silent on this error")
        return False
    return True


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


@contextmanager
def server():
    port, tmp = free_port(), Path(tempfile.mkdtemp())
    env = {**os.environ, "PORT": str(port), "COOKIE_SECURE": "0", "GUEST_MAX_ACTIVE_PER_IP": "1000", "LOCAL_DB_PATH": str(tmp / "t.sqlite3"), "APP_ENV": "development",
           "ADMIN_001_PASSWORD": ADMIN_PW, "TOTP_ENCRYPTION_KEY": Fernet.generate_key().decode(), "PYTHONUNBUFFERED": "1",
           "LOGIN_RATE_LIMIT_PER_MIN": "100", "RATE_LIMIT_PER_MIN": "1000"}
    proc = subprocess.Popen([sys.executable, "-m", "backend.app"], cwd=ROOT, env=env, stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    LAST_LOG["path"] = tmp / "server.log"
    try:
        for _ in range(60):
            try: socket.create_connection(("127.0.0.1", port), 0.2).close(); break
            except OSError: time.sleep(0.25)
        yield f"http://127.0.0.1:{port}"
    finally:
        proc.terminate()
        try: proc.wait(10)
        except Exception: proc.kill()


def variants(code):
    return {code, code.replace("-", ""), code.lower(), code.replace("-", "").lower(), " ".join(code.split("-"))}


def login(pg, base):
    pg.goto(f"{base}/login"); pg.wait_for_selector("#form-login")
    pg.fill("#login-id", "admin_001"); pg.fill("#login-pw", ADMIN_PW); pg.click("#form-login button[type=submit]")
    pg.wait_for_url(f"{base}/admin", wait_until="commit"); pg.wait_for_selector("#users tbody tr"); dismiss_consent(pg, wait_ms=3000)


def start_enrolment(pg):
    pg.fill("#reauth", ADMIN_PW)
    with pg.expect_response(lambda r: r.url.endswith("/admin/totp/enroll/start") and r.request.method == "POST") as started:
        pg.click("#totp-start")
    secret = started.value.json()["secret"]
    pg.wait_for_selector("#totp-enroll:not([hidden])")
    return secret


def codes_on_screen(pg):
    return pg.eval_on_selector_all("#totp-recovery-list li code", "els => els.map(e => e.textContent)")


# --------------------------------------------------------------------------------------------------------------------------------------------------------------
# storage inspector (runs in the page): every same-origin persistence mechanism, returned as one JSON string
INSPECT = """async () => {
  const out = {local: {}, session: {}, cookie: document.cookie, idb: {}, caches: {}, sw: null, api: {idb: !!indexedDB.databases, caches: !!window.caches, sw: !!navigator.serviceWorker}};
  for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); out.local[k] = localStorage.getItem(k); }
  for (let i = 0; i < sessionStorage.length; i++) { const k = sessionStorage.key(i); out.session[k] = sessionStorage.getItem(k); }
  const dump = (name) => new Promise((resolve) => {
    const rq = indexedDB.open(name);
    rq.onerror = () => resolve({error: String(rq.error)});
    rq.onsuccess = async () => {
      const db = rq.result, res = {};
      for (const store of Array.from(db.objectStoreNames)) {
        res[store] = await new Promise((ok) => { const g = db.transaction(store).objectStore(store).getAll(); g.onsuccess = () => ok(g.result); g.onerror = () => ok([String(g.error)]); });
      }
      db.close(); resolve(res);
    };
  });
  if (indexedDB.databases) for (const d of await indexedDB.databases()) out.idb[d.name] = await dump(d.name);
  if (window.caches) for (const name of await caches.keys()) {
    const c = await caches.open(name); out.caches[name] = [];
    for (const req of await c.keys()) { const resp = await c.match(req); out.caches[name].push({url: req.url, body: await resp.clone().text()}); }
  }
  if (navigator.serviceWorker) out.sw = (await navigator.serviceWorker.getRegistrations()).map((r) => ({scope: r.scope, script: (r.active || r.waiting || r.installing || {}).scriptURL || null}));
  return JSON.stringify(out);
}"""
PLANT = """async (canary) => {
  localStorage.setItem('kpt_canary', canary); sessionStorage.setItem('kpt_canary', canary); document.cookie = 'kpt_canary=' + canary + '; path=/';
  await new Promise((ok, no) => { const rq = indexedDB.open('kpt_canary_db', 1); rq.onupgradeneeded = () => rq.result.createObjectStore('s'); rq.onsuccess = () => { const tx = rq.result.transaction('s', 'readwrite'); tx.objectStore('s').put(canary, 'k'); tx.oncomplete = () => { rq.result.close(); ok(); }; }; rq.onerror = () => no(rq.error); });
  const c = await caches.open('kpt_canary_cache'); await c.put('/kpt-canary', new Response(canary));
}"""
CLEAN = """async () => {
  localStorage.removeItem('kpt_canary'); sessionStorage.removeItem('kpt_canary'); document.cookie = 'kpt_canary=; path=/; max-age=0';
  await new Promise((ok) => { const rq = indexedDB.deleteDatabase('kpt_canary_db'); rq.onsuccess = rq.onerror = rq.onblocked = () => ok(); });
  await caches.delete('kpt_canary_cache');
  for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister();
}"""


def scan(pg, ctx, label, codes, extra=()):
    """Inspect every store; no code (any typing variant), no value typed into a code field, and no code-shaped string may be in any of them."""
    blob = pg.evaluate(INSPECT) + json.dumps(ctx.cookies()) + json.dumps(ctx.storage_state(indexed_db=True))
    hit = [c for c in list(codes) + list(extra) for v in variants(c) if v in blob]
    need(not hit and not SHAPE.search(blob), f"[4 persistence] a recovery code was found in browser storage ({label})")
    parsed = json.loads(pg.evaluate(INSPECT))
    need(parsed["sw"] == [], f"[4 persistence] the app must not register a service worker ({label}): {parsed['sw']}")
    return parsed


# --------------------------------------------------------------------------------------------------------------------------------------------------------------
def part_one(p):
    """default browser: scenarios 1 (clipboard), 3 (safeError) and 4 (persistence)."""
    with server() as base:
        b = p.chromium.launch()
        ctx = b.new_context(); ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
        ctx.add_init_script("""(() => { const c = navigator.clipboard; if (!c) return; const orig = c.writeText.bind(c);
            c.writeText = (t) => window.__denyClipboard ? (window.__clipboardDenials = (window.__clipboardDenials || 0) + 1, Promise.reject(new DOMException('denied by the test', 'NotAllowedError'))) : orig(t); })();""")
        pg = ctx.new_page(); pg.on("pageerror", lambda e: problems.append(f"page error: {str(e.stack)[:200]}")); console = []; pg.on("console", lambda m: console.append(m.text))
        login(pg, base)

        # ---- 4. prove the inspector first: a canary planted in EVERY store must be found, then removed --------------------------------------------------------
        canary = "KPT-CANARY-" + os.urandom(6).hex()
        pg.evaluate(PLANT, canary)
        found = pg.evaluate(INSPECT)
        for store, hint in (("local", '"kpt_canary"'), ("session", '"kpt_canary"'), ("idb", "kpt_canary_db"), ("caches", "kpt_canary_cache"), ("cookie", "kpt_canary=")):
            need(canary in json.dumps(json.loads(found)[store]) or hint in found, f"[4 inspector control] canary not found in {store}")
        need(canary in json.dumps(json.loads(found)["local"]) and canary in json.dumps(json.loads(found)["session"]) and canary in json.dumps(json.loads(found)["idb"])
             and canary in json.dumps(json.loads(found)["caches"]) and canary in json.loads(found)["cookie"], "[4 inspector control] the inspector missed a planted canary")
        need(canary in json.dumps(ctx.storage_state(indexed_db=True)), "[4 inspector control] Playwright's storage_state(indexed_db=True) missed the planted canary")
        # a real service worker, served from a CSP-free control page, proves the registration check can see one
        ctx.route("**/__sw_control.html", lambda r: r.fulfill(status=200, content_type="text/html", body="<!doctype html><title>sw control</title>"))
        ctx.route("**/__sw_control.js", lambda r: r.fulfill(status=200, content_type="text/javascript", body="self.addEventListener('fetch', () => {});"))
        sw_page = ctx.new_page(); sw_page.goto(f"{base}/__sw_control.html")
        try:
            sw_page.evaluate("async () => { await navigator.serviceWorker.register('/__sw_control.js', {scope: '/'}); await navigator.serviceWorker.ready; }")
            seen = json.loads(pg.evaluate(INSPECT))["sw"]
            need(len(seen) == 1, f"[4 inspector control] the service-worker check did not see a registered worker: {seen}")
            notes.append("4: inspector control OK for localStorage, sessionStorage, cookie, IndexedDB, Cache API and a real service-worker registration")
        except Exception as exc:  # noqa: BLE001
            notes.append(f"4: service-worker positive control could not run ({type(exc).__name__}); registrations are still inspected")
        sw_page.close()
        pg.evaluate(CLEAN); ctx.unroute("**/__sw_control.html"); ctx.unroute("**/__sw_control.js")
        clean = json.loads(pg.evaluate(INSPECT))
        need(canary not in json.dumps(clean) and clean["sw"] == [], "[4 inspector control] the canary / control worker was not cleaned up")

        # ---- 3c. enrolment confirm: a server error that echoes the typed TOTP code must not be shown (call() path) --------------------------------------------
        secret = start_enrolment(pg)
        wrong = "135790"

        CONFIRM = [  # (label, how the simulated server answers, HTTP status, error code, the fixed message the page must show)
            ("echo plus raw server text", lambda t: f"The code {t} was rejected. RAW-SERVER-TEXT-4410", 403, "invalid_code", MSG["enroll_invalid"]),
            ("error code is the prototype key 'constructor'", lambda t: f"Echo {t}", 403, "constructor", MSG["failure"]),
            ("HTML gateway page echoing the code", lambda t: f"<html>Bad gateway {t}</html>", 502, ("raw", "text/html"), MSG["failure"]),
            ("request aborted (network failure)", lambda t: "", 0, ("abort",), MSG["failure"]),
        ]
        cstate = {"i": 0}

        def confirm_handler(route):
            _label, echo, status, code, _expected = CONFIRM[cstate["i"]]
            typed = (route.request.post_data_json or {}).get("code", "")
            if isinstance(code, tuple) and code[0] == "abort":
                route.abort("failed"); return
            if isinstance(code, tuple):
                route.fulfill(status=status, content_type=code[1], body=echo(typed)); return
            route.fulfill(status=status, content_type="application/json", body=json.dumps({"error": echo(typed), "code": code}))
        pg.route("**/admin/totp/enroll/confirm", confirm_handler)
        for n, (label, _echo, status, code, expected) in enumerate(CONFIRM):
            cstate["i"] = n
            pg.evaluate("() => { document.getElementById('msg').textContent = ''; }")
            pg.fill("#totp-code", wrong); pg.click("#totp-confirm"); wait_shown(pg, "#msg", f"enrolment confirm: {label}")
            shown = pg.inner_text("#msg")
            check_no_echo(pg, f"enrolment confirm: {label}", wrong)
            need(shown == expected, f"[3 safeError] enrolment confirm ({label}, {status} {code}): expected {expected!r}, saw {shown!r}")
            need("RAW-SERVER-TEXT" not in pg.inner_text("body"), f"[3 safeError] raw server text was displayed for the enrolment confirmation ({label})")
        pg.unroute("**/admin/totp/enroll/confirm")
        pg.fill("#totp-code", pyotp.TOTP(secret).now())
        with pg.expect_response(lambda r: r.url.endswith("/admin/totp/enroll/confirm") and r.status == 200) as ok:
            pg.click("#totp-confirm")
        codes = ok.value.json()["recovery_codes"]
        pg.wait_for_selector("#totp-recovery:not([hidden])")
        need(len(codes) == 10 and codes_on_screen(pg) == codes, "setup: the 10 codes must be on screen after the real confirmation")

        # ---- 4. codes displayed ---------------------------------------------------------------------------------------------------------------------------
        scan(pg, ctx, "codes displayed", codes)

        # ---- 1. clipboard fallback ------------------------------------------------------------------------------------------------------------------------
        pg.evaluate("() => navigator.clipboard.writeText('SENTINEL-BEFORE')")
        pg.evaluate("() => { window.__denyClipboard = true; }")
        pg.click("#recovery-copy"); pg.wait_for_selector("#recovery-copy-status:not(:empty)")
        status = pg.inner_text("#recovery-copy-status")
        need(pg.evaluate("() => window.__clipboardDenials || 0") >= 1, "[1 clipboard] the simulated denial must really have happened (writeText was called and rejected)")
        need("Copying was blocked" in status and "selected" in status and "Ctrl+C" in status, f"[1 clipboard] the fallback must explain what happened and how to copy: {status!r}")
        need(not any(v in status for c in codes for v in variants(c)), "[1 clipboard] the status message must not contain codes")
        sel = pg.evaluate("() => { const s = window.getSelection(), l = document.getElementById('totp-recovery-list'); return {text: s.toString(), inList: s.rangeCount === 1 && l.contains(s.getRangeAt(0).commonAncestorContainer)}; }")
        need(sel["inList"] and all(c in sel["text"] for c in codes), "[1 clipboard] the fallback must select the whole recovery-code list")
        need(pg.evaluate("() => navigator.clipboard.readText()") == "SENTINEL-BEFORE", "[1 clipboard] a denied copy must not have written anything to the clipboard")
        need(codes_on_screen(pg) == codes and pg.locator("#totp-recovery").is_visible(), "[1 clipboard] the codes must stay visible and complete after a failed copy")
        need(pg.is_disabled("#recovery-done"), "[1 clipboard] a failed copy must not unlock or trigger hiding")
        pg.keyboard.press("Control+C")                                                    # what the instructions tell the admin to do
        by_hand = pg.evaluate("() => navigator.clipboard.readText()")
        if all(c in by_hand for c in codes): notes.append("1: copying by hand (Ctrl+C on the selected list) put all 10 codes on the clipboard")
        else: problems.append("[1 clipboard] Ctrl+C on the selected list did not copy the codes")
        pg.evaluate("() => { window.__denyClipboard = false; }")                          # access restored: the same codes can still be copied
        pg.click("#recovery-copy"); pg.wait_for_selector("#recovery-copy-status:has-text('Copied')")
        need(pg.evaluate("() => navigator.clipboard.readText()") == "\n".join(codes), "[1 clipboard] after access returns, copy must still give exactly the 10 codes (nothing was lost)")
        pg.evaluate("() => Object.defineProperty(navigator, 'clipboard', {configurable: true, get: () => undefined})")   # no Clipboard API at all (e.g. an insecure page)
        need(pg.evaluate("() => navigator.clipboard === undefined"), "[1 clipboard] the no-Clipboard-API variant must really have removed the API")
        pg.click("#recovery-copy"); pg.wait_for_selector("#recovery-copy-status:has-text('blocked')")
        need(codes_on_screen(pg) == codes, "[1 clipboard] the codes must survive a missing Clipboard API")
        sel2 = pg.evaluate("() => window.getSelection().toString()")
        need(all(c in sel2 for c in codes), "[1 clipboard] with no Clipboard API the list must still be selected")
        pg.evaluate("() => { delete navigator.clipboard; }")
        scan(pg, ctx, "after the clipboard fallback", codes)

        # ---- 4. hidden, then 3a/3b safeError in the dialogs ------------------------------------------------------------------------------------------------
        pg.check("#recovery-ack"); pg.click("#recovery-done")
        need(pg.locator("#totp-recovery").is_hidden() and not SHAPE.search(pg.inner_text("body")), "setup: codes must be hidden after acknowledgement")
        scan(pg, ctx, "codes hidden", codes)

        # (label, what the admin types, how the simulated server echoes it, HTTP status, error code, the fixed message the page must show)
        S = [
            ("TOTP code echoed exactly", "123456", lambda t: f"The code {t} is not valid.", 403, "invalid_code", MSG["stepup_invalid"]),
            ("TOTP typed with a space, echoed normalised", "123 456", lambda t: f"Invalid code {t.replace(' ', '')}.", 403, "invalid_code", MSG["stepup_invalid"]),
            ("TOTP inside JSON-like text", "654321", lambda t: 'Invalid input: {"code":"%s"}' % t, 400, "invalid_code", MSG["stepup_invalid"]),
            ("recovery code lower-case, echoed upper-case with hyphens", "abcd2345efgh6789", lambda t: "Unknown recovery code ABCD-2345-EFGH-6789.", 403, "invalid_code", MSG["stepup_invalid"]),
            ("recovery code with hyphens, echoed without", "ABCD-2345-EFGH-6789", lambda t: f"Bad code {t.replace('-', '')}.", 403, "invalid_code", MSG["stepup_invalid"]),
            ("recovery code with spaces, echoed lower-case with hyphens", "ABCD 2345 EFGH 6789", lambda t: "Rejected: abcd-2345-efgh-6789", 403, "invalid_code", MSG["stepup_invalid"]),
            ("rate limit (429) echoing a TOTP code", "246802", lambda t: f"Too many attempts for {t}", 429, "rate_limited", MSG["rate"]),
            ("server error (500) echoing a recovery code", "ABCD-2345-EFGH-6789", lambda t: f"Traceback: bad code {t}", 500, "internal_error", MSG["failure"]),
            ("password re-check failure echoing the TOTP code", "112358", lambda t: f"Password confirmation failed (code {t})", 403, "reauth_failed", MSG["reauth"]),
            ("two-factor not active, echoing a recovery code", "abcd2345efgh6789", lambda t: f"Not active for {t.upper()}", 409, "totp_not_active", MSG["not_active"]),
            ("no echo at all: raw server text must STILL not be shown", "ABCD-2345-EFGH-6789", lambda t: "RAW-SERVER-TEXT-7731 internal detail", 403, "invalid_code", MSG["stepup_invalid"]),
            # malformed or hostile responses must also end in a fixed message (never an inherited property, an object, or silence)
            ("error code is the prototype key 'constructor'", "123456", lambda t: f"Echo {t}", 403, "constructor", MSG["failure"]),
            ("error code is '__proto__'", "ABCD-2345-EFGH-6789", lambda t: f"Echo {t}", 403, "__proto__", MSG["failure"]),
            ("error code is 'toString'", "abcd2345efgh6789", lambda t: f"Echo {t}", 403, "toString", MSG["failure"]),
            ("HTML gateway page echoing the TOTP code", "123456", lambda t: f"<html><body>Bad gateway: {t}</body></html>", 502, ("raw", "text/html"), MSG["failure"]),
            ("JSON array body echoing a recovery code", "ABCD-2345-EFGH-6789", lambda t: json.dumps([t]), 400, ("raw", "application/json"), MSG["failure"]),
            ("error code is an object", "abcd2345efgh6789", lambda t: json.dumps({"error": t, "code": {"nested": t}}), 403, ("raw", "application/json"), MSG["failure"]),
            ("empty response body", "135790", lambda t: "", 500, ("raw", "application/json"), MSG["failure"]),
            ("request aborted (network failure)", "246802", lambda t: "", 0, ("abort",), MSG["failure"]),
        ]
        typed_values = sorted({t for _, t, *_ in S} | {"246810", "135790", wrong})

        def simulate(url_glob, cases, open_dialog, kind):
            """Fulfil `url_glob` with each simulated error in turn; the page must show the fixed message and never the typed value."""
            state = {"i": 0}

            def handler(route):
                body = route.request.post_data_json or {}
                typed = body.get("code") or body.get("recovery_code") or ""
                _label, _typed, echo, status, code, _expected = cases[state["i"]]
                if isinstance(code, tuple) and code[0] == "abort":          # the request itself fails (network error)
                    route.abort("failed"); return
                if isinstance(code, tuple):                                  # a body that is not the usual JSON error object
                    route.fulfill(status=status, content_type=code[1], body=echo(typed)); return
                route.fulfill(status=status, content_type="application/json", body=json.dumps({"error": echo(typed), "code": code}))
            pg.route(url_glob, handler)
            for n, (label, typed, _echo, status, code, expected) in enumerate(cases):
                state["i"] = n
                open_dialog()
                pg.fill("#su-code", typed); pg.click("#su-form button[type=submit]"); wait_shown(pg, "#su-err", f"{kind}: {label}")
                shown = pg.inner_text("#su-err")
                need(shown == expected, f"[3 safeError] {kind} dialog ({label}, {status} {code}): expected {expected!r}, saw {shown!r}")
                check_no_echo(pg, f"{kind}: {label}", typed)
                need("RAW-SERVER-TEXT" not in pg.inner_text("body"), f"[3 safeError] raw server text was displayed in the {kind} dialog ({label})")
                pg.click("#su-cancel"); pg.wait_for_selector("#stepup:not([open])", state="attached")
            pg.unroute(url_glob)

        def open_stepup():
            pg.click("#exportUsers"); pg.wait_for_selector("#stepup[open]")

        def open_regenerate():
            pg.fill("#reauth", ADMIN_PW); pg.click("#recovery-regen"); pg.wait_for_selector("#stepup[open]")

        def open_disable():
            pg.fill("#reauth", ADMIN_PW); pg.click("#totp-disable"); pg.wait_for_selector("#stepup[open]")

        simulate("**/admin/totp/stepup", S, open_stepup, "step-up")
        R = [  # regenerate takes the 6-digit code only
            ("TOTP echoed exactly", "246810", lambda t: f"Code {t} is wrong.", 403, "invalid_code", MSG["regenerate_invalid"]),
            ("429 echoing the TOTP code", "246810", lambda t: f"Too many for {t}", 429, "rate_limited", MSG["rate"]),
            ("reauth failure echoing the TOTP code", "246810", lambda t: f"Password failed; code {t} ignored", 403, "reauth_failed", MSG["reauth"]),
            ("raw text, no echo", "246810", lambda t: "RAW-SERVER-TEXT-5520", 500, "internal_error", MSG["failure"]),
            ("error code is the prototype key 'constructor'", "246810", lambda t: f"Echo {t}", 403, "constructor", MSG["failure"]),
            ("HTML gateway page echoing the code", "246810", lambda t: f"<html>{t}</html>", 502, ("raw", "text/html"), MSG["failure"]),
            ("request aborted (network failure)", "246810", lambda t: "", 0, ("abort",), MSG["failure"]),
        ]
        simulate("**/admin/totp/recovery/regenerate", R, open_regenerate, "regenerate")
        D = [  # disable accepts a 6-digit code or one recovery code
            ("recovery code echoed without hyphens", "ABCD-2345-EFGH-6789", lambda t: f"Bad {t.replace('-', '')}", 403, "invalid_code", MSG["disable_invalid"]),
            ("TOTP code echoed in a sentence", "135790", lambda t: f"We could not verify {t}.", 403, "invalid_code", MSG["disable_invalid"]),
            ("429 echoing a recovery code", "abcd2345efgh6789", lambda t: f"Slow down: {t.upper()}", 429, "rate_limited", MSG["rate"]),
            ("raw text, no echo", "135790", lambda t: "RAW-SERVER-TEXT-8863", 500, "internal_error", MSG["failure"]),
            ("error code is the prototype key 'toString'", "135790", lambda t: f"Echo {t}", 403, "toString", MSG["failure"]),
            ("HTML gateway page echoing a recovery code", "ABCD-2345-EFGH-6789", lambda t: f"<html>{t}</html>", 502, ("raw", "text/html"), MSG["failure"]),
            ("request aborted (network failure)", "135790", lambda t: "", 0, ("abort",), MSG["failure"]),
        ]
        simulate("**/admin/totp/disable", D, open_disable, "disable")
        need(all(text in ERROR_TEXT_JS for text in MSG.values()), "[3 safeError] an expected message is not in frontend/js/admin/error-text.js (the expectations drifted from the code)")
        scan(pg, ctx, "after the safeError simulations", codes, extra=typed_values)
        need(not any(v in " ".join(console) for c in list(codes) + typed_values for v in variants(c)), "[3 safeError] a code or a submitted value appeared in the browser console")
        two_factor = pg.inner_text("#totp-state")
        need("is on" in two_factor, f"setup: two-factor must still be on after the simulated disable failures (a mocked failure must not change state): {two_factor!r}")
        notes.append(f"3: {len(S) + len(R) + len(D)} simulated server errors in the step-up, regenerate and disable dialogs + {len(CONFIRM)} enrolment-confirm cases (status 400/403/409/429/500/502, malformed bodies, prototype-key and object error codes, aborted requests; TOTP and recovery codes echoed exactly and normalised): only fixed messages were shown, no typed value in the error, status line, dialog or page, console or storage")

        # ---- 4. after a reload ----------------------------------------------------------------------------------------------------------------------------
        pg.reload(); pg.wait_for_selector("#users tbody tr"); pg.wait_for_selector("#totp-state:not(:empty)")
        need(pg.locator("#totp-recovery").is_hidden() and not SHAPE.search(pg.inner_text("body")), "setup: a reload must not show codes")
        final = scan(pg, ctx, "after reload", codes, extra=typed_values)
        logged = LAST_LOG["path"].read_text(errors="replace")
        need(not any(v in logged for c in codes for v in variants(c)) and secret not in logged and ADMIN_PW not in logged, "[3 safeError] a recovery code, the TOTP secret or the password is in the server's own output")
        notes.append(f"4: inspected localStorage={list(final['local'])}, sessionStorage={list(final['session'])}, IndexedDB={list(final['idb'])}, Cache API={list(final['caches'])}, "
                     f"service workers={final['sw']} (the app stores none of its own; plus Playwright storage_state with IndexedDB)")
        b.close()


def part_two(p):
    """full Chromium with the back/forward cache ENABLED: scenario 2."""
    with server() as base:
        b = p.chromium.launch(channel="chromium", ignore_default_args=[BF_FLAG])
        ctx = b.new_context(); pg = ctx.new_page()
        cdp = ctx.new_cdp_session(pg); cdp.send("Page.enable"); reasons = []
        cdp.on("Page.backForwardCacheNotUsed", lambda e: reasons.append([r.get("reason") for r in (e.get("notRestoredExplanations") or [])]))
        login(pg, base)
        # control: an ordinary app page IS restored by Back, so the cache is really active in this browser
        pg.goto(f"{base}/"); pg.evaluate("window.__marker = 'control'"); pg.goto(f"{base}/chatbot-demo"); pg.go_back(wait_until="commit"); time.sleep(0.8)
        active = pg.evaluate("window.__marker") == "control"
        if not active:
            notes.append("2: NOT TESTED: the back/forward cache could not be activated in this browser (the control page was not restored)")
            b.close(); return
        notes.append("2: control OK: an ordinary page is restored from the back/forward cache in this Chromium, so the cache is active")
        pg.goto(f"{base}/"); pg.goto(f"{base}/admin"); pg.wait_for_selector("#users tbody tr")      # history: ... / , /admin
        secret = start_enrolment(pg)
        pg.fill("#totp-code", pyotp.TOTP(secret).now()); pg.click("#totp-confirm"); pg.wait_for_selector("#totp-recovery:not([hidden])")
        shown = codes_on_screen(pg)
        need(len(shown) == 10, "setup (back/forward): 10 codes must be on screen")
        pg.evaluate("window.__marker = 'admin-with-codes'")

        def landed(step):
            time.sleep(0.9)
            on_admin = pg.url.rstrip("/").endswith("/admin")
            info = pg.evaluate("() => ({marker: window.__marker || null, items: document.querySelectorAll('#totp-recovery-list li').length, panelHidden: document.getElementById('totp-recovery').hidden})") if on_admin else None
            restored = bool(info and info["marker"] == "admin-with-codes")
            if on_admin:
                need(info["items"] == 0 and info["panelHidden"], f"[2 back/forward] plaintext codes reappeared after {step}: {info}")
                need(not SHAPE.search(pg.inner_text("body")) and not any(v in pg.inner_text("body") for c in shown for v in variants(c)), f"[2 back/forward] code-shaped text on the page after {step}")
            notes.append(f"2: after {step}: on /admin={on_admin}, restored from the cache={restored}, codes visible={bool(info and info['items'])}, Chromium's reasons={reasons[-1] if reasons else '-'}")

        reasons.clear(); pg.go_back(wait_until="commit"); time.sleep(0.9)                  # leave /admin WITH the unacknowledged panel
        need(pg.url.rstrip("/") == base, f"setup (back/forward): Back from /admin should land on the home page, got {pg.url}")
        reasons.clear(); pg.go_forward(wait_until="commit"); landed("Forward onto /admin (it was left with the panel open)")
        pg.goto(f"{base}/chatbot-demo"); reasons.clear(); pg.go_back(wait_until="commit"); landed("Back onto /admin from another page")
        b.close()


def main() -> int:
    with sync_playwright() as p:
        for part in (part_one, part_two):
            try:
                part(p)
            except Exception as exc:  # noqa: BLE001 - keep and print the findings collected so far, then fail
                problems.append(f"test aborted in {part.__name__}: {type(exc).__name__}: {str(exc).splitlines()[0][:170]}")
    for x in notes: print("NOTE:", x)
    for x in problems: print("PROBLEM:", x)
    print("admin_totp_recovery_edge:", "FAIL" if problems else "OK")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
