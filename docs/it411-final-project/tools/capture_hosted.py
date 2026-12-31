"""Screenshot the HOSTED site (login page and an administrator dashboard) for Appendix B.

    SHOT_URL=https://your.domain SHOT_ADMIN_EMAIL=... SHOT_ADMIN_PASSWORD=... python capture_hosted.py

Only the site's own host is allowed; every other request is aborted. Credentials come from
the environment and are never stored.
"""
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / "screenshots"
base = os.environ["SHOT_URL"].rstrip("/")
host = urlparse(base).hostname

with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge")
    page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    blocked = []

    def guard(route):
        if urlparse(route.request.url).hostname in (host, None) or route.request.url.startswith(("data:", "blob:")):
            route.continue_()
        else:
            blocked.append(route.request.url)
            route.abort()

    page.route("**/*", guard)
    page.goto(base + "/login")
    page.wait_for_load_state("networkidle")
    page.screenshot(path=str(OUT / "15_hosted_login.png"))
    page.fill('input[type="email"]', os.environ["SHOT_ADMIN_EMAIL"])
    page.fill('input[type="password"]', os.environ["SHOT_ADMIN_PASSWORD"])
    page.click('button[type="submit"]')
    page.wait_for_url("**/dashboard", timeout=60000)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1500)
    page.screenshot(path=str(OUT / "16_hosted_dashboard.png"))
    browser.close()
print("blocked external requests:", sorted(set(blocked)) or "none")
