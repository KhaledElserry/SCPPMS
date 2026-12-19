import re
"""OPTIONAL browser check of the web UI (real clicks in real Chrome).

Needs:  pip install playwright   and a Chrome/Chromium binary.
Run a *fresh* demo server first (the script changes data and moves the demo clock):

    python -m scppms.web --demo --db /tmp/ui.db --port 8765     # delete /tmp/ui.db beforehand
    python manual_tests/web_ui_flow.py [base_url] [chrome_path]

It walks AT-01/02/03/05/06/07/08/10/12/13/15/16 style flows through the UI and prints PASS/FAIL per check.
"""
import sys
from playwright.sync_api import sync_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
CHROME = sys.argv[2] if len(sys.argv) > 2 else None
errors, log = [], []
def ok(name, cond, extra=""):
    log.append((("PASS" if cond else "FAIL"), name, extra)); 
with sync_playwright() as p:
    b = p.chromium.launch(**({"executable_path": CHROME} if CHROME else {}), args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    pg.on("console", lambda m: errors.append(("console", m.type, m.text)) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errors.append(("pageerror", str(e))))
    def login(uid, pw=None):
        pg.goto(BASE + "/"); pg.evaluate("sessionStorage.clear()"); pg.goto(BASE + "/#/"); pg.reload(); pg.wait_for_timeout(300)
        pg.fill("input[autocomplete=username]", uid); pg.fill("input[type=password]", pw or uid)
        pg.click("form button[type=submit]"); pg.wait_for_timeout(700)
    def toast_text(): 
        pg.wait_for_timeout(500); return " | ".join(pg.locator(".toast").all_inner_texts())
    def clear_toasts(): pg.evaluate("document.querySelectorAll('.toast').forEach(t=>t.remove())")

    # wrong password
    pg.goto(BASE + "/"); pg.fill("input[autocomplete=username]", "S001"); pg.fill("input[type=password]", "nope")
    pg.click("form button[type=submit]"); pg.wait_for_timeout(400)
    ok("wrong password shows error", "Wrong user ID" in pg.inner_text("main"))

    # student applies, payment fails first (demo tool), retry
    login("S001")
    pg.click("summary:has-text('Demo tools')"); pg.click("button:has-text('Fail next payment')"); pg.wait_for_timeout(300); clear_toasts()
    pg.click("button:has-text('Pay EGP 500')"); t = toast_text()
    ok("failed payment toast", "Payment failed" in t, t)
    ok("pending permit card with retry", pg.locator("button:has-text('Retry payment')").count() == 1)
    clear_toasts(); pg.click("button:has-text('Retry payment')"); t = toast_text()
    ok("retry activates permit", "active" in t.lower(), t)
    ok("active permit shows 120 days", "120" in pg.inner_text(".big-num"), pg.inner_text(".big-num"))
    ok("renew disabled before window", pg.locator("button:has-text('Renew')").is_disabled())
    pg.screenshot(path="/tmp/03_active_permit.png")

    # zone rule through the UI is impossible (only own zones offered) -> check options by role
    # gate simulator
    pg.goto(BASE + "/#/gate"); pg.wait_for_timeout(500)
    pg.select_option("select >> nth=0", "G-STU-IN"); pg.fill("#gin", "cai1234"); pg.click("button:has-text('Send to gate')"); pg.wait_for_timeout(500)
    ok("gate grants entry", "Gate open" in pg.inner_text(".verdict"), pg.inner_text(".verdict"))
    ok("barrier raised", pg.locator(".gate.open").count() == 1)
    pg.screenshot(path="/tmp/04_gate_open.png")
    pg.click("button:has-text('Send to gate')"); pg.wait_for_timeout(500)
    ok("anti-passback denies 2nd entry", "anti-passback" in pg.inner_text(".verdict"), pg.inner_text(".verdict"))
    ok("header bays updated (1 busy)", pg.locator("#lots .bay.busy").count() == 1, str(pg.locator("#lots .bay.busy").count()))
    pg.fill("#gin", "ZZZ999"); pg.click("button:has-text('Send to gate')"); pg.wait_for_timeout(400)
    ok("unknown plate denied", "No valid permit" in pg.inner_text(".verdict"))

    # officer: lookup + citation (V04 300)
    login("P001")
    pg.click("a:has-text('Plate check')"); pg.fill("input[required]", "CAI1234"); pg.click("button:has-text('Look up')"); pg.wait_for_timeout(500)
    ok("plate lookup shows ACTIVE", "Active" in pg.inner_text("main"), pg.inner_text("main")[:150].replace("\n"," "))
    pg.click("a:has-text('Issue citation') >> nth=-1"); pg.wait_for_timeout(300)
    pg.select_option("select", "V04"); pg.fill("input[placeholder^='e.g. Lot']", "Lot A row 2")
    pg.click("form button[type=submit]"); t = toast_text(); ok("blank photo is blocked by form (no toast)", "issued" not in t.lower())
    pg.fill("input[placeholder^='e.g. IMG']", "IMG_1.jpg"); pg.click("form button[type=submit]"); t = toast_text()
    ok("citation issued 300", "EGP 300" in t, t)

    # student pays/appeals
    login("S001"); pg.click("a:has-text('Fines')"); pg.wait_for_timeout(500)
    ok("fine visible", "Disabled or reserved stall" in pg.inner_text("main"))
    pg.click("button:has-text('Appeal this fine')"); pg.fill("textarea", "<img src=x onerror=alert(1)> I had a permit"); pg.click("form button:has-text('Send appeal')"); t = toast_text()
    ok("appeal sent", "Appeal sent" in t, t)
    ok("no pay button while under appeal", pg.locator("button:has-text('Pay EGP')").count() == 0)
    ok("xss text shown literally", "<img src=x" in pg.inner_text("main") and pg.locator("main img").count() == 0)
    # admin decides
    login("A001"); pg.wait_for_timeout(300)
    ok("admin lands on appeals", "Appeals" in pg.inner_text("main h2"))
    pg.click("button:has-text('Uphold fine')"); pg.click("button:has-text('Confirm: uphold')"); t = toast_text()
    ok("appeal upheld", "upheld" in t.lower(), t); pg.screenshot(path="/tmp/05_admin_appeals.png")
    pg.goto(BASE + "/#/home"); pg.wait_for_timeout(500); ok("admin cannot open student page (redirect)", pg.url.endswith("#/appeals"), pg.url)
    # student pays
    login("S001"); pg.click("a:has-text('Fines')"); pg.wait_for_timeout(400); clear_toasts()
    pg.click("button:has-text('Pay EGP 300')"); t = toast_text(); ok("fine paid", "Paid EGP 300" in t, t)

    # visitor pass by staff then QR at gate by visitor flow
    login("T001"); pg.click("a:has-text('Visitor passes')"); pg.wait_for_timeout(400)
    pg.fill("form input >> nth=0", "Karim"); pg.fill("input[type=tel]", "01000000000"); pg.fill("form input >> nth=2", "CAI7777")
    pg.click("button:has-text('Request pass')"); t = toast_text(); ok("pass approved", "approved" in t.lower(), t)
    pg.click("button:has-text('Show QR')"); pg.wait_for_timeout(600)
    tok = pg.text_content(".token"); ok("QR token shown", re.match(r"^[0-9a-f-]{36}\.\d+\.[0-9a-f]{16}$", tok) is not None, tok)
    pg.screenshot(path="/tmp/06_qr.png")
    pg.click("dialog button:has-text('Close')"); ok("dialog closes", pg.locator("dialog[open]").count() == 0)
    pg.goto(BASE + "/#/gate"); pg.wait_for_timeout(400)
    pg.select_option("select >> nth=0", "G-VIS-IN"); pg.click("button:has-text('QR scanner')"); pg.fill("#gin", tok); pg.click("button:has-text('Send to gate')"); pg.wait_for_timeout(500)
    ok("QR grants visitor entry", "Gate open" in pg.inner_text(".verdict"), pg.inner_text(".verdict"))

    # time machine: renew window (permit 120d -> advance 106d => 14 days left)
    login("S001"); pg.click("summary:has-text('Demo tools')"); pg.click("button:has-text('+106 days')"); pg.wait_for_timeout(700)
    ok("renew enabled after time skip", pg.locator("button:has-text('Renew')").is_enabled())
    clear_toasts(); pg.click("button:has-text('Renew')"); t = toast_text(); ok("permit renewed", "renewed" in t.lower(), t)
    pg.screenshot(path="/tmp/07_renewed.png")

    # finance + admin reports
    login("F001"); pg.click("button:has-text('Run report')"); pg.wait_for_timeout(600)
    ok("revenue shows", "EGP" in pg.inner_text("main .big-num"), pg.inner_text("main .big-num"))
    with pg.expect_download() as dl: pg.click("button:has-text('Download PDF')")
    ok("pdf download", dl.value.suggested_filename == "revenue-report.pdf", dl.value.suggested_filename)
    login("A001"); pg.click("a:has-text('Reports')"); pg.select_option("select", "citations"); pg.fill("input[type=date] >> nth=0", "2026-01-01"); pg.click("button:has-text('Run report')"); pg.wait_for_timeout(500)
    ok("citations report table", pg.locator("main table").count() == 1)
    pg.click("a:has-text('Gate activity')"); pg.wait_for_timeout(500)
    pg.fill("textarea", "Fire drill"); pg.click("button:has-text('Open gate')"); t = toast_text(); ok("override ok", "override is logged" in t.lower(), t)
    pg.screenshot(path="/tmp/08_activity.png")
    # police override, PEO cannot
    login("P001"); ok("PEO has no override nav", pg.locator("a:has-text('Gate override')").count() == 0)
    login("K001"); ok("police has override nav", pg.locator("a:has-text('Gate override')").count() == 1)
    # --- sign-up journey: create account -> car -> permit -> QR image -> gate -> map
    pg.goto(BASE + "/"); pg.evaluate("sessionStorage.clear()"); pg.reload(); pg.wait_for_timeout(300)
    pg.click("#tab-up"); pg.get_by_label("Full name").fill("Nour Adel"); pg.get_by_label("University ID").fill("20261234")
    pg.get_by_label("Email").fill("nour@cu.edu.eg"); pg.get_by_label("Faculty").fill("Computers and AI")
    pg.get_by_label("Password", exact=True).fill("abc"); pg.get_by_label("Repeat password").fill("abc")
    pg.get_by_role("button", name="Create account").click(); pg.wait_for_timeout(500)
    ok("short password refused (nothing created)", pg.locator("text=Get started").count() == 0)
    pg.get_by_label("Password", exact=True).fill("s3cret-pass"); pg.get_by_label("Repeat password").fill("different-1")
    pg.get_by_role("button", name="Create account").click(); pg.wait_for_timeout(300)
    ok("mismatched passwords refused", "do not match" in pg.inner_text(".verdict"), pg.inner_text(".verdict"))
    pg.get_by_label("Repeat password").fill("s3cret-pass"); pg.get_by_role("button", name="Create account").click()
    pg.wait_for_selector("text=Get started")
    ok("new student lands on My parking with the checklist", "My parking" in pg.inner_text("main h2") and pg.locator(".steps li").count() == 4)
    pg.get_by_label("Plate number").fill("new777"); pg.click("button:has-text('Register vehicle')"); pg.wait_for_selector("text=Apply for a permit")
    pg.click("button:has-text('Pay EGP')"); pg.wait_for_selector("button:has-text('Renew')")
    ok("checklist advances after the permit", pg.locator(".steps li.done").count() == 2)
    pg.click("nav >> text=Digital pass"); pg.wait_for_selector(".qr-box svg"); pg.wait_for_timeout(300)
    ptok = pg.text_content(".token"); ok("permit QR drawn as SVG", pg.locator(".qr-box svg path").count() == 1)
    try:
        import cv2
        pg.locator(".qr-box").screenshot(path="/tmp/qr_permit.png")
        decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(cv2.imread("/tmp/qr_permit.png"))
        ok("QR image decodes to the signed token", decoded == ptok, decoded)
    except ImportError:
        pass
    res = pg.evaluate("""async (t) => (await fetch('/api/gate/qr', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({gate_id: 'G-STU-IN', token: t})})).json()""", ptok)
    ok("permit QR opens the entry gate", res["event"]["granted"] is True, str(res))
    pg.click("nav >> text=Parking map"); pg.wait_for_selector("svg.pmap"); pg.wait_for_timeout(300)
    ok("map marks my zone and my bay", pg.locator(".zone.mine").count() == 1 and pg.locator(".bay-s.mine").count() == 1)
    ok("map shows the route", pg.locator("polyline.route").count() == 1)
    pg.click(".bay-s.mine"); ok("bay details say it is my car", "your car" in pg.inner_text(".slot-info").lower(), pg.inner_text(".slot-info"))
    pg.screenshot(path="/tmp/10_map.png", full_page=True)
    pg.click("nav >> text=Digital pass"); pg.wait_for_selector("text=Your recent gate activity"); ok("history lists the entry", pg.locator("main table tbody tr").count() >= 1)
    pg.click("button:has-text('Sign out')"); pg.wait_for_timeout(300)
    pg.goto(BASE + "/#/map"); pg.wait_for_selector("svg.pmap")
    ok("public map works signed out and hides plates", pg.locator("polyline.route").count() == 0 and "NEW777" not in pg.content())
    pg.goto(BASE + "/"); pg.fill("input[autocomplete=username]", "20261234"); pg.fill("input[type=password]", "s3cret-pass")
    pg.click("form button[type=submit]"); pg.wait_for_timeout(600); ok("new account can sign in again", "My parking" in pg.inner_text("main h2"))
    # visitor
    login("V001"); ok("visitor sees pass page", "My pass" in pg.inner_text("main h2"))
    # sign-out kills session
    pg.click("button:has-text('Sign out')"); pg.wait_for_timeout(400); ok("sign out -> login", "Sign in" in pg.inner_text("main"))
    # mobile
    m = b.new_page(viewport={"width": 390, "height": 800}); m.goto(BASE + "/"); m.wait_for_timeout(500)
    m.fill("input[autocomplete=username]", "S001"); m.fill("input[type=password]", "S001"); m.click("form button[type=submit]"); m.wait_for_timeout(700)
    m.screenshot(path="/tmp/09_mobile.png", full_page=True)
    ok("no horizontal overflow on mobile", m.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), str(m.evaluate("document.documentElement.scrollWidth")))
    b.close()
for r in log: print(*r)
print("FAILS:", sum(1 for r in log if r[0]=="FAIL"), "of", len(log))
print("Console errors (401 wrong password and 409 refused payment are expected):", errors)
sys.exit(1 if any(r[0] == "FAIL" for r in log) else 0)
