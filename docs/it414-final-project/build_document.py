"""Build the IT414 final project submission PDF from document.html.

    backend\\venv\\Scripts\\python.exe docs\\it414-final-project\\build_document.py

Inputs : document.html, screenshots/*
Output : IT414_Final_Duran_Geraldo_Lozada.pdf
"""
import re
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
HTML_PATH = HERE / "document.html"
PDF_PATH = HERE / "IT414_Final_Duran_Geraldo_Lozada.pdf"


def validate_screenshots(html_text: str) -> None:
    refs = re.findall(r'<img\s+src="([^"]+)"', html_text)
    missing = [ref for ref in refs if not (HERE / ref).is_file()]
    if missing:
        raise SystemExit(f"Missing screenshot file(s): {missing}")
    print(f"Verified {len(refs)} screenshot references.")


def render_pdf() -> None:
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
                "<div style='width:100%;text-align:center;font-size:9px;font-family:Arial;color:#555'>"
                "IT414 Final Project – JurisGuard (jurisguard-server / 192.168.56.10) &nbsp;|&nbsp; "
                "Page <span class='pageNumber'></span> of <span class='totalPages'></span>"
                "</div>"
            ),
        )
        browser.close()


def main() -> int:
    html_text = HTML_PATH.read_text(encoding="utf-8")
    validate_screenshots(html_text)
    render_pdf()
    print(f"Wrote {PDF_PATH} ({PDF_PATH.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
