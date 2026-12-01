"""Check a hosted JurisGuard from outside and record the result as evidence.

    backend\\venv\\Scripts\\python.exe deploy\\verify_deployment.py https://your.domain.example ^
        --provider "Provider name" --out docs\\it411-final-project\\evidence\\deployment.json

Credentials of two approved SYNTHETIC accounts (never real users) come from the
environment so they are not stored anywhere:
    VERIFY_ADMIN_EMAIL / VERIFY_ADMIN_PASSWORD
    VERIFY_STAFF_EMAIL / VERIFY_STAFF_PASSWORD
Without them only the public checks run. Run it from the repository root: the
OCR check uploads the committed synthetic sheet. The result file holds check
names and outcomes only, never credentials or tokens.
"""
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

FIXTURE = Path(__file__).resolve().parents[1] / "jurisguard-extraction-lab" / "data" / "synthetic" / "synthetic_intake.png"
results = []


def run(name, test):
    """Run one check; a network error or crash is recorded as FAILED, never raised."""
    try:
        outcome = test()
        ok, detail = outcome if isinstance(outcome, tuple) else (bool(outcome), "")
    except Exception as exc:  # noqa: BLE001 - any failure must become a recorded result
        ok, detail = False, type(exc).__name__
    return check(name, ok, detail)


def check(name, ok, detail=""):
    results.append({"name": name, "status": "PASSED" if ok else "FAILED", "detail": detail})
    print(("PASSED " if ok else "FAILED ") + name + (f"  ({detail})" if detail else ""), flush=True)
    return ok


def login(base, role):
    email, password = os.environ.get(f"VERIFY_{role}_EMAIL"), os.environ.get(f"VERIFY_{role}_PASSWORD")
    if not email or not password:
        return None
    try:
        response = requests.post(f"{base}/api/auth/token", data={"username": email, "password": password}, timeout=60)
        return response.json()["access_token"] if response.status_code == 200 else None
    except requests.RequestException:
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--provider", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    base = args.url.rstrip("/")
    host = urlparse(base).hostname
    if not base.startswith("https://"):
        raise SystemExit("Use the https:// address of the hosted system.")

    get = lambda path, **kw: requests.get(base + path, timeout=60, **kw)
    home = {}
    run("HTTPS with a valid certificate serves the web app",
        lambda: home.update(r=get("/")) or (home["r"].status_code == 200 and '<div id="root"' in home["r"].text))
    run("Plain HTTP redirects to HTTPS", lambda: (lambda r: (r.url.startswith("https://"), r.url))(
        requests.get(f"http://{host}/", timeout=60, allow_redirects=True)))
    wanted = {"strict-transport-security": None, "x-content-type-options": "nosniff", "x-frame-options": "DENY",
              "referrer-policy": "no-referrer"}

    def headers_ok():
        h = home["r"].headers
        missing = [k for k, v in wanted.items() if k not in h or (v and h[k].lower() != v.lower())]
        return not missing, ", ".join(missing)
    run("Security headers present (HSTS, nosniff, frame deny, no-referrer)", headers_ok)
    run("Health endpoint reports ok", lambda: (lambda r: r.status_code == 200 and r.json().get("status") == "ok")(get("/health")))
    run("Deep link opens the web app", lambda: get("/login").status_code == 200)
    run("API contract page is not exposed publicly", lambda: "json" not in get("/openapi.json").headers.get("content-type", ""))
    run("Protected API route refuses anonymous requests", lambda: get("/api/clients/").status_code == 401)
    admin, staff = login(base, "ADMIN"), login(base, "STAFF")
    if admin and staff:
        auth = lambda token: {"Authorization": f"Bearer {token}"}
        run("Approved administrator signs in", lambda: get("/api/auth/me", headers=auth(admin)).json().get("role") == "admin")
        run("Staff cannot open admin verification", lambda: get("/api/admin/verification", headers=auth(staff)).status_code == 403)
        run("Administrator can open admin verification", lambda: get("/api/admin/verification", headers=auth(admin)).status_code == 200)
        run("Upload over the 25 MB limit is refused with HTTP 413", lambda: (lambda r: (r.status_code == 413, f"HTTP {r.status_code}"))(
            requests.post(base + "/api/upload-document/?extraction_mode=offline", headers=auth(staff), timeout=300,
                          files={"file": ("big.png", bytes(26 * 1024 * 1024), "image/png")})))
        run("Fake image upload is rejected", lambda: requests.post(base + "/api/upload-document/?extraction_mode=offline", headers=auth(staff),
            files={"file": ("bad.png", b"not an image", "image/png")}, timeout=60).status_code == 400)
        made = {}

        def create_case():
            client = requests.post(base + "/api/clients/", headers=auth(staff), timeout=60, json={
                "client": {"name": "Synthetic Hosted Check", "age": 30, "sex": "Male"},
                "client_details": {"address": "Synthetic address"}, "client_classification": {}})
            case = requests.post(base + "/api/cases/", headers=auth(staff), timeout=60, json={
                "client_id": client.json().get("client_id"), "case_type": "Criminal",
                "intake_record": {"control_no": "HOSTED-CHECK-" + datetime.now().strftime("%H%M%S"), "form_date": "2026-12-01", "applicant_role": "Accused"},
                "representative": {}, "adverse_party": {}, "cases": {"status_of_case": "Pending", "facts_of_case": "Synthetic"}})
            made["case_id"] = case.json().get("case_id")
            return client.status_code == 200 and case.status_code == 200
        if run("Staff creates a synthetic client and case", create_case):
            def ocr():
                upload = requests.post(f"{base}/api/upload-document/?case_id={made['case_id']}&extraction_mode=offline", headers=auth(staff),
                                       files={"file": ("intake.png", FIXTURE.read_bytes(), "image/png")}, timeout=600)
                data = upload.json().get("extracted_data", {}) if upload.status_code == 200 else {}
                ok = (upload.status_code == 200 and data.get("document_type") == "intake_form"
                      and len(data.get("inventory", {})) == 21 and data.get("needs_review") is True)
                return ok, f"HTTP {upload.status_code}"
            run("Offline OCR reads the synthetic sheet on the server", ocr)
        run("Signed-out token is rejected", lambda: requests.post(base + "/api/auth/logout", headers=auth(staff), timeout=60).status_code == 200
            and get("/api/auth/me", headers=auth(staff)).status_code == 401)
    else:
        print("Skipped signed-in checks: set the VERIFY_* variables (and approved accounts) to include them.")

    passed = sum(r["status"] == "PASSED" for r in results)
    print(f"\n{passed} of {len(results)} checks passed")
    if args.out:
        record = {"url": base, "provider": args.provider, "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                  "signed_in_checks": bool(admin and staff), "checks": results}
        Path(args.out).write_text(json.dumps(record, indent=1), encoding="utf-8")
        print("wrote", args.out)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
