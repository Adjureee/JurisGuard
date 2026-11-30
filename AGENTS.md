# JurisGuard agent context

JurisGuard is an offline-first legal intake and case archiving project for Philippine Public Attorney's Office workflows. It uses local OCR and document-specific extraction to help staff review PAO interview sheets and court decisions. Extracted values require human review before they are treated as case records.

## Tech stack

- `backend/`: Python, FastAPI, SQLAlchemy, PostgreSQL, PaddleOCR, and optional spaCy integration.
- `frontend/`: React, TypeScript, Vite, Axios, and Tailwind CSS.
- `jurisguard-extraction-lab/`: isolated OCR and NLP experiments with synthetic committed fixtures and private real-document annotations.

## Project structure

- `backend/main.py`: app setup, auth, and core helpers; `backend/routers/`: domain API routers (`admin`, `cases`, `dashboard`, `imports`, `intakes`, `messaging`, `reminders`, `submissions`, `transfers`); `backend/schemas.py` and `backend/bootstrap.py`: Pydantic payloads and DB schema/role bootstrap; `backend/ai_service.py` and `backend/local_ocr.py`: document processing and local OCR; `backend/inventory_mvp/`: inventory routing and schema.
- `frontend/src/components/` and `frontend/src/features/`: shared and feature UI; `frontend/src/api/client.ts` and `frontend/src/services/`: API client and service functions.
- `tests/`: application and extraction tests, with `tests/backend/` and `tests/lab/` for their respective suites.
- `docs/`: implementation and testing notes. `uploads/`, `test_images/`, and lab ground truth/output folders contain local or generated material and are excluded from Git.

## Run locally

- Install Python dependencies with `python -m pip install -r backend/requirements.txt`; configure a local PostgreSQL database and the variables described in `README.md` and `.env.example`.
- Start the backend from `backend/` with `uvicorn main:app --reload --host 127.0.0.1 --port 8000`.
- In `frontend/`, run `npm ci`, then `npm run dev`. Run `npm run typecheck` and `npm run build` to validate frontend changes.
- For extraction experiments, follow `jurisguard-extraction-lab/README.md` and run `python -m unittest discover -s tests -t . -p 'test_*.py' -v` from the repository root. Install or pre-cache OCR engines and models before an offline run.

## Coding conventions

- Keep OCR text, evidence, and diagnostics separate from the exact PAO Inventory dictionary. Preserve source text; do not invent missing values or infer legal status, representation, gender, or checkbox state.
- Keep local processing paths usable without cloud calls. Changes to external-service modes must remain explicit and configurable.
- Use existing frontend `apiClient` and service modules for API requests. Keep authentication and error handling consistent with existing code.
- Never commit real legal documents, OCR transcripts, credentials, or generated outputs. Use clearly labeled synthetic fixtures in tests and docs.
- Make focused changes and run the relevant tests. Report what was actually verified and what remains untested.

## Automatic Capability Routing

Automatically read the matching skill or delegate to the specialist subagent before editing whenever a task touches these paths, workflows, or failure modes—do not wait for the user to name them:

| Scope / File Paths / Trigger | Capability to Activate |
| :--- | :--- |
| `backend/local_ocr.py`, `backend/ai_service.py`, `backend/paper_*.py`, `backend/intake_layout.py`, `backend/camera_preparation.py`, `backend/bulk_scan_queue.py`, `backend/extraction_*.py`, `backend/classification_evidence.py`, `backend/inventory_mvp/`, `backend/routers/intakes.py`, `jurisguard-extraction-lab/`, `groq-lab/` | Skill `pao-ocr-extraction` |
| `backend/models.py`, `backend/bootstrap.py`, `JurisGuard_ERD_schema.sql`, `JurisGuard ERD - updated.json`, `docs/database_erd.md` | Skill `db-schema-and-erd-sync` |
| `backend/main.py` (routes/app wiring), `backend/schemas.py`, `backend/routers/*.py` (non-auth/non-OCR/non-import specifics) | Skill `backend-router-workflow` |
| `backend/auth_limits.py`, `backend/*_permissions.py`, `backend/upload_validation.py`, `backend/document_storage.py`, auth/MFA in `backend/main.py`, `Caddyfile`, `frontend/src/contexts/AuthContext.tsx` | Skill `auth-rbac-and-privacy` |
| `backend/case_import.py`, `backend/routers/imports.py`, `frontend/src/services/caseImportService.ts`, `frontend/src/features/caseImport/`, `frontend/src/services/exportService.ts`, `scripts/verify_demo_export.py` | Skill `case-import-and-export` |
| `backend/client_hotspots.py`, `frontend/src/utils/panaboCoordinates.ts`, `frontend/public/maps/`, `scripts/download_offline_map.py`, `scripts/build_city_province_index.py`, map/hotspot components | Skill `offline-gis-and-hotspots` |
| `frontend/src/api/client.ts`, `frontend/src/services/*.ts` (Axios API calls) | Skill `add-api-call` |
| `frontend/src/components/`, `frontend/src/features/`, `frontend/src/pages/` (React UI, HTML/CSS/DOM & perf) | Skills `modern-web-guidance` + `create-component` + `vercel-react-best-practices` |
| `.local/pgsql`, PostgreSQL lifecycle, end-to-end test/build verification | Skills `local-postgres-and-verification` + `verification-before-completion` |
| `tests/*_browser*.py`, `tests/frontend/*_browser*.py`, `backend/seed_demo_users.py`, `backend/reset_dev_data.py`, `scripts/seed_synthetic_records.py`, `scripts/refresh_demo_records.py`, `scripts/region_xi_demo.py` | Skill `browser-smoke-and-demo-seeding` |
| Live UI inspection, visual/a11y/cookie/LCP debugging, or interacting with running `localhost` app | Subagent `browser` or installed `chrome-devtools` / `a11y-debugging` skills |
| Unfamiliar FastAPI/SQLAlchemy/React 19/Vite 8/MapLibre/Zod/PaddleOCR APIs | Installed `context7-mcp` (`resolve-library-id` + `query-docs`) |
| Failing tests, tracebacks, or flaky behavior | Installed `systematic-debugging` skill |
| Broad read-only codebase surveys across many files | Subagent `research` |
| Static security/quality scan or CVE triage (when SonarQube is configured) | Installed `sonar-analyze` / `sonar-list-issues` skills |

Routing precedence: apply domain-specific skills (`pao-ocr-extraction`, `auth-rbac-and-privacy`, `case-import-and-export`, `offline-gis-and-hotspots`, `db-schema-and-erd-sync`) before generic layer skills (`backend-router-workflow`, `create-component`, `add-api-call`) when both match.
