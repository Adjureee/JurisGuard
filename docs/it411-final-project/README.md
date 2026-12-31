# IT411 final project: capstone integration documentation

Documentation deliverable for the IT411 final project (Capstone Integration
Documentation). It describes and tests JurisGuard as it exists; no application
features were added. Content uses only the course modules (M1 to M5) and this
repository's code. Branch: `it411-final-project`.

## What is here

| Path | Purpose |
| --- | --- |
| `IT411_FinalProject_Lozada_Surname2_Surname3.pdf` | The document to print and upload. Rename it with every member's surname. |
| `document.html` | Document text (title page, Parts I to IV, appendices). Edit this, then rebuild. |
| `figures.py` | The six diagrams, drawn as inline SVG. |
| `test_log_data.py` | The 75 rows of the System Test Log Sheet. |
| `build_document.py` | Builds `IT411_FinalProject.html` and the PDF. Stops if a log row cites a test that is missing from `evidence/test_results.json` or did not pass. |
| `evidence/test_results.json` | What was actually run (254 Python tests, 50 Node tests, 66 + 44 live HTTP checks, database and build checks). |
| `screenshots/` | Appendix B screenshots (synthetic data only). |
| `tools/` | `isolated_api_launcher.py`, `system_walkthrough.py`, `capture_screenshots.py`. |

## Fill in before submitting

- Title page: members 2 and 3, section, instructor (highlighted yellow in the PDF).
- Appendix A: write the seeder-printed passwords on the printed copy only; never commit them.
- Sign the log sheet (Prepared by, Conducted by, Validated by).
- Rename the PDF to `IT411_FinalProject_Surname1_Surname2_Surname3.pdf` and print one copy.
- Hosting: follow `deploy/README.md`, then run `deploy/verify_deployment.py ... --out docs/it411-final-project/evidence/deployment.json` and rebuild. While that file is absent the document says the system is local only; when it exists, Part IV, the diagrams, the coverage table and the test log switch to the hosted version (checks that failed block the build).

## Rebuild the PDF

```powershell
.\backend\venv\Scripts\python.exe docs\it411-final-project\build_document.py
```

Needs Microsoft Edge and Playwright (already in the backend environment) and
`pdftotext` on the path (used to fill in the table of contents page numbers).

## Repeat the tests

1. Disposable database: `initdb` a new cluster, start it on port 55439 with user `jurisguard_test`, create database `jurisguard_synthetic`.
2. Start the API with the isolated environment (`E2E_ISOLATED_DB=jurisguard_synthetic:55439`, `DATABASE_URL=postgresql://jurisguard_test@127.0.0.1:55439/jurisguard_synthetic`, a private `SECRET_KEY`, an `ADMIN_BOOTSTRAP_KEY`, and `UPLOAD_DIR`) using `tools/isolated_api_launcher.py`.
3. Run `tests/live_api_smoke.py` (set `E2E_API_URL=http://127.0.0.1:58086` and `E2E_BOOTSTRAP_KEY`), then `tools/system_walkthrough.py`.
4. Run the database-gated tests with `JURISGUARD_LOCAL_INTEGRATION=1` and `DATABASE_URL=postgresql+psycopg2://jurisguard_test@127.0.0.1:55439/jurisguard_synthetic`.
5. Run the unit suites as listed in Appendix C of the document.

## Format notes

Body text is A4, Arial 12 pt, 1.5 line spacing, 1-inch margins, with page
numbers. Tables use smaller type (9.5 pt; the landscape log sheet 7.5 pt) so they
stay readable; adjust the CSS in `document.html` if the instructor requires
12 pt in tables.

## Changes made to existing files while testing

- `tests/live_api_smoke.py`: expectation for an administrator approving a Draft submission changed from 400 to 404 (the API hides staff Drafts from administrators on purpose).
- `tests/backend/test_private_messaging_api.py`: fixture usernames shortened (the `user.username` column holds 30 characters) and fixture user ids made positive (the route treats ids of 0 or less as no conversation).

## Known gaps

HTTPS through Caddy, a physical document camera, whole-device offline operation
and real-document OCR accuracy were not tested. The README example
`DATABASE_URL=postgresql://...` fails with SQLAlchemy 2.1 and psycopg2-binary;
use `postgresql+psycopg2://`.
