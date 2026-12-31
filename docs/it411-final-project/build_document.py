"""Build the IT411 final project document (HTML, then PDF) from the template.

    backend\\venv\\Scripts\\python.exe docs\\it411-final-project\\build_document.py

Inputs : document.html (text), figures.py (diagrams), test_log_data.py (log rows),
         evidence/test_results.json (what was actually run), screenshots/*.png
Outputs: IT411_FinalProject.html and the PDF named below.

Every row of the test log must be backed by evidence that exists in
evidence/test_results.json and passed; otherwise the build stops.
"""
import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import figures
from test_log_data import IPS, ROWS

HERE = Path(__file__).resolve().parent
PDF_NAME = "IT411_FinalProject_Lozada_Surname2_Surname3.pdf"
EVIDENCE = json.loads((HERE / "evidence" / "test_results.json").read_text(encoding="utf-8"))
_DEPLOY_FILE = HERE / "evidence" / "deployment.json"
# Written by deploy/verify_deployment.py after the system is hosted; absent while it is local only.
DEPLOY = json.loads(_DEPLOY_FILE.read_text(encoding="utf-8")) if _DEPLOY_FILE.exists() else None
if DEPLOY and any(c["status"] != "PASSED" for c in DEPLOY["checks"]):
    raise SystemExit("evidence/deployment.json has failed checks: fix the deployment and run deploy/verify_deployment.py again.")

SHOTS = [
    ("01_login.png", "Sign-in page (public)."),
    ("01b_register.png", "Registration page. New accounts stay pending until an administrator approves them (scenario S1)."),
    ("02_admin_dashboard.png", "Administrator dashboard: totals, reminders and calendar (S7, S8)."),
    ("03_admin_verification.png", "Administrator account verification (S1)."),
    ("05_admin_analytics.png", "Analytics and reports (S8)."),
    ("06_admin_case_review_center.png", "Administrator case review center for submitted reports (S4)."),
    ("04_admin_audit_logs.png", "Audit logs with filters and paging (S8)."),
    ("07_staff_dashboard.png", "Staff dashboard (S8)."),
    ("08_staff_criminal_cases.png", "Criminal case records with search, filters, Upload/Scan, Manual Input and Excel import (S2, S3, S6)."),
    ("09_staff_civil_cases.png", "Civil case records (S3)."),
    ("17_foss_scan_selected.png", "Upload step with a photographed FOSS.F.003 sheet chosen (S2). The photo stays outside the repository."),
    ("17_foss_scan_review_applicant.png", "Review step after local OCR on the photographed sheet, Part II (applicant). The original scan sits beside the extracted fields; uncertain readings are flagged \"Check this reading against the scan\" and unreadable ones are left empty (S2)."),
    ("17_foss_scan_review_representative.png", "Review step, Part II-A (representative). Some handwriting is misread, so every value must be checked by a person before the record is saved (S2)."),
    ("10_staff_case_submissions.png", "Report management for staff: snapshots, correction tracking, versions (S4)."),
    ("11_staff_case_transfers.png", "Case transfer reports (S5)."),
    ("12_staff_profile_mfa.png", "Profile page where authenticator (MFA) setup starts (S1)."),
]


# ----------------------------------------------------------------- evidence
def norm_path(path):
    path = re.sub(r"\{[^}]*\}", "{id}", path)
    return re.sub(r"/\d+(?=/|$)", "/{id}", path)


def live_index(section):
    return {(c["method"], norm_path(c["path"]), c["actual"]) for c in EVIDENCE[section]["checks"]}


LIVE = live_index("live_api_smoke")
WALK = live_index("system_walkthrough")
PY = {r["id"]: r["status"] for r in EVIDENCE["python_unittest"]["results"]}
NODE = EVIDENCE["node_tests"]["names"]


def check_evidence(ev):
    """Return a short kind label, or raise if the evidence is missing or not passing."""
    kind, _, ref = ev.partition(":")
    if kind in ("live", "walk"):
        parts = ref.split(" ")
        method, status, path = parts[0], int(parts[-1]), " ".join(parts[1:-1])
        index = LIVE if kind == "live" else WALK
        if (method, norm_path(path), status) not in index:
            raise SystemExit(f"Evidence not found: {ev}")
        return "live HTTP" if kind == "live" else "walkthrough HTTP"
    if kind == "py":
        module, _, name = ref.partition("::")
        hits = [i for i in PY if i.startswith(module + ".") and (name == "*" or i.endswith(".test_" + name) or f".{name}." in i)]
        if not hits:
            raise SystemExit(f"Evidence not found: {ev}")
        if any(PY[i] != "PASSED" for i in hits):
            raise SystemExit(f"Evidence not passing: {ev}")
        return "unittest"
    if kind == "node":
        if not any(ref in name for name in NODE):
            raise SystemExit(f"Evidence not found: {ev}")
        return "Node test"
    if kind == "db":
        db = EVIDENCE["database_checks"]
        ok = {"audit_chain": db["broken_hash_links"] == 0 and db["update_blocked"] and db["delete_blocked"],
              "schema": db["tables"] == 33 and db["foreign_keys"] == 52}.get(ref)
        if not ok:
            raise SystemExit(f"Evidence not found or failing: {ev}")
        return "database check"
    if kind == "build":
        if not any(ref in c["check"] and c["exit"] == 0 for c in EVIDENCE["build_checks"]):
            raise SystemExit(f"Evidence not found: {ev}")
        return "build check"
    if kind == "deploy":
        if not DEPLOY or not any(ref in c["name"] and c["status"] == "PASSED" for c in DEPLOY["checks"]):
            raise SystemExit(f"Evidence not found: {ev}")
        return "hosted check"
    if kind == "foss":
        scan = EVIDENCE.get("foss_scan", {})
        if not (scan.get("values_flagged_for_review") and not scan.get("saved_without_review")
                and all((HERE / "screenshots" / f).exists() for f in scan.get("screenshots", [])) and scan.get("screenshots")):
            raise SystemExit("FOSS scan evidence missing")
        return "scan screens"
    if ev == "shots":
        files = list((HERE / "screenshots").glob("*.png"))
        if EVIDENCE["screenshots_blocked_external_requests"] != 0 or len(files) < 12:
            raise SystemExit("Screenshot evidence missing")
        return "screenshots"
    raise SystemExit(f"Unknown evidence: {ev}")


def hosted_rows():
    """One log row per passed check recorded on the live URL (none while local only)."""
    if not DEPLOY:
        return []
    ips = {"HTTPS": ["IP-02"], "HTTP": ["IP-02"], "headers": ["IP-02"], "Health": ["IP-01"], "OCR": ["IP-04", "IP-05"]}
    rows = []
    for check in DEPLOY["checks"]:
        name = check["name"]
        rows.append(dict(
            module="Hosted Deployment", type="System", scenario="Live URL check", case=name,
            input="Request to the live URL (Part IV)", expected="The check passes",
            ev=["deploy:" + name], ips=next((v for k, v in ips.items() if k in name), ["IP-01"])))
    return rows


def evaluate_rows():
    rows = []
    for number, row in enumerate(list(ROWS) + hosted_rows(), 1):
        kinds = {}
        for ev in row["ev"]:
            label = check_evidence(ev)
            kinds[label] = kinds.get(label, 0) + 1
        row = dict(row, number=number, kinds=kinds)
        rows.append(row)
    return rows


# ------------------------------------------------------------------ renderers
def esc(text):
    return html.escape(str(text), quote=False)


def render_log(rows):
    head = ("<thead><tr><th style='width:6%'>Test Case ID</th><th style='width:11%'>Module</th><th style='width:10%'>Test Type</th>"
            "<th style='width:11%'>Test Scenario</th><th style='width:10%'>Test Case</th><th style='width:9%'>Input</th>"
            "<th style='width:13%'>Expected Output</th><th style='width:9%'>Status</th><th style='width:10%'>Solution</th>"
            "<th style='width:11%'>Remarks</th></tr></thead>")
    out = ["<table class='long'>", head]
    for r in rows:
        evidence = "Evidence: " + ", ".join(f"{n} {k}" for k, n in r["kinds"].items())
        if r.get("failed"):
            status = f"<span class='st-fail'>FAILED</span> {esc(r['failed']['actual'])}"
            solution = esc(r["failed"]["solution"])
            remarks = esc(r["failed"]["remarks"]) + f"<br>{esc(evidence)}"
        else:
            status = "<span class='st-pass'>PASSED</span>"
            solution, remarks = "-", esc(evidence)
        out.append(
            f"<tr><td>{r['number']}</td><td>{esc(r['module'])}</td><td>{r['type']}</td><td>{esc(r['scenario'])}</td>"
            f"<td>{esc(r['case'])}</td><td>{esc(r['input'])}</td><td>{esc(r['expected'])}</td><td>{status}</td>"
            f"<td>{solution}</td><td>{remarks}</td></tr>")
    out.append("</table>")
    return "\n".join(out)


def fmt_rows(numbers):
    numbers = sorted(set(numbers))
    if not numbers:
        return "-"
    spans, start, prev = [], numbers[0], numbers[0]
    for n in numbers[1:] + [None]:
        if n is not None and n == prev + 1:
            prev = n
            continue
        spans.append(str(start) if start == prev else f"{start} to {prev}")
        start = prev = n
    return ("Row " if len(numbers) == 1 else "Rows ") + ", ".join(spans)


TAGS = {
    "hash": ["Store a password", "Upgrade an old hash", "Reject bad hashes"],
    "token": ["Token integrity", "Token purpose", "Sign out"],
    "mfa": ["Authenticator codes", "Multi-factor sign-in", "Mandatory MFA mode"],
    "limits": ["Brute-force limit", "Brute-force limit on endpoints"],
    "rbac": ["Register and approve an account", "Approve or reject staff", "Create and read a client", "Create a case",
             "Submission access rules", "Upload ownership"],
    "validation": ["Bounded uploads", "Image validation", "Upload limits over HTTP"],
    "encryption": ["Encryption at rest", "Documents are not public"],
    "audit": ["Tamper evidence"],
    "offline": ["No cloud egress"],
}

IP_NOTES = {
    "IP-08": "Software level only (stream handling, still capture, image preparation). No physical document camera was tested.",
    "IP-10": "Server side tested with a reference code vector; the 6-digit code was not generated by a phone app.",
}


def render_ip_matrix(rows):
    out = ["<table class='long'><caption>Table 12a. Coverage of each integration point by test case ID</caption>",
           "<tr><th style='width:8%'>ID</th><th style='width:32%'>Integration point</th><th style='width:22%'>Test case IDs</th><th>Note</th></tr>"]
    for code, name in IPS.items():
        ids = [r["number"] for r in rows if code in r.get("ips", [])]
        if code == "IP-02":
            note = ("Tested against the live URL (certificate, redirect, headers)." if DEPLOY
                    else "Not tested: Caddy is not installed on the test machine. The Caddyfile was reviewed only.")
        else:
            note = IP_NOTES.get(code, "Covered by the cases listed." if ids else "")
        out.append(f"<tr><td>{code}</td><td>{esc(name)}</td><td>{fmt_rows(ids).replace('Rows ', '').replace('Row ', '')}</td><td>{esc(note)}</td></tr>")
    out.append("</table>")
    return "\n".join(out)


def render_summary(rows, stats):
    types = {}
    for r in rows:
        t = types.setdefault(r["type"], [0, 0])
        t[0] += 1
        t[1] += 1 if r.get("failed") else 0
    out = ["<table><caption>Table 14. Test log summary</caption>",
           "<tr><th>Measure</th><th>Count</th></tr>",
           f"<tr><td>Total test cases in the log sheet</td><td>{stats['LOG_TOTAL']}</td></tr>",
           f"<tr><td>Passed on the first run</td><td>{stats['LOG_FIRST_PASS']}</td></tr>",
           f"<tr><td>Failed on the first run</td><td>{stats['LOG_FAILED']}</td></tr>",
           f"<tr><td>Fixed and retested to PASSED</td><td>{stats['LOG_FAILED']}</td></tr>",
           f"<tr><td>Still failing</td><td>0</td></tr>",
           f"<tr><td>Passing at the end</td><td>{stats['LOG_FINAL_PASS']}</td></tr></table>"]
    out.append("<table><caption>Table 15. Test cases by type</caption><tr><th>Type</th><th>Test cases</th><th>Failed then fixed</th></tr>")
    for name in ("Unit", "Integration", "System"):
        total, failed = types.get(name, [0, 0])
        out.append(f"<tr><td>{name}</td><td>{total}</td><td>{failed}</td></tr>")
    out.append("</table>")
    modules = {}
    for r in rows:
        modules[r["module"]] = modules.get(r["module"], 0) + 1
    out.append("<table><caption>Table 16. Test cases by module</caption><tr><th>Module</th><th>Test cases</th></tr>")
    for name, count in modules.items():
        out.append(f"<tr><td>{esc(name)}</td><td>{count}</td></tr>")
    out.append("</table>")
    out.append("<table><caption>Table 17. Automated checks behind the log sheet</caption><tr><th>Source</th><th>Checks</th><th>Result</th></tr>"
               f"<tr><td>Python unittest (backend, lab, root)</td><td>{stats['PY_RUN']}</td><td>All passed; 3 of them are opt-in database tests that were run against the disposable database</td></tr>"
               f"<tr><td>Node tests (frontend)</td><td>{stats['NODE_RUN']}</td><td>All passed</td></tr>"
               f"<tr><td>Live API smoke (<code>tests/live_api_smoke.py</code>)</td><td>{stats['SMOKE_CHECKS']}</td><td>All matched the expected status</td></tr>"
               f"<tr><td>System walkthrough (<code>tools/system_walkthrough.py</code>)</td><td>{stats['WALK_CHECKS']}</td><td>All matched the expected status</td></tr>"
               "<tr><td>Database checks</td><td>3</td><td>Audit chain intact, UPDATE and DELETE refused, schema created</td></tr>"
               "<tr><td>Typecheck, lint, production build</td><td>3</td><td>All exit 0 (build warns about a large chunk)</td></tr></table>")
    out.append("<h3>Defects found and fixed while testing</h3><ol>")
    for r in rows:
        if r.get("failed"):
            out.append(f"<li><b>Row {r['number']} ({esc(r['module'])}):</b> {esc(r['failed']['actual'])}. Fix: {esc(r['failed']['solution'])}.</li>")
    out.append("</ol>")
    out.append("<h3>Not tested</h3><ul>"
               + ("" if DEPLOY else "<li>HTTPS through Caddy (not installed on the test machine).</li>") +
               
               "<li>A physical document camera and whole-device offline operation with the network cut.</li>"
               "<li>A measured OCR accuracy score: only one photographed sample sheet was scanned and some handwriting was misread, so no accuracy percentage is claimed.</li>"
               "<li>Several backend processes, load and performance.</li>"
               "<li>The transfer, paper-intake and messaging database integration tests ran against a disposable database; the development database was not used for system tests.</li></ul>")
    return "\n".join(out)


def render_env():
    env = EVIDENCE["environment"]
    out = ["<table><caption>Table C1. Test environment</caption><tr><th style='width:30%'>Item</th><th>Version</th></tr>"]
    for key, value in env.items():
        out.append(f"<tr><td>{esc(key)}</td><td>{esc(value)}</td></tr>")
    out.append("</table>")
    return "\n".join(out)


def render_shots():
    out = []
    shots = list(SHOTS)
    if DEPLOY:
        shots += [("15_hosted_login.png", f"The hosted system's sign-in page at {DEPLOY['url']} over HTTPS."),
                  ("16_hosted_dashboard.png", "Administrator dashboard on the hosted system (synthetic account).")]
    for index, (name, caption) in enumerate(shots, 1):
        if not (HERE / "screenshots" / name).exists():
            raise SystemExit(f"Missing screenshot {name}")
        out.append(f"<div class='shot'><img src='screenshots/{name}' alt='{esc(caption)}'>"
                   f"<div style='font-size:10pt;line-height:1.3'><b>Screenshot B{index}.</b> {esc(caption)}</div></div>")
    return "\n".join(out)


# ----------------------------------------------------------------- deployment text
def deployment_texts(rows):
    """Text that depends on whether the system is hosted (evidence/deployment.json exists)."""
    if not DEPLOY:
        return {
            "HOSTING_SENTENCE": "JurisGuard is <b>not hosted</b>; it was tested on a local setup (see Part IV).",
            "DEPLOY_FACT": "Local setup only; no live URL or hosting provider",
            "IP02_NOTE": "(configured; not run in this test session)",
            "NOT_COVERED_CADDY": "Caddy HTTPS (Caddy is not installed on the test machine); ",
            "HOSTED_STEPS": "",
            "HOSTED_ACCOUNTS": "",
            "DEPLOY_TABLE": ("<table><tr><th style='width:26%'>Item</th><th>Status</th></tr>"
                "<tr><td>Live URL</td><td>None. JurisGuard is not hosted.</td></tr>"
                "<tr><td>Hosting provider</td><td>None. Current setup is a local Windows workstation.</td></tr>"
                "<tr><td>Current local setup</td><td>PostgreSQL on <code>127.0.0.1:5432</code>; API run with <code>uvicorn main:app</code> on <code>127.0.0.1:8000</code>; "
                "frontend served by Vite on <code>localhost:5173</code> (development) or as static files behind Caddy at <code>https://localhost:8443</code> "
                "(configured in <code>Caddyfile</code>, not run in this session).</td></tr>"
                "<tr><td>What was run for testing</td><td>Disposable PostgreSQL 17 on port 55439, isolated API on 58086, Vite on 5173; all loopback only.</td></tr>"
                "<tr><td>Rubric note</td><td>Per the project specification, a system shown running locally with screenshots can earn up to Developing (2) on criterion 5.</td></tr></table>"),
            "SEC10": ("<tr><td>10</td><td>HTTPS and headers (configured)</td><td>Caddy with TLS, 30 MB request limit, <code>nosniff</code>, "
                "<code>X-Frame-Options: DENY</code>, <code>Referrer-Policy: no-referrer</code>; the API allows only listed CORS origins; "
                "the API refuses to start without a long <code>SECRET_KEY</code>.</td><td>Configuration only; not run here</td></tr>"),
        }
    url, provider = DEPLOY["url"], DEPLOY.get("provider") or "[hosting provider]"
    host_rows = [r["number"] for r in rows if r["module"] == "Hosted Deployment"]
    tls_rows = [r["number"] for r in rows if r["module"] == "Hosted Deployment" and ("HTTPS" in r["case"] or "headers" in r["case"])]
    when = DEPLOY["checked_at"][:10]
    signed = ("signed-in checks with synthetic accounts (sign-in, role limits, upload rejection, offline OCR, sign-out)"
              if DEPLOY.get("signed_in_checks") else "public checks only")
    return {
        "HOSTING_SENTENCE": f"JurisGuard is <b>hosted</b> at <b>{esc(url)}</b> on {esc(provider)} and was also tested on a local setup (see Part IV).",
        "DEPLOY_FACT": f"Hosted at {esc(url)} ({esc(provider)}); {len(DEPLOY['checks'])} live checks passed on {when}",
        "IP02_NOTE": "(tested against the live URL)",
        "NOT_COVERED_CADDY": "",
        "HOSTED_STEPS": ("<p>The hosted copy was provisioned with the scripts in <code>deploy/</code> (server setup script, Caddy site, service unit, "
                         "environment reference) and checked from outside with <code>deploy/verify_deployment.py</code>. It holds synthetic data only.</p>"),
        "HOSTED_ACCOUNTS": ("<tr><td>Hosted system</td><td>Administrator</td><td>admin.demo@example.com</td><td class='fill'>[give the instructor the password separately]</td></tr>"
                            "<tr><td>Hosted system</td><td>Staff (attorney)</td><td>staff.demo@example.com</td><td class='fill'>[give the instructor the password separately]</td></tr>"),
        "DEPLOY_TABLE": ("<table><tr><th style='width:26%'>Item</th><th>Status</th></tr>"
            f"<tr><td>Live URL</td><td>{esc(url)}</td></tr>"
            f"<tr><td>Hosting provider</td><td>{esc(provider)} (a virtual private server running Debian, Caddy, PostgreSQL and the API)</td></tr>"
            "<tr><td>Data</td><td>Synthetic accounts and fictional records only; no real client or document is stored.</td></tr>"
            f"<tr><td>Verified</td><td>{len(DEPLOY['checks'])} checks passed on {when} from outside the server: {signed}. Table 12a and log rows {fmt_rows(host_rows).replace('Rows ', '').replace('Row ', '')}.</td></tr>"
            "<tr><td>Local setup</td><td>The same code was also run locally for development and for the system tests in this part.</td></tr>"
            "<tr><td>Why hosted (Module 4)</td><td>Build, buy or subscribe was weighed on security, cost, compatibility and support: a small virtual server was chosen over a managed platform "
            "because the OCR worker needs a long-running process and local model files, and over buying hardware because it needs no purchase and the office keeps control of the data.</td></tr></table>"),
        "SEC10": ("<tr><td>10</td><td>HTTPS and headers</td><td>Caddy obtains a certificate automatically, redirects HTTP to HTTPS, sets HSTS, <code>nosniff</code>, "
            "<code>X-Frame-Options: DENY</code> and <code>Referrer-Policy: no-referrer</code>, and limits requests to 30 MB; only <code>/api</code>, profile pictures and "
            "<code>/health</code> reach the API; the API allows only listed CORS origins and refuses to start without a long <code>SECRET_KEY</code>.</td>"
            f"<td>{fmt_rows(tls_rows)} (live URL)</td></tr>"),
    }


# ---------------------------------------------------------------------- build
def compose(page_numbers):
    template = (HERE / "document.html").read_text(encoding="utf-8")
    rows = evaluate_rows()
    db = EVIDENCE["database_checks"]
    stats = {
        "DB_TABLES": db["tables"], "DB_FKS": db["foreign_keys"],
        "PY_RUN": EVIDENCE["python_unittest"]["run"], "NODE_RUN": EVIDENCE["node_tests"]["run"],
        "SMOKE_CHECKS": len(EVIDENCE["live_api_smoke"]["checks"]), "WALK_CHECKS": len(EVIDENCE["system_walkthrough"]["checks"]),
        "LOG_TOTAL": len(rows), "LOG_FAILED": sum(1 for r in rows if r.get("failed")),
    }
    stats["LIVE_CHECKS"] = stats["SMOKE_CHECKS"] + stats["WALK_CHECKS"]
    stats["LOG_FIRST_PASS"] = stats["LOG_TOTAL"] - stats["LOG_FAILED"]
    stats["LOG_FINAL_PASS"] = stats["LOG_TOTAL"]
    env = EVIDENCE["environment"]
    stats["ENV_SUMMARY"] = (f"{env['os']}; Python {env['python']}; Node {env['node']}; PostgreSQL {env['postgresql']}; "
                            f"SQLAlchemy {env['sqlalchemy']}; PaddleOCR {env['paddleocr']}; Microsoft Edge driven by Playwright. Details in Appendix C")
    text = template
    for key, value in deployment_texts(rows).items():
        text = text.replace("{{" + key + "}}", value)
    for key, value in stats.items():
        text = text.replace("{{" + key + "}}", str(value))
    text = text.replace("{{FIG_ARCH}}", figures.architecture(hosted=bool(DEPLOY))).replace("{{FIG_LOGICAL}}", figures.logical())
    text = text.replace("{{FIG_PROCESS}}", figures.process()).replace("{{FIG_DEV}}", figures.development())
    text = text.replace("{{FIG_INTEGRATION}}", figures.integration(hosted=bool(DEPLOY))).replace("{{FIG_DEPLOY}}", figures.deployment_hosted(DEPLOY["url"]) if DEPLOY else figures.deployment())
    text = text.replace("{{TEST_LOG}}", render_log(rows)).replace("{{IP_MATRIX}}", render_ip_matrix(rows))
    text = text.replace("{{TEST_SUMMARY}}", render_summary(rows, stats)).replace("{{SCREENSHOTS}}", render_shots())
    text = text.replace("{{ENV_TABLE}}", render_env())
    for tag, scenarios in TAGS.items():
        numbers = [r["number"] for r in rows if r["scenario"] in scenarios]
        if not numbers:
            raise SystemExit(f"No rows for tag {tag}")
        text = text.replace("{{ROWS:" + tag + "}}", fmt_rows(numbers))
    # Table of contents from data-toc headings.
    entries = [(m.group(1), m.group(2)) for m in re.finditer(r"<h([12])[^>]*data-toc=\"([^\"]+)\"", text)]
    toc = []
    for level, title in entries:
        page = page_numbers.get(title, "")
        cls = "toc-row" + (" l2" if level == "2" else "")
        toc.append(f"<div class='{cls}'><span class='t'>{esc(title)}</span><span class='d'></span><span>{page}</span></div>")
    text = text.replace("{{TOC}}", "\n".join(toc))
    leftover = re.findall(r"\{\{[^}]+\}\}", text)
    if leftover:
        raise SystemExit(f"Unreplaced placeholders: {leftover}")
    return text, [title for _, title in entries], rows


def write_pdf(html_path, pdf_path):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page()
        page.goto(html_path.as_uri())
        page.wait_for_load_state("load")
        page.pdf(path=str(pdf_path), format="A4", prefer_css_page_size=True, print_background=True,
                 display_header_footer=True, header_template="<span></span>",
                 footer_template="<div style='width:100%;text-align:center;font-size:10px;font-family:Arial'>"
                                 "<span class='pageNumber'></span></div>")
        browser.close()


def find_pages(pdf_path, titles):
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return {}
    count_text = subprocess.run([pdftotext, "-layout", str(pdf_path), "-"], capture_output=True, text=True, encoding="utf-8").stdout
    pages = count_text.split("\f")
    found, start = {}, 2  # skip the title page and the contents page (indexes 0 and 1)
    for title in titles:
        key = re.sub(r"\s+", " ", title).casefold()
        for index in range(start, len(pages)):
            lines = [re.sub(r"\s+", " ", ln).strip().casefold() for ln in pages[index].splitlines()]
            if any(ln.startswith(key[:28]) for ln in lines):
                found[title] = index + 1
                start = index
                break
    return found


def main():
    html_path = HERE / "IT411_FinalProject.html"
    pdf_path = HERE / PDF_NAME
    text, titles, rows = compose({})
    html_path.write_text(text, encoding="utf-8")
    write_pdf(html_path, pdf_path)
    pages = find_pages(pdf_path, titles)
    text, _, _ = compose(pages)
    html_path.write_text(text, encoding="utf-8")
    write_pdf(html_path, pdf_path)
    check = find_pages(pdf_path, titles)
    missing = [t for t in titles if t not in check]
    print("test cases:", len(rows), "headings found:", len(check), "of", len(titles))
    if check != pages:
        print("WARNING: page numbers shifted between passes; run the build again")
    if missing:
        print("WARNING: headings not located:", missing)
    print("wrote", pdf_path.name)


if __name__ == "__main__":
    sys.exit(main())
