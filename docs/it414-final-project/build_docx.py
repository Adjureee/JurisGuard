"""Build the editable Word (.docx) version of the IT414 final project document.

    backend\\venv\\Scripts\\python.exe docs\\it414-final-project\\build_docx.py

Inputs : screenshots/*
Output : IT414_Final_Duran_Geraldo_Lozada.docx
"""
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

HERE = Path(__file__).resolve().parent
SHOTS_DIR = HERE / "screenshots"
DOCX_PATH = HERE / "IT414_Final_Duran_Geraldo_Lozada.docx"

META_ROWS = [
    ("Capstone Project", "JurisGuard — Offline-First Legal Intake & Case Archiving System (PAO Panabo)"),
    ("Group Members", "Duran, [Given Name] • Geraldo, [Given Name] • Lozada, John Lyold"),
    ("Platform Chosen", "Option A: Ubuntu (VirtualBox VM ubuntu-server, Ubuntu 26.04.1 LTS 64-bit)"),
    ("Server Identity", "Hostname: jurisguard-server  |  Static Host-Only IP: 192.168.56.10/24 (enp0s8)"),
    (
        "Software Stack",
        "Nginx (Reverse Proxy & Static Frontend) • FastAPI / Uvicorn (jurisguard-api.service) • "
        "PostgreSQL 18 (jurisguard DB, role jurisguard_app) • UFW Firewall",
    ),
]

SECTIONS = [
    (
        "Steps 1–3: VirtualBox VM, Host-Only Networking, Static IP, and Hostname",
        [
            (
                "01_hostnamectl.png",
                "Figure 1. hostnamectl confirming static hostname jurisguard-server, OS Ubuntu 26.04.1 LTS, and VirtualBox virtualization.",
            ),
            (
                "02_ip_a.png",
                "Figure 2. ip a showing static Host-Only IP 192.168.56.10/24 on enp0s8 and NAT IP 10.0.2.15/24 on enp0s3.",
            ),
        ],
    ),
    (
        "Step 4: Web Server (Nginx) and Database Server (PostgreSQL 18)",
        [
            (
                "03_nginx_status.png",
                "Figure 3. systemctl status nginx showing Nginx active (running) on jurisguard-server (192.168.56.10).",
            ),
            (
                "04_postgresql_status.png",
                "Figure 4. PostgreSQL 18 cluster (postgresql@18-main.service) active and running.",
            ),
        ],
    ),
    (
        "Step 5: Separate Database User & Live Capstone Deployment",
        [
            (
                "09_database_user.png",
                "Figure 5. PostgreSQL \\du role list showing the dedicated non-superuser application role jurisguard_app "
                "(separate from the postgres superuser) owning the jurisguard database.",
            ),
            (
                "05_login_page.jpg",
                "Figure 6. JurisGuard sign-in page served from http://192.168.56.10 in the host browser.",
            ),
            (
                "06_saved_record.jpg",
                "Figure 7. Authenticated session on http://192.168.56.10 showing saved synthetic record "
                "IT414-DEMO-001 (PP vs. Synthetic IT414 Demo Client).",
            ),
            (
                "07_nginx_access_log.png",
                "Figure 8. /var/log/nginx/access.log on jurisguard-server (192.168.56.10) confirming live HTTP "
                "requests from the host browser (192.168.56.1).",
            ),
        ],
    ),
    (
        "Step 6: Firewall Configuration (UFW)",
        [
            (
                "08_firewall_rules.png",
                "Figure 9. sudo ufw status showing UFW active with default deny incoming, allowing only "
                "22/tcp (OpenSSH) and 80/tcp (Nginx HTTP).",
            ),
        ],
    ),
    (
        "Section 4 Verification: Web Service Stop / Start Check",
        [
            (
                "10_nginx_stopped.png",
                "Figure 10. systemctl is-active nginx returning inactive after stopping Nginx (site unreachable in browser).",
            ),
            (
                "11_nginx_restarted.png",
                "Figure 11. sudo systemctl start nginx; systemctl is-active nginx returning active (site restored in browser).",
            ),
        ],
    ),
]


def set_cell_shading(cell, hex_color: str) -> None:
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), hex_color)
    cell._tc.get_or_add_tcPr().append(shading)


def set_table_borders(table) -> None:
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "6")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "333333")
        borders.append(el)
    tbl_pr.append(borders)


def main() -> int:
    missing = [name for _, items in SECTIONS for name, _ in items if not (SHOTS_DIR / name).is_file()]
    if missing:
        raise SystemExit(f"Missing screenshot(s): {missing}")

    doc = Document()

    section = doc.sections[0]
    section.page_width = Inches(8.27)   # A4
    section.page_height = Inches(11.69)
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.75)
    section.left_margin = Inches(0.75)
    section.right_margin = Inches(0.75)

    normal = doc.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor(0x11, 0x11, 0x11)

    footer_p = section.footer.paragraphs[0]
    footer_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer_r = footer_p.add_run("IT414 Final Project – JurisGuard (jurisguard-server / 192.168.56.10)")
    footer_r.font.name = "Arial"
    footer_r.font.size = Pt(8.5)
    footer_r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    # Title
    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_after = Pt(2)
    title_r = title_p.add_run("IT414 – System Administration and Maintenance")
    title_r.bold = True
    title_r.font.size = Pt(15)

    sub_p = doc.add_paragraph()
    sub_p.paragraph_format.space_after = Pt(8)
    sub_r = sub_p.add_run("Final Practical Project: Configure, Secure, and Deploy a Web Hosting Server (CLO3)")
    sub_r.font.size = Pt(10.5)
    sub_r.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

    # Metadata table
    table = doc.add_table(rows=len(META_ROWS), cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(table)
    for idx, (label, val) in enumerate(META_ROWS):
        row = table.rows[idx]
        c0, c1 = row.cells[0], row.cells[1]
        c0.width = Inches(1.75)
        c1.width = Inches(5.0)
        set_cell_shading(c0, "E9ECEF")
        p0 = c0.paragraphs[0]
        p0.paragraph_format.space_after = Pt(2)
        r0 = p0.add_run(label)
        r0.bold = True
        r0.font.size = Pt(9.5)

        p1 = c1.paragraphs[0]
        p1.paragraph_format.space_after = Pt(2)
        r1 = p1.add_run(val)
        r1.font.size = Pt(9.5)

    # Section 1
    h1 = doc.add_heading("1. Platform & Architecture Summary", level=1)
    h1.runs[0].font.name = "Arial"
    h1.runs[0].font.size = Pt(12.5)
    h1.runs[0].font.color.rgb = RGBColor(0x11, 0x11, 0x11)

    summary = doc.add_paragraph(
        "JurisGuard is hosted locally inside a VirtualBox virtual machine running Ubuntu 26.04.1 LTS. "
        "Two network adapters are attached: NAT (enp0s3) for package installation and Host-Only (enp0s8) "
        "with static IP 192.168.56.10 so the host computer's browser reaches the application directly at "
        "http://192.168.56.10. Nginx listens on port 80, serves the compiled React frontend, and proxies "
        "/api/, /uploads/profiles/, and /health to the FastAPI backend on 127.0.0.1:8000. PostgreSQL 18 "
        "stores application data under a dedicated non-superuser role (jurisguard_app). UFW restricts "
        "inbound traffic strictly to SSH (22/tcp) and HTTP (80/tcp)."
    )
    summary.paragraph_format.space_after = Pt(8)

    # Section 2
    h2 = doc.add_heading("2. Section 3 Implementation Screenshots (Hostname, IP, Services, App, DB, Firewall)", level=1)
    h2.runs[0].font.name = "Arial"
    h2.runs[0].font.size = Pt(12.5)
    h2.runs[0].font.color.rgb = RGBColor(0x11, 0x11, 0x11)

    for heading_text, shots in SECTIONS:
        sh = doc.add_heading(heading_text, level=2)
        sh.runs[0].font.name = "Arial"
        sh.runs[0].font.size = Pt(10.5)
        sh.runs[0].font.color.rgb = RGBColor(0x11, 0x11, 0x11)
        sh.paragraph_format.keep_with_next = True

        for filename, caption in shots:
            img_p = doc.add_paragraph()
            img_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            img_p.paragraph_format.space_before = Pt(4)
            img_p.paragraph_format.space_after = Pt(2)
            img_p.paragraph_format.keep_with_next = True
            img_p.add_run().add_picture(str(SHOTS_DIR / filename), width=Inches(6.2))

            cap_p = doc.add_paragraph()
            cap_p.paragraph_format.space_after = Pt(8)
            cap_r = cap_p.add_run(caption)
            cap_r.font.size = Pt(9)
            cap_r.font.color.rgb = RGBColor(0x22, 0x22, 0x22)

    doc.save(str(DOCX_PATH))
    print(f"Wrote {DOCX_PATH} ({DOCX_PATH.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
