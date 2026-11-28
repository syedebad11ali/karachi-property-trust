"""G6 final: the global footer and the eight information pages in a real browser (Playwright + Chromium; throwaway database). Run:
    python tests/browser/info_pages_test.py

Two servers are started: one with NO contact details configured (the default: nothing may be invented) and one with details configured,
including hostile text. Proves, for every page: 200 and title, one h1, a contentinfo footer with the current year and working links, no CSP
violation / page error / console error / failed request, no horizontal scrolling at 375 px, a visible keyboard focus and skip link; plus the
FAQ accordion, the four flowcharts (visible, keyboard-scrollable on mobile), the contact page both unconfigured and configured, hostile
configured text staying inert, and the footer in the signed-in app shell and on the privacy and 404 pages.
Nothing is skipped silently: a missing element raises and fails the run."""
import datetime
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from playwright.sync_api import sync_playwright
sys.path.insert(0, str(Path(__file__).resolve().parent / "support"))
from session_entry import dismiss_consent, enter_as_user  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PAGES = ["about-us", "about-app", "security", "cookies", "terms", "help", "faq", "contact"]
HOOK = """() => { window.__csp = []; document.addEventListener('securitypolicyviolation', (e) => window.__csp.push(e.effectiveDirective + ' ' + e.blockedURI)); }"""
CONFIG = {"CONTACT_EMAIL": "hello@example.com", "KPT_SUPPORT_EMAIL": "support@example.org", "KPT_DEVELOPER_EMAIL": "not-an-email",
          "KPT_DEVELOPER_NAME": "<img src=x onerror=window.__pwned=1>", "KPT_DEVELOPER_ROLE": "Engineer", "KPT_DEVELOPER_BIO": "Builds KPT.",
          "KPT_GITHUB_URL": "https://github.com/example/repo", "KPT_DEVELOPER_PROFILE_URL": "javascript:alert(1)"}
EMPTY = {k: "" for k in CONFIG}
# Third-party hosts the app shell and sign-in pages reach for (fonts, CDN scripts, Google sign-in) that cannot be reached when the machine is offline.
# Only these hosts may fail; any other failed request or console error fails the run. The information pages themselves load nothing external.
OFFLINE_THIRD_PARTY_HOSTS = {"fonts.googleapis.com", "fonts.gstatic.com", "cdn.jsdelivr.net", "cdnjs.cloudflare.com", "accounts.google.com", "www.gstatic.com", "unpkg.com"}
seen_offline = set()
expect_404 = [False]   # True only while the test deliberately opens a page that does not exist


def host_of(url):
    return re.sub(r"^https?://([^/:]+).*$", r"\1", url or "")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


def start(extra):
    port = free_port()
    env = {**os.environ, "PORT": str(port), "COOKIE_SECURE": "0", "GUEST_MAX_ACTIVE_PER_IP": "1000", "LOCAL_DB_PATH": str(Path(tempfile.mkdtemp()) / "t.sqlite3"),
           "APP_ENV": "development", "RATE_LIMIT_PER_MIN": "1000", "LOGIN_RATE_LIMIT_PER_MIN": "1000", **extra}
    srv = subprocess.Popen([sys.executable, "-m", "backend.app"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try: socket.create_connection(("127.0.0.1", port), 0.2).close(); break
        except OSError: time.sleep(0.25)
    return srv, f"http://127.0.0.1:{port}"


def main() -> int:
    failures, passed = [], [0]
    problems = {"page": [], "console": [], "failed": []}

    def check(ok, what):
        print(("PASS " if ok else "FAIL ") + what)
        if ok: passed[0] += 1
        else: failures.append(what)

    srv1, base1 = start(EMPTY)
    srv2, base2 = start(CONFIG)
    year = str(datetime.date.today().year)
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()

            def new_page(width=1280, height=900):
                ctx = b.new_context(viewport={"width": width, "height": height})
                pg = ctx.new_page(); pg.add_init_script("(" + HOOK + ")()")
                pg.on("pageerror", lambda e: problems["page"].append(str(e)[:160]))
                def on_console(m):
                    if m.type != "error": return
                    host = host_of((m.location or {}).get("url", ""))
                    if "Failed to load resource" in m.text and re.search(r"ERR_(NAME_NOT_RESOLVED|INTERNET_DISCONNECTED|CONNECTION_\w+)", m.text) and host in OFFLINE_THIRD_PARTY_HOSTS:
                        seen_offline.add(host); return   # the tolerated offline hosts below, matched by the failing URL's host; nothing else
                    if expect_404[0] and "status of 404" in m.text: return   # the intended 404 of the not-found check
                    problems["console"].append(m.text[:160])
                def on_failed(r):
                    host = host_of(r.url)
                    if host in OFFLINE_THIRD_PARTY_HOSTS: seen_offline.add(host)
                    else: problems["failed"].append(f"{r.resource_type} {r.url[:70]} {r.failure}")
                pg.on("console", on_console)
                pg.on("requestfailed", on_failed)
                return pg

            # ---- 1. every page, desktop and mobile, nothing configured ----------------------------------------------------------------
            for width, label in ((1280, "desktop"), (375, "mobile")):
                pg = new_page(width)
                for slug in PAGES + ["privacy"]:
                    r = pg.goto(f"{base1}/{slug}"); pg.wait_for_selector("#site-footer .kpt-footer-inner", timeout=8000)
                    check(r.status == 200 and "Karachi Property Trust" in pg.title(), f"{label} /{slug}: loads with a title")
                    check(pg.locator("h1").count() == 1 and pg.locator("h1").is_visible(), f"{label} /{slug}: one visible h1")
                    foot = pg.locator("#site-footer")
                    check(foot.get_attribute("role") == "contentinfo" and f"© {year} Karachi Property Trust. All rights reserved." in foot.inner_text(), f"{label} /{slug}: footer landmark with the current year")
                    check(pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"), f"{label} /{slug}: no horizontal scrolling")
                    check(pg.evaluate("() => window.__csp") == [], f"{label} /{slug}: no CSP violation")
                    check(pg.locator("#site-footer .kpt-footer-col").count() == 4 and pg.locator("#site-footer nav").count() == 3, f"{label} /{slug}: footer has four columns")
                pg.context.close()

            # ---- 2. footer links all resolve (desktop) ---------------------------------------------------------------------------------
            pg = new_page(); pg.goto(f"{base1}/about-us"); pg.wait_for_selector("#site-footer .kpt-footer-inner")
            hrefs = sorted(set(pg.eval_on_selector_all("#site-footer a[href]", "els => els.map(e => e.getAttribute('href'))")))
            bad = []
            for href in hrefs:
                path = href.split("#")[0] or "/"
                status = pg.evaluate("async (u) => { const r = await fetch(u, {redirect: 'follow'}); await r.arrayBuffer(); return r.status; }", path)
                if status != 200: bad.append((href, status))
            check(len(hrefs) >= 15 and not bad, f"footer: all {len(hrefs)} distinct link targets answer 200" + (f" (bad: {bad})" if bad else ""))
            for wanted in ("About Us", "About the App", "Security", "Privacy Policy", "Cookie Policy", "Terms of Use", "FAQ", "Help & Support", "Contact Us"):
                check(pg.locator("#site-footer a", has_text=wanted).count() >= 1, f"footer: link '{wanted}'")
            check(pg.locator("#site-footer a", has_text="GitHub").count() == 0, "footer: no GitHub link when none is configured")
            check("do not guarantee legal title, ownership, document authenticity, or market value" in pg.locator("#site-footer").inner_text(), "footer: property disclaimer")

            # ---- 3. keyboard: skip link, visible focus, FAQ accordion -----------------------------------------------------------------
            pg.goto(f"{base1}/faq"); pg.wait_for_selector("#site-footer .kpt-footer-inner")
            pg.keyboard.press("Tab")
            check(pg.evaluate("() => document.activeElement.className === 'skip' && document.activeElement.getBoundingClientRect().left >= 0"), "keyboard: the first Tab stop is a visible skip link")
            pg.keyboard.press("Enter")
            check(pg.evaluate("() => location.hash === '#main'"), "keyboard: the skip link jumps to the main content")
            reached = False
            for _ in range(120):
                pg.keyboard.press("Tab")
                if pg.evaluate("() => !!document.activeElement.closest('#site-footer')"): reached = True; break
            check(reached and pg.evaluate("() => getComputedStyle(document.activeElement).outlineStyle !== 'none'"), "keyboard: a footer link receives a visible focus outline")
            first = pg.locator("details.qa").first
            check(pg.locator("details.qa").count() == 12 and not first.evaluate("e => e.open"), "faq: twelve questions, all closed at first")
            first.locator("summary").click()
            check(first.evaluate("e => e.open") and first.locator("p").is_visible(), "faq: clicking a question opens its answer")
            first.locator("summary").focus(); pg.keyboard.press("Space")
            check(not first.evaluate("e => e.open"), "faq: the keyboard closes it again")
            pg.context.close()

            # ---- 4. flowcharts ---------------------------------------------------------------------------------------------------------------
            pg = new_page(); pg.goto(f"{base1}/about-app"); pg.wait_for_selector("svg")
            check(pg.locator("figure.flow svg[role=img]").count() == 4 and all(pg.locator("figure.flow svg").nth(i).is_visible() for i in range(4)), "flowcharts: four visible SVG diagrams with role=img")
            check(all(pg.locator("figure.flow svg").nth(i).evaluate("e => e.getBoundingClientRect().height") > 300 for i in range(4)), "flowcharts: each diagram has a usable size on desktop")
            names = pg.eval_on_selector_all("figure.flow svg", "els => els.map(e => e.getAttribute('aria-labelledby'))")
            check(all(n and pg.evaluate("(ids) => ids.split(' ').every(i => !!document.getElementById(i))", n) for n in names), "flowcharts: titles and descriptions exist for screen readers")
            check(pg.evaluate("() => [...document.querySelectorAll('figure.flow text')].every(t => { const b = t.getBBox(); return b.width > 0; })"), "flowcharts: every label renders")
            texts = pg.eval_on_selector_all("figure.flow svg text", "els => els.map(e => e.textContent)")
            for needed in ("VERIFIED", "NOT VERIFIED", "UNABLE TO VERIFY", "Flask API (/api/v1)", "Report status: RESOLVED"):
                check(needed in texts, f"flowcharts: contains '{needed}'")
            pg.context.close()
            pg = new_page(375, 800); pg.goto(f"{base1}/about-app"); pg.wait_for_selector("svg")
            check(pg.evaluate("() => [...document.querySelectorAll('.flow-scroll')].every(s => s.scrollWidth > s.clientWidth)"), "flowcharts (mobile): wide diagrams scroll inside their own box")
            check(pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"), "flowcharts (mobile): the page itself does not scroll sideways")
            pg.locator(".flow-scroll").first.focus()
            check(pg.evaluate("() => document.activeElement.classList.contains('flow-scroll')"), "flowcharts (mobile): the scroll box takes keyboard focus")
            pg.context.close()

            # ---- 5. nothing configured: nothing invented -------------------------------------------------------------------------------
            pg = new_page(); pg.goto(f"{base1}/contact"); pg.wait_for_selector("#site-footer .kpt-footer-inner"); pg.wait_for_timeout(500)
            check(pg.locator("[data-when-unconfigured]").first.is_visible() and "Contact details have not been published yet" in pg.inner_text("main"), "unconfigured: the contact page says nothing is published")
            check(pg.locator("[data-contact-list]").is_hidden() and pg.locator("a[href^='mailto:']").count() == 0, "unconfigured: no contact list and no mailto link anywhere")
            pg.goto(f"{base1}/about-us"); pg.wait_for_timeout(500)
            check("developer profile has not been published yet" in pg.inner_text("main") and pg.locator("[data-site-row][hidden]").count() >= 6, "unconfigured: About Us hides every developer field and says so")
            pg.context.close()

            # ---- 6. configured: valid values shown, invalid ones dropped, hostile text inert ----------------------------------------------
            pg = new_page(); pg.goto(f"{base2}/contact"); pg.wait_for_selector("[data-contact-list] li", timeout=8000)
            mails = pg.eval_on_selector_all("a[href^='mailto:']", "els => els.map(e => e.getAttribute('href'))")
            check(sorted(set(mails)) == ["mailto:hello@example.com", "mailto:support@example.org"], f"configured: only the two valid emails are linked ({sorted(set(mails))})")
            check(pg.locator("[data-when-unconfigured]").first.is_hidden(), "configured: the 'not published' notice is hidden")
            check(pg.locator("main a[href*='github.com']").count() == 1 and pg.locator("a[href^='javascript:']").count() == 0, "configured: GitHub linked, the javascript: profile URL dropped")
            check(pg.locator("#site-footer a", has_text="GitHub").count() == 1, "configured: the footer shows the GitHub link")
            pg.goto(f"{base2}/about-us"); pg.wait_for_selector("[data-site-field='developer_name']:not([hidden])", timeout=8000)
            check(pg.locator("[data-site-field='developer_name']").inner_text() == "<img src=x onerror=window.__pwned=1>", "configured: hostile developer name is shown as literal text")
            check(pg.locator("main img[src='x']").count() == 0 and pg.evaluate("() => window.__pwned === undefined"), "configured: hostile text created no element and ran no script")
            check(pg.locator("[data-site-field='developer_role']").inner_text() == "Engineer" and pg.locator("a[data-site-link='developer_email']").is_hidden(), "configured: valid role shown, invalid developer email hidden")
            check(pg.evaluate("() => window.__csp") == [], "configured: no CSP violation")
            pg.context.close()

            # ---- 7. footer in the signed-in app shell, privacy and 404 -------------------------------------------------------------------
            pg = new_page(); enter_as_user(pg, base1); pg.wait_for_selector("#app *", state="attached"); pg.goto(base1 + "/"); pg.wait_for_selector("#site-footer .kpt-footer-inner", timeout=8000); dismiss_consent(pg)
            check(f"© {year} Karachi Property Trust" in pg.inner_text("#site-footer") and pg.locator("#site-footer a", has_text="About the App").count() >= 1, "app shell: the global footer appears on the signed-in home page")
            check(pg.evaluate("() => window.__csp") == [], "app shell: no CSP violation with the footer")
            pg.locator("#site-footer a", has_text="Terms of Use").click(); pg.wait_for_selector("h1")
            check(pg.url.endswith("/terms") and pg.locator("h1").inner_text() == "Terms of Use", "app shell: a footer link opens the Terms page")
            pg.context.close()
            pg = new_page(); expect_404[0] = True; r = pg.goto(base1 + "/no-such-page"); pg.wait_for_selector("#site-footer .kpt-footer-inner", timeout=8000); expect_404[0] = False
            check(r.status == 404 and pg.locator("#site-footer").count() == 1, "404 page: still has the footer")
            pg.goto(base1 + "/privacy"); pg.wait_for_selector("#h-policy")
            check("Draft for owner and legal review" in pg.inner_text("#h-policy + .card") and pg.locator("#site-footer .kpt-footer-inner").count() == 1, "privacy: the data-handling policy section and the footer are present")
            pg.context.close()
            b.close()

        check(not problems["page"], "no uncaught page errors" + (": " + "; ".join(problems["page"][:3]) if problems["page"] else ""))
        check(not problems["console"], "no console errors" + (": " + "; ".join(problems["console"][:3]) if problems["console"] else ""))
        print("tolerated offline third-party hosts seen:", sorted(seen_offline) or "none")
        check(not problems["failed"], "no failed network requests" + (": " + "; ".join(problems["failed"][:3]) if problems["failed"] else ""))
    finally:
        for s in (srv1, srv2):
            s.terminate()
            try: s.wait(timeout=5)
            except Exception: s.kill()  # noqa: BLE001
    print(f"{passed[0]} passed, {len(failures)} failed")
    if failures:
        print("info_pages_test FAILED"); return 1
    print("info_pages_test OK"); return 0


if __name__ == "__main__":
    sys.exit(main())
