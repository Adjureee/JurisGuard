---
name: case-import-and-export
description: >-
  Work on JurisGuard PAO workbook/Excel/CSV case imports, header alias mapping,
  validation schemas, and ExcelJS/jsPDF case table exports. Use when modifying
  backend/case_import.py, backend/routers/imports.py,
  frontend/src/services/caseImportService.ts,
  frontend/src/features/caseImport/, frontend/src/services/exportService.ts,
  scripts/verify_demo_export.py, or import/export tests.
---

# PAO Case Import & Export Workflow

## Non-Negotiable Data Integrity Rules

1. **Preserve Source Workbooks & Exact PAO Fields**:
   - Never mutate uploaded workbooks (`MAX_WORKBOOK_BYTES = 15 MB`).
   - Map columns through `HEADER_ALIASES` / `_normalize_header` in `backend/case_import.py` without inventing missing values.
   - Respect case-type rules: `Nature of Case` applies to Civil intake (`VALID_CIVIL_NATURES`), while Criminal intake does not require it.
2. **Typed Export Filters & Client Privacy**:
   - Validate export filter payloads with Zod schemas in `frontend/src/services/exportService.ts` (e.g., `criminalCaseExportFilterSchema`).
   - Keep Excel (`exceljs`) and PDF (`jspdf` / `html2canvas`) export generation fully local in the browser—never send exported records to external services or log legal data to the console.
   - Never commit real PAO spreadsheets or exported reports; test with synthetic fixtures only.

## Key Files

- `backend/case_import.py`: Workbook parser (`.xlsx`/`.xls`/HTML table), header alias normalization, and row validation.
- `backend/routers/imports.py`: `/api/case-imports*` endpoints.
- `frontend/src/services/caseImportService.ts` & `frontend/src/features/caseImport/`: Import upload, preview, and commit UI.
- `frontend/src/services/exportService.ts`: Zod filter DTOs and ExcelJS/jsPDF export generators.
- `scripts/verify_demo_export.py`: End-to-end export verification against demo data.

## Verification Steps

1. Backend import tests:
   ```powershell
   .\backend\venv\Scripts\python.exe -m unittest tests/backend/test_case_import.py
   ```
2. Frontend export & TypeScript contract tests:
   ```powershell
   node --test tests/frontend/classification_export.test.cjs tests/frontend/typescript_contracts.test.cjs
   ```
3. Frontend lint, typecheck & build from `frontend/`: `npm run lint; npm run typecheck; npm run build`.
