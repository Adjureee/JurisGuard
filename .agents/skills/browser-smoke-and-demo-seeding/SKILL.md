---
name: browser-smoke-and-demo-seeding
description: >-
  Run or update JurisGuard Playwright/Edge browser smoke checks and synthetic
  demo/Region XI seeding or local dev reset scripts. Use when working on
  tests/*_browser*.py, tests/frontend/*_browser*.py, backend/seed_demo_users.py,
  backend/reset_dev_data.py, scripts/seed_synthetic_records.py,
  scripts/refresh_demo_records.py, or scripts/region_xi_demo.py.
---

# Browser Smoke Checks & Synthetic Demo Seeding Runbook

## Safety & Synthetic-Only Rules

1. **Loopback & Synthetic Data Only**:
   - Seeding scripts (e.g., `scripts/seed_synthetic_records.py`) default to dry-run preview and require `--apply` to write; they refuse non-loopback databases and create a `pg_dump` backup in `.local/backups/` first.
   - Never fabricate real client names, real PAO document scans, or OCR predictions—keep all seeded records visibly synthetic (`SYN100-*` / fictional Region XI demo data).
   - Never commit generated screenshots or artifacts under `.local/`.
2. **Browser Smoke Scripts**:
   - Browser checks run against local/synthetic fixtures and block external network requests where applicable.
   - Root `package.json` includes `@playwright/test`; Python browser checks live under `tests/` and `tests/frontend/`:
     - `tests/dashboard_browser_check.py`
     - `tests/intake_modal_browser_check.py`
     - `tests/frontend/analytics_all_dates_browser.py`
     - `tests/frontend/analytics_redesign_browser.py`
     - `tests/frontend/camera_image_review_browser.py`
     - `tests/frontend/offline_map_browser_smoke.py`
     - `tests/frontend/scan_blank_focus_browser.py`

## Common Commands

1. **Preview synthetic record seed (read-only by default)**:
   ```powershell
   .\backend\venv\Scripts\python.exe scripts/seed_synthetic_records.py
   ```
2. **Verify Region XI demo & seeded records**:
   ```powershell
   .\backend\venv\Scripts\python.exe -m unittest tests/test_region_xi_demo.py tests/backend/test_seed_demo_users.py
   ```
3. **Run a targeted browser smoke check** (ensure local backend/frontend or built assets are available as required by the script):
   ```powershell
   .\backend\venv\Scripts\python.exe tests/frontend/offline_map_browser_smoke.py
   ```
