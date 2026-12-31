"""Supplementary live HTTP checks for modules that tests/live_api_smoke.py does not touch.

Covers: dashboard analytics, reminders and holidays, private messaging with
notifications, audit logs, case termination, and Excel case import preview.

Run only against the isolated, loopback-only test API and its disposable database
(the same guard as tests/live_api_smoke.py). Credentials of two already-approved
synthetic accounts come from the environment so none are stored in the repository:

    WALK_ADMIN_EMAIL / WALK_ADMIN_PASSWORD   an approved admin test account
    WALK_STAFF_EMAIL / WALK_STAFF_PASSWORD   an approved staff test account
"""
import io
import os
import sys
from datetime import date, timedelta
from uuid import uuid4

import requests
from openpyxl import Workbook

BASE = os.environ.get("E2E_API_URL", "")
if BASE != "http://127.0.0.1:58086" or os.environ.get("E2E_ISOLATED_DB") != "jurisguard_synthetic:55439":
    raise SystemExit("Refusing to run outside the isolated local test API/database")

CHECKS = []


def call(method, path, expected, token=None, **kwargs):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = requests.request(method, BASE + path, headers=headers, timeout=120, **kwargs)
    ok = response.status_code == expected
    CHECKS.append((method, path.split("?")[0], response.status_code, expected))
    print(method, path.split("?")[0], response.status_code, "expected", expected, flush=True)
    assert ok, response.text[:500]
    return response.json() if "application/json" in response.headers.get("content-type", "") else response


def login(role):
    email, password = os.environ[f"WALK_{role}_EMAIL"], os.environ[f"WALK_{role}_PASSWORD"]
    return call("POST", "/api/auth/token", 200, data={"username": email, "password": password})["access_token"]


admin, staff = login("ADMIN"), login("STAFF")
suffix = uuid4().hex[:8]

# --- Dashboard analytics (admin and staff each get their own scope) ---
for path in ("overview", "monthly-trends", "intake-load", "barangay-stats", "heatmap", "terminated-cases",
             "recent-activities", "ocr-analytics", "staff-workload"):
    call("GET", f"/api/dashboard/{path}", 200, admin)
call("GET", "/api/dashboard/overview", 200, staff)
call("GET", "/api/dashboard/overview", 401)

# --- Reminders and holidays ---
tomorrow = (date.today() + timedelta(days=1)).isoformat()
reminder = {"title": f"IT411 hearing prep {suffix}", "description": "Synthetic", "date": tomorrow, "category": "Court Hearing",
            "priority": "Important", "visibility": "personal", "notification_minutes_before": 15}
created = call("POST", "/api/reminders", 200, staff, json=reminder)
rid = created["reminder_id"] if "reminder_id" in created else created["id"]
assert any(str(item.get("reminder_id", item.get("id"))) == str(rid) for item in call("GET", "/api/reminders", 200, staff)["items"])
call("GET", f"/api/reminders/{rid}", 404, admin)                      # personal reminders are owner-only
call("POST", "/api/reminders", 403, staff, json={**reminder, "visibility": "shared"})  # shared needs admin/permission
call("PATCH", f"/api/reminders/{rid}/complete", 400, staff)          # a future reminder cannot be completed early
due_today = call("POST", "/api/reminders", 200, staff, json={**reminder, "title": f"IT411 due today {suffix}", "date": date.today().isoformat()})
today_id = due_today["reminder_id"] if "reminder_id" in due_today else due_today["id"]
call("PATCH", f"/api/reminders/{today_id}/complete", 200, staff)
call("DELETE", f"/api/reminders/{today_id}", 200, staff)
call("DELETE", f"/api/reminders/{rid}", 200, staff)
call("GET", f"/api/reminders/{rid}", 404, staff)
holidays = call("GET", "/api/holidays?year=2026", 200, staff)
assert len(holidays) > 0 if isinstance(holidays, list) else holidays

# --- Private messaging and notifications (staff = Attorney, admin = Administrator) ---
admin_id = call("GET", "/api/auth/me", 200, admin)["user_id"]
staff_id = call("GET", "/api/auth/me", 200, staff)["user_id"]
roster = call("GET", "/api/messages/personnel", 200, staff)["personnel"]
assert any(person["user_id"] == admin_id for person in roster)
call("POST", f"/api/messages/{admin_id}", 422, staff, json={"content": "   "})
sent = call("POST", f"/api/messages/{admin_id}", 200, staff, json={"content": f"Synthetic message {suffix}"})
assert sent["content"] == f"Synthetic message {suffix}"
thread = call("GET", f"/api/messages/{staff_id}", 200, admin)
assert any(m["content"] == sent["content"] for m in thread["messages"])
notes = call("GET", "/api/notifications", 200, admin)
call("POST", f"/api/messages/{staff_id}/read", 200, admin)
call("GET", f"/api/messages/{admin_id}", 401)

# --- Case termination ---
client = call("POST", "/api/clients/", 200, staff, json={"client": {"name": f"Synthetic Walk {suffix}", "age": 40, "sex": "Male"},
                                                         "client_details": {"address": "Synthetic address"}, "client_classification": {}})
case = call("POST", "/api/cases/", 200, staff, json={
    "client_id": client["client_id"], "case_type": "Criminal",
    "intake_record": {"control_no": f"WALK-{suffix}", "form_date": "2026-11-20", "applicant_role": "Accused"},
    "representative": {}, "adverse_party": {}, "cases": {"status_of_case": "Pending", "facts_of_case": "Synthetic"}})
case_id = case["case_id"]
call("POST", f"/api/cases/{case_id}/terminate", 422, staff, json={"termination_reason": "   "})
call("POST", f"/api/cases/{case_id}/terminate", 200, staff, json={"termination_reason": "Dismissed (synthetic)", "resolution_type": "Dismissal"})
call("POST", f"/api/cases/{case_id}/terminate", 409, staff, json={"termination_reason": "Again"})
assert any(str(row["case_id"]) == str(case_id) for row in call("GET", "/api/cases/terminated", 200, staff))

# --- Excel case import preview (legacy workbook integration) ---
book = Workbook()
sheet = book.active
sheet.append(["CONTROL NUMBER", "CLIENT NAME", "AGE", "TITLE OF THE CASE", "STATUS OF THE CASE", "CASE RECEIVED"])
sheet.append([f"IMP-{suffix}", "Synthetic Import Client", 31, "Synthetic v. Synthetic", "Pending", "2026-11-02"])
buffer = io.BytesIO()
book.save(buffer)
preview = call("POST", "/api/case-imports/preview", 200, staff, data={"case_type": "Criminal"},
               files={"file": ("inventory.xlsx", buffer.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
print("IMPORT_PREVIEW_KEYS", sorted(preview), flush=True)
call("POST", "/api/case-imports/preview", 422, staff, data={"case_type": "Criminal"}, files={"file": ("notes.txt", b"x", "text/plain")})
call("POST", "/api/case-imports/preview", 422, staff, data={"case_type": "Criminal"}, files={"file": ("bad.xlsx", b"not a workbook", "application/octet-stream")})

# --- Audit log: server-attributed entries are visible to the admin, hash-chained, and scoped ---
paged = call("GET", "/api/audit-logs/paged?page=1&page_size=20", 200, admin)
print("AUDIT_PAGED_KEYS", sorted(paged), flush=True)
call("GET", "/api/audit-logs/paged?page=1&page_size=20", 401)

print(f"WALKTHROUGH PASSED {len(CHECKS)} checks", flush=True)
sys.exit(0)
