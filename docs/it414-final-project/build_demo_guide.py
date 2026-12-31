"""Build IT414_JurisGuard_Demo_Guide.pdf from demo_guide.html.

    backend\\venv\\Scripts\\python.exe docs\\it414-final-project\\build_demo_guide.py
"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
HTML_PATH = HERE / "demo_guide.html"
PDF_PATH = HERE / "IT414_JurisGuard_Demo_Guide.pdf"


def main() -> int:
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="msedge")
        except Exception:
            browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(HTML_PATH.as_uri(), wait_until="networkidle")
        page.pdf(
            path=str(PDF_PATH),
            format="A4",
            prefer_css_page_size=True,
            print_background=True,
            display_header_footer=True,
            header_template="<span></span>",
            footer_template=(
                "<div style='width:100%;text-align:center;font-size:8.5px;font-family:Arial;color:#555'>"
                "IT414 Live Demo Guide – JurisGuard (jurisguard-server / 192.168.56.10) &nbsp;|&nbsp; "
                "Page <span class='pageNumber'></span> of <span class='totalPages'></span>"
                "</div>"
            ),
        )
        browser.close()
    print(f"Wrote {PDF_PATH} ({PDF_PATH.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
