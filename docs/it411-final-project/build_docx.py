"""Build the editable Word version of the document.

    backend\\venv\\Scripts\\python.exe docs\\it411-final-project\\build_docx.py

Run build_document.py first (it writes IT411_FinalProject.html). This script converts
that HTML to a Word file with real headings, a table-of-contents field, editable
tables and lists. Diagrams are inserted as PNG pictures (edit figures.py to change
them) and screenshots as pictures. Needs Node and the docx package:
    npm install docx    (in any folder; set NODE_PATH to its node_modules if needed)
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "tools"))
from html_to_blocks import convert  # noqa: E402

DOCX_NAME = "IT411_FinalProject_Lozada_Surname2_Surname3.docx"


def export_diagrams(html_path, out_dir, count):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_context(viewport={"width": 700, "height": 900}, device_scale_factor=2).new_page()
        page.goto(html_path.as_uri())
        page.add_style_tag(content="body{max-width:660px;margin:0 auto;background:#fff} figure svg{width:100%}")
        svgs = page.locator("figure svg")
        assert svgs.count() == count, (svgs.count(), count)
        for i in range(count):
            svgs.nth(i).screenshot(path=str(out_dir / f"fig_{i}.png"), omit_background=False)
        browser.close()


def main():
    html_path = HERE / "IT411_FinalProject.html"
    if not html_path.exists():
        raise SystemExit("Run build_document.py first.")
    work = Path(tempfile.mkdtemp(prefix="it411_docx_"))
    sections, svg_count = convert(html_path)
    (work / "blocks.json").write_text(json.dumps({"sections": sections}, ensure_ascii=False), encoding="utf-8")
    export_diagrams(html_path, work, svg_count)
    out = HERE / (sys.argv[1] if len(sys.argv) > 1 else DOCX_NAME)  # optional: a different file name
    env = dict(os.environ)
    subprocess.run(["node", str(HERE / "tools" / "generate_docx.js"), str(work / "blocks.json"), str(work),
                    str(HERE / "screenshots"), str(out)], check=True, env=env)
    print("diagrams:", svg_count, "- wrote", out.name)


if __name__ == "__main__":
    main()
