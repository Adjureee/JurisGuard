"""Capture the scan-and-review screens using a photographed FOSS.F.003 sheet.

    FOSS_PHOTO=<path to a photo> SHOT_STAFF_EMAIL=... SHOT_STAFF_PASSWORD=... python capture_foss_scan.py [prefix]

Runs against the local test stack (Vite on 127.0.0.1:5173, isolated API). The photo is
read from the path in the environment and is never copied into the repository; only the
screenshots are written. Every non-loopback request is aborted.
"""
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / "screenshots"
BASE = "http://127.0.0.1:5173"
prefix = sys.argv[1] if len(sys.argv) > 1 else "17"
photo = Path(os.environ["FOSS_PHOTO"])

with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge")
    page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    blocked = []

    def guard(route):
        if route.request.url.startswith(("http://127.0.0.1", "http://localhost", "blob:", "data:")):
            route.continue_()
        else:
            blocked.append(route.request.url)
            route.abort()

    page.route("**/*", guard)
    page.goto(BASE + "/login")
    page.fill('input[type="email"]', os.environ["SHOT_STAFF_EMAIL"])
    page.fill('input[type="password"]', os.environ["SHOT_STAFF_PASSWORD"])
    page.click('button[type="submit"]')
    page.wait_for_url("**/dashboard", timeout=30000)
    page.goto(BASE + "/criminal-cases")
    page.wait_for_load_state("networkidle")
    page.get_by_role("button", name="Upload / Scan Input").click()
    page.wait_for_timeout(1000)
    page.get_by_role("button", name=re.compile(r"^Upload\s")).last.click()
    page.wait_for_timeout(1000)
    page.locator("input[type=file]").first.set_input_files(str(photo))
    page.wait_for_timeout(2500)
    page.screenshot(path=str(OUT / f"{prefix}_foss_scan_selected.png"))
    page.get_by_role("button", name="Extract information").click()
    page.get_by_role("button", name="Extract information").wait_for(state="hidden", timeout=420000)
    page.wait_for_timeout(3000)
    page.screenshot(path=str(OUT / f"{prefix}_foss_scan_review_applicant.png"))
    tab = page.get_by_text(re.compile(r"Representative"), exact=False).first
    try:
        tab.click(timeout=5000)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(OUT / f"{prefix}_foss_scan_review_representative.png"))
    except Exception as exc:  # the tab label differs between layouts; the applicant view is the key screen
        print("representative tab not captured:", type(exc).__name__)
    browser.close()
print("blocked external requests:", sorted(set(blocked)) or "none")
