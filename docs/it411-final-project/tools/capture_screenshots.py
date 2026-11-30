"""Capture the IT411 appendix screenshots from a local, synthetic-data stack.

Run only against the isolated test stack (Vite on 127.0.0.1:5173 talking to the
isolated API on 127.0.0.1:58086). Credentials come from environment variables so
they are never stored in the repository:

    SHOT_ADMIN_EMAIL / SHOT_ADMIN_PASSWORD   an approved admin test account
    SHOT_STAFF_EMAIL / SHOT_STAFF_PASSWORD   an approved staff test account

Every request that is not to the loopback addresses is aborted, so a screenshot
run cannot reach an external service.
"""
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs" / "it411-final-project" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
BASE = "http://127.0.0.1:5173"
LOOPBACK = ("http://127.0.0.1", "http://localhost", "blob:", "data:", "about:")

# (file name, which account, route, optional readiness text)
SHOTS = [
    ("02_admin_dashboard", "admin", "/dashboard"),
    ("03_admin_verification", "admin", "/admin/verification"),
    ("04_admin_audit_logs", "admin", "/audit-logs"),
    ("05_admin_analytics", "admin", "/analytics"),
    ("06_admin_case_review_center", "admin", "/case-review-center"),
    ("07_staff_dashboard", "staff", "/dashboard"),
    ("08_staff_criminal_cases", "staff", "/criminal-cases"),
    ("09_staff_civil_cases", "staff", "/civil-cases"),
    ("10_staff_case_submissions", "staff", "/case-submissions"),
    ("11_staff_case_transfers", "staff", "/case-transfers"),
    ("12_staff_profile_mfa", "staff", "/profile"),
]


def credentials(role):
    email = os.environ.get(f"SHOT_{role.upper()}_EMAIL")
    password = os.environ.get(f"SHOT_{role.upper()}_PASSWORD")
    if not email or not password:
        raise SystemExit(f"Set SHOT_{role.upper()}_EMAIL and SHOT_{role.upper()}_PASSWORD")
    return email, password


def sign_in(page, role):
    email, password = credentials(role)
    page.goto(BASE + "/login")
    page.fill('input[type="email"]', email)
    page.fill('input[type="password"]', password)
    page.click('button[type="submit"]')
    page.wait_for_url("**/dashboard", timeout=30000)
    page.wait_for_load_state("networkidle")


def capture_intake_flow(page):
    """Upload the committed synthetic PAO sheet and capture the OCR review step."""
    fixture = ROOT / "jurisguard-extraction-lab" / "data" / "synthetic" / "synthetic_intake.png"
    page.goto(BASE + "/criminal-cases")
    page.wait_for_load_state("networkidle")
    page.get_by_role("button", name="Upload / Scan Input").click()
    page.wait_for_timeout(1000)
    page.get_by_role("button", name=re.compile(r"^Upload\s")).last.click()
    page.wait_for_timeout(1000)
    page.screenshot(path=str(OUT / "13_intake_upload.png"))
    page.locator("input[type=file]").first.set_input_files(str(fixture))
    page.get_by_role("button", name="Extract information").click()
    # Local PaddleOCR on CPU: the first request also loads the models.
    page.get_by_role("button", name="Extract information").wait_for(state="hidden", timeout=240000)
    page.wait_for_timeout(2500)
    page.screenshot(path=str(OUT / "14_intake_ocr_review.png"))
    print("captured intake flow", flush=True)


def main():
    blocked = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")

        def new_page():
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()

            def guard(route):
                if route.request.url.startswith(LOOPBACK):
                    route.continue_()
                else:
                    blocked.append(route.request.url)
                    route.abort()

            page.route("**/*", guard)
            return context, page

        # Public pages (no sign-in).
        context, page = new_page()
        page.goto(BASE + "/login")
        page.wait_for_load_state("networkidle")
        page.screenshot(path=str(OUT / "01_login.png"))
        page.goto(BASE + "/register")
        page.wait_for_load_state("networkidle")
        page.screenshot(path=str(OUT / "01b_register.png"))
        context.close()

        for role in ("admin", "staff"):
            context, page = new_page()
            sign_in(page, role)
            for name, shot_role, route in SHOTS:
                if shot_role != role:
                    continue
                page.goto(BASE + route)
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(1500)
                page.screenshot(path=str(OUT / f"{name}.png"))
                print("captured", name, page.url, flush=True)
            if role == "staff":
                capture_intake_flow(page)
            context.close()
        browser.close()
    print("blocked external requests:", sorted(set(blocked)) or "none")


if __name__ == "__main__":
    sys.exit(main())
