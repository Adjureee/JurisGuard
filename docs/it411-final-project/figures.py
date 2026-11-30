"""Inline SVG diagrams for the IT411 document (black and white, printable)."""

DEFS = ('<defs><marker id="ah" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
        '<path d="M0,0 L8,4 L0,8 z" fill="#000"/></marker></defs>')


def box(x, y, w, h, text, cls="box", size="t", bold=False):
    """A rectangle with centered text; text may contain \\n for several lines."""
    lines = text.split("\n")
    line_h = 12.5
    first = y + h / 2 - (len(lines) - 1) * line_h / 2 + 4
    klass = "tb" if bold else size
    tspans = "".join(
        f'<text class="{klass}" x="{x + w / 2}" y="{first + i * line_h}" text-anchor="middle">{line}</text>'
        for i, line in enumerate(lines))
    return f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="4"/>{tspans}'


def group(x, y, w, h, title, lines=()):
    out = f'<rect class="grp" x="{x}" y="{y}" width="{w}" height="{h}" rx="6"/>'
    out += f'<text class="tb" x="{x + 10}" y="{y + 17}">{title}</text>'
    for i, line in enumerate(lines):
        out += f'<text class="ts" x="{x + 10}" y="{y + 33 + i * 12.5}">{line}</text>'
    return out


def arrow(x1, y1, x2, y2, label="", dashed=False, lx=None, ly=None, anchor="middle"):
    cls = "darrow" if dashed else "arrow"
    out = f'<path class="{cls}" d="M{x1},{y1} L{x2},{y2}"/>'
    if label:
        tx = lx if lx is not None else (x1 + x2) / 2
        ty = ly if ly is not None else (y1 + y2) / 2 - 4
        out += f'<text class="ts" x="{tx}" y="{ty}" text-anchor="{anchor}">{label}</text>'
    return out


def svg(height, body, label):
    return (f'<svg viewBox="0 0 640 {height}" role="img" aria-label="{label}" xmlns="http://www.w3.org/2000/svg">'
            f'{DEFS}{body}</svg>')


def figure(number, caption, svg_markup):
    return f'<figure>{svg_markup}<figcaption><b>Figure {number}.</b> {caption}</figcaption></figure>'


def architecture(hosted=False):
    b = box(200, 6, 240, 30, "Staff (attorneys) and Administrators")
    b += arrow(320, 36, 320, 58)
    b += group(20, 58, 600, 132, "Presentation layer: web browser, React single-page app")
    b += box(32, 84, 134, 34, "Pages and routing") + box(174, 84, 134, 34, "Forms and state")
    b += box(316, 84, 134, 34, "API client (Axios)") + box(458, 84, 150, 34, "Camera capture and review")
    b += box(32, 130, 176, 48, "Dashboard charts and\noffline barangay map") + box(216, 130, 190, 48, "Excel and PDF export,\nlocal MFA QR code")
    b += box(414, 130, 194, 48, "Image quality checks,\noriginal-vs-extracted view")
    b += arrow(230, 190, 230, 214, "HTTPS, JSON", lx=290)
    b += box(120, 214, 300, 28, "Caddy reverse proxy: TLS, headers" + ("" if hosted else " (configured)"))
    b += arrow(230, 242, 230, 270, "REST /api", lx=275)
    b += group(20, 270, 370, 170, "Application layer: FastAPI (Uvicorn)")
    b += box(30, 296, 112, 34, "Auth, roles,\nMFA, limits") + box(148, 296, 112, 34, "Nine domain\nrouters")
    b += box(266, 296, 116, 34, "Audit service\n(hash chain)")
    b += box(30, 338, 170, 34, "Upload validation and\nencryption") + box(206, 338, 176, 34, "OCR worker client and\nbulk scan queue")
    b += box(30, 380, 352, 50, "Persistence: SQLAlchemy models,\nschema bootstrap, indexes")
    b += group(410, 270, 210, 170, "OCR worker (own process)")
    for i, text in enumerate(["1 Capture preparation (OpenCV)", "2 PaddleOCR text and boxes",
                              "3 Layout and checkbox readers", "4 Router, spaCy and rules",
                              "5 Mapping to 21-field inventory"]):
        b += box(420, 296 + i * 28, 190, 23, text, size="ts")
    b += arrow(382, 355, 410, 355, "pipe", lx=396, ly=349)
    b += arrow(115, 440, 115, 470, "SQL", lx=128, anchor="start")
    b += arrow(320, 440, 320, 470, "files", lx=333, anchor="start")
    b += arrow(515, 440, 515, 470, "reads", lx=528, anchor="start")
    b += box(20, 470, 190, 54, "PostgreSQL: 33 tables,\nappend-only audit trigger")
    b += box(226, 470, 190, 54, "Encrypted document files\n(AES-256-GCM)")
    b += box(432, 470, 188, 54, "Local OCR model folders\n(no downloads at run time)")
    b += box(20, 548, 140, 40, "Document camera\n(MediaDevices, browser)", cls="ext", size="ts")
    b += box(176, 548, 150, 40, "Authenticator app\n(code typed in browser)", cls="ext", size="ts")
    b += box(342, 548, 130, 40, "Excel workbooks\n(uploaded to API)", cls="ext", size="ts")
    b += box(488, 548, 132, 40, "Map tile server\n(optional, off)", cls="ext", size="ts")
    b += '<text class="ts" x="20" y="540">External to the application code (dashed):</text>'
    return figure(1, "System architecture with layers, the OCR worker process, data stores and external interfaces.",
                  svg(596, b, "System architecture diagram"))


def logical():
    b = group(20, 10, 170, 112, "Accounts", ["role, user", "revoked_access_token", "user_presence"])
    b += group(240, 10, 170, 112, "Clients", ["client", "client_details", "client_classification"])
    b += group(460, 10, 170, 140, "Cases",
               ["case_nature, court_branch", "intake_record, case", "case_client, case_history",
                "representative, adverse_party"])
    b += group(460, 190, 170, 140, "Documents and review",
               ["document, extracted_metadata", "paper_extraction_draft", "reviewed_paper_intake",
                "bulk_scan_batch, bulk_scan_item"])
    b += group(240, 190, 170, 140, "Reporting",
               ["case_submission (+ items)", "submission_feedback", "case_transfer_report",
                "case_transfer_item", "case_transfer_administrative_entry"])
    b += group(20, 190, 170, 140, "Collaboration",
               ["private_message", "private_message_reaction", "notification", "reminder", "calendar_holiday"])
    b += group(240, 360, 170, 50, "Audit", ["audit_log (append-only, hash chain)"])
    b += arrow(190, 50, 240, 50, "creates", lx=215, ly=44)
    b += arrow(410, 50, 460, 50, "applicant", lx=435, ly=44)
    b += arrow(545, 150, 545, 190, "attaches", lx=553, anchor="start")
    b += arrow(470, 150, 410, 230)
    b += '<text class="ts" x="446" y="178" text-anchor="end">in reports</text>'
    b += arrow(105, 122, 105, 190, "send, receive", lx=113, ly=160, anchor="start")
    b += arrow(150, 122, 290, 190)
    b += '<text class="ts" x="196" y="178" text-anchor="end">submit, review</text>'
    b += arrow(325, 330, 325, 360, "every action", lx=333, anchor="start")
    return figure(2, "Logical view: the 33 database tables grouped by responsibility, with the main relationships.",
                  svg(420, b, "Logical view diagram"))


def process():
    lanes = [("Browser", 90), ("API", 250), ("OCR worker", 410), ("PostgreSQL\nand files", 560)]
    b = ""
    for name, cx in lanes:
        b += box(cx - 62, 6, 124, 32, name)
        b += f'<path d="M{cx},38 L{cx},388" stroke="#000" stroke-width="0.8" stroke-dasharray="3 3" fill="none"/>'
    steps = [
        (90, 250, 66, "1 POST /api/upload-document (file)"),
        (250, 250, 98, "2 validate size, format, pixels"),
        (250, 560, 130, "3 archive encrypted file"),
        (250, 410, 162, "4 run job: path, mode"),
        (410, 410, 194, "5 prepare, OCR, layout, route, map"),
        (410, 250, 226, "6 result, or timeout: worker killed"),
        (250, 560, 258, "7 record document and audit row"),
        (250, 90, 290, "8 200 inventory + needs_review"),
        (90, 90, 322, "9 person reviews every value"),
        (90, 250, 354, "10 save reviewed record"),
    ]
    for x1, x2, y, label in steps:
        if x1 == x2:
            b += f'<rect class="box" x="{x1 - 82}" y="{y - 12}" width="164" height="18" rx="3"/>'
            b += f'<text class="ts" x="{x1}" y="{y + 1}" text-anchor="middle">{label}</text>'
        else:
            b += arrow(x1, y, x2, y, label, ly=y - 4)
    return figure(3, "Process view: runtime behavior of a document upload. A timeout kills the worker; the next request starts a fresh one.",
                  svg(392, b, "Process view diagram"))


def development():
    b = group(20, 10, 290, 190, "backend/",
              ["main.py (app, auth, shared helpers)", "routers/ (nine domain routers)",
               "models.py, schemas.py, bootstrap.py, database.py", "ai_service.py, local_ocr.py",
               "extraction_runtime.py, bulk_scan_queue.py", "paper_*.py, intake_layout.py, camera_preparation.py",
               "inventory_mvp/ (router, schema)", "case_import.py, client_hotspots.py",
               "auth_limits.py, *_permissions.py", "upload_validation.py, document_storage.py"])
    b += group(330, 10, 290, 190, "frontend/src/",
               ["pages/ (dashboards, cases, admin, auth)", "features/ (documentExtraction, caseImport,",
                "   messaging, notifications, settings)", "components/ (layout, modals, dashboard)",
                "services/ (typed API modules)", "api/client.ts (Axios instance)",
                "contexts/AuthContext.tsx", "routes/AppRoutes.tsx", "utils/ (map and coordinate data)"])
    b += group(20, 215, 290, 140, "tests/",
               ["backend/ (unit and integration, unittest)", "lab/ (OCR and NLP comparisons)",
                "frontend/*.test.cjs (Node), browser checks", "live_api_smoke.py (live HTTP)",
                "test_*.py (routing and offline pipeline)"])
    b += group(330, 215, 290, 140, "Other top-level items",
               ["jurisguard-extraction-lab/ (synthetic fixtures)", "scripts/ (seed, map and demo tools)",
                "docs/ (notes, ERD, this document)", "Caddyfile, .env.example, setup.md, README.md",
                "JurisGuard_ERD_schema.sql"])
    return figure(4, "Development view: how the source code is organized.", svg(366, b, "Development view diagram"))


def integration(hosted=False):
    b = box(10, 22, 120, 30, "Document camera", cls="ext")
    b += box(10, 62, 120, 30, "Authenticator app", cls="ext")
    b += box(10, 102, 120, 30, "Excel workbook", cls="ext")
    b += box(500, 22, 130, 30, "Offline map data", cls="ext")
    b += box(230, 20, 180, 110, "Browser: React SPA\n(Axios apiClient)")
    b += arrow(130, 37, 230, 37, "video, JPEG still", dashed=True, lx=180, ly=31)
    b += arrow(130, 77, 230, 77, "6-digit code", dashed=True, lx=180, ly=71)
    b += arrow(130, 117, 230, 117, "file chosen", dashed=True, lx=180, ly=111)
    b += arrow(500, 37, 410, 37, "GeoJSON, style", dashed=True, lx=455, ly=31)
    b += arrow(320, 130, 320, 152, "HTTPS", lx=330, ly=145, anchor="start")
    b += box(230, 152, 180, 28, "Caddy proxy (TLS)" + ("" if hosted else " [configured]"))
    b += arrow(320, 180, 320, 208, "REST /api: JSON, multipart", lx=330, ly=198, anchor="start")
    b += box(230, 208, 180, 60, "FastAPI application\n(routers, auth, audit)")
    b += box(470, 208, 150, 70, "OCR worker\nPaddleOCR, layout,\nrouter, spaCy, mapping")
    b += arrow(410, 226, 470, 226, "path, mode", lx=440, ly=220)
    b += arrow(470, 258, 410, 258, "result JSON", lx=440, ly=272)
    b += box(20, 340, 150, 60, "PostgreSQL\n33 tables")
    b += box(245, 340, 150, 60, "Encrypted document\nfiles (.enc)")
    b += arrow(255, 268, 110, 340, "SQL rows", lx=170, ly=300, anchor="end")
    b += arrow(320, 268, 320, 340, "encrypted bytes", lx=330, ly=310, anchor="start")
    b += '<text class="ts" x="20" y="428">Dashed boxes and arrows are external to the application code. The result JSON holds the 21-field inventory, diagnostics and the needs_review flag.</text>'
    return figure(5, "Integration diagram: how modules and external interfaces exchange data, with the data format on each arrow.",
                  svg(440, b, "Integration diagram"))


def deployment():
    b = group(10, 8, 620, 250, "Local workstation (Windows), all connections on loopback")
    b += box(24, 42, 160, 54, "Web browser\nEdge or Chrome")
    b += box(24, 118, 160, 54, "Vite dev server :5173\nor Caddy :8443 + static dist")
    b += box(230, 42, 170, 54, "FastAPI / Uvicorn\n127.0.0.1:8000")
    b += box(230, 118, 170, 54, "OCR worker process\n(spawned by the API)")
    b += box(446, 42, 170, 54, "PostgreSQL\n127.0.0.1:5432")
    b += box(446, 118, 170, 54, "uploads/ folder\n(encrypted files)")
    b += box(230, 194, 170, 46, "OCR model cache\n(local folders)")
    b += box(24, 194, 160, 46, "Camera (USB / webcam)")
    b += arrow(184, 69, 230, 69, "HTTP(S)", lx=207, ly=62)
    b += arrow(400, 69, 446, 69, "SQL", lx=423, ly=62)
    b += arrow(315, 96, 315, 118, "pipe", lx=325, anchor="start", ly=111)
    b += arrow(400, 145, 446, 145, "files", lx=423, ly=138)
    b += arrow(315, 172, 315, 194, "reads", lx=325, anchor="start", ly=187)
    b += arrow(104, 194, 104, 172, "", dashed=True)
    return figure(6, "Physical view: the current local deployment. Nothing is exposed beyond the workstation.", svg(268, b, "Physical view diagram"))


def deployment_hosted(url):
    host = url.replace("https://", "").rstrip("/")
    b = box(10, 20, 150, 50, "Staff and administrators\nweb browser")
    b += group(210, 8, 420, 262, "Virtual private server (Debian), " + host[:34])
    b += box(226, 40, 170, 46, "Caddy :80 and :443\nautomatic HTTPS")
    b += box(226, 112, 170, 46, "FastAPI / Uvicorn\n127.0.0.1:8000")
    b += box(226, 184, 170, 46, "OCR worker process\n(spawned by the API)")
    b += box(436, 40, 180, 46, "Static web app\n(frontend/dist)")
    b += box(436, 112, 180, 46, "PostgreSQL\n127.0.0.1:5432")
    b += box(436, 184, 180, 46, "Encrypted uploads and\nlocal OCR models")
    b += arrow(160, 45, 226, 63, "HTTPS 443", lx=175, ly=36)
    b += arrow(311, 86, 311, 112, "/api", lx=321, ly=103, anchor="start")
    b += arrow(311, 158, 311, 184, "pipe", lx=321, ly=175, anchor="start")
    b += arrow(396, 63, 436, 63, "files", lx=416, ly=57)
    b += arrow(396, 135, 436, 135, "SQL", lx=416, ly=129)
    b += arrow(396, 207, 436, 207, "reads", lx=416, ly=201)
    b += '<text class="ts" x="10" y="288">Firewall: only SSH, HTTP and HTTPS are open; the API and database listen on loopback only.</text>'
    return figure(6, "Physical view: the hosted deployment.", svg(298, b, "Hosted physical view diagram"))

