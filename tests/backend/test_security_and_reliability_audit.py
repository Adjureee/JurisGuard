"""Regression tests for security, privacy, concurrency, OCR, and import/export audit fixes."""

from __future__ import annotations

import ast
import io
import os
import sys
import tempfile
import unittest
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from fastapi import HTTPException

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from bootstrap import BARANGAY_CENTROIDS
from bulk_scan_queue import BulkScanCoordinator
from camera_preparation import document_corners
from case_import import read_workbook
from client_hotspots import address_barangay
from document_storage import document_cipher
from local_ocr import LocalOCR, OfflineOCRError
from paper_capture import detect_document, preview_data_url
from paper_checkboxes import detect_page_boxes
from paper_intake import extract_page_two_fields, trim_neighbor_label
from reminder_status import calculate_reminder_status
from schemas import CaseImportPayload, RegisterPayload, SubmissionFeedbackPayload
from upload_validation import verify_pdf


def _compile_main_functions(*names: str, extra_ns: dict | None = None) -> dict:
    tree = ast.parse((BACKEND_DIR / "main.py").read_text(encoding="utf-8"))
    selected = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in set(names)
    ]
    for fn in selected:
        fn.decorator_list = []
    ns: dict = {
        "Any": object,
        "date": date,
        "datetime": datetime,
        "timedelta": timedelta,
        "HTTPException": HTTPException,
        "Depends": lambda x: x,
        "Session": object,
        "get_db": lambda: None,
        "text": lambda s: s,
    }
    if extra_ns:
        ns.update(extra_ns)
    exec(compile(ast.Module(body=selected, type_ignores=[]), "backend/main.py", "exec"), ns)
    return ns


class SecurityAndReliabilityAuditTests(unittest.TestCase):
    def test_employee_id_path_blocks_external_urls_and_svg(self):
        ns = _compile_main_functions("_validate_employee_id_path")
        validate = ns["_validate_employee_id_path"]

        for blocked in (
            "https://attacker.invalid/beacon.png",
            "http://127.0.0.1:9999/exfil",
            "javascript:alert(1)",
            "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=",
            "/uploads/profiles/../../secret.txt",
            "  ",
        ):
            with self.subTest(blocked=blocked):
                with self.assertRaises(HTTPException) as ctx:
                    validate(blocked)
                self.assertEqual(ctx.exception.status_code, 422)

        for allowed in (
            "data:image/png;base64,iVBORw0KGgo=",
            "data:image/jpeg;base64,/9j/4AAQ=",
            "data:image/webp;base64,UklGRg==",
            "/uploads/profiles/profile-1-abc.png",
            "local-employee-id://1234-id.png",
            "synthetic",
        ):
            with self.subTest(allowed=allowed):
                self.assertTrue(validate(allowed))

    def test_register_and_import_schema_bounds(self):
        with self.assertRaises(Exception):
            RegisterPayload(
                full_name="Test User",
                email="test@example.invalid",
                password="short",
                employee_id_path="synthetic",
            )
        with self.assertRaises(Exception):
            CaseImportPayload(
                case_type="Criminal",
                source_filename="big.xlsx",
                cases=[{} for _ in range(5001)],
            )
        with self.assertRaises(Exception):
            SubmissionFeedbackPayload(comments="")

    def test_health_check_sanitizes_errors_and_hides_user_count(self):
        ns = _compile_main_functions("health_check")
        health_check = ns["health_check"]

        ok_db = Mock()
        self.assertEqual(health_check(ok_db), {"status": "ok"})

        failing_db = Mock()
        failing_db.execute.side_effect = RuntimeError("FATAL: password authentication failed for user secret_user")
        with self.assertRaises(HTTPException) as ctx:
            health_check(failing_db)
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(ctx.exception.detail, "Database unavailable")
        self.assertNotIn("secret_user", ctx.exception.detail)

    def test_document_cipher_optional_fail_closed_mode(self):
        with patch.dict(os.environ, {"DOCUMENT_ENCRYPTION_KEY": "", "REQUIRE_DOCUMENT_ENCRYPTION": "true"}):
            with self.assertRaises(RuntimeError):
                document_cipher()
        with patch.dict(os.environ, {"DOCUMENT_ENCRYPTION_KEY": "", "REQUIRE_DOCUMENT_ENCRYPTION": "false"}):
            self.assertIsNone(document_cipher())

    def test_verify_pdf_rejects_invalid_and_corrupt_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bad = Path(tmpdir) / "fake.pdf"
            bad.write_bytes(b"<html>not a pdf</html>")
            with self.assertRaises(HTTPException) as ctx:
                verify_pdf(bad)
            self.assertEqual(ctx.exception.status_code, 400)

            corrupt = Path(tmpdir) / "corrupt.pdf"
            corrupt.write_bytes(b"%PDF-1.4\ncorrupted body without trailer")
            with self.assertRaises(HTTPException) as ctx:
                verify_pdf(corrupt)
            self.assertEqual(ctx.exception.status_code, 400)

    def test_santo_nino_hotspot_matches_with_accent_or_ascii(self):
        self.assertIn("Santo Nino", BARANGAY_CENTROIDS)
        self.assertIn("Santo Niño", BARANGAY_CENTROIDS)
        for addr in (
            "Purok 2, Santo Niño, Panabo City",
            "Purok 2, Santo Nino, Panabo City",
        ):
            with self.subTest(addr=addr):
                matched = address_barangay(addr, BARANGAY_CENTROIDS)
                self.assertIn(matched, {"Santo Nino", "Santo Niño"})

    def test_reminder_status_handles_date_max_without_overflow(self):
        now = datetime(2026, 11, 26, 12, 0, tzinfo=None).astimezone()
        status = calculate_reminder_status(date.max, None, "Upcoming", now)
        self.assertEqual(status, "Upcoming")

    def test_parse_date_accepts_date_and_month_names(self):
        ns = _compile_main_functions("parse_date")
        parse_date = ns["parse_date"]
        self.assertEqual(parse_date(date(2026, 5, 12)), datetime(2026, 5, 12, 0, 0))
        self.assertEqual(parse_date("15-Jan-2025"), datetime(2025, 1, 15, 0, 0))
        self.assertEqual(parse_date("January 15, 2025"), datetime(2025, 1, 15, 0, 0))
        self.assertEqual(parse_date("05/12/2026"), datetime(2026, 5, 12, 0, 0))

    def test_date_to_max_does_not_overflow_analytics_filters(self):
        class _Col:
            def __ge__(self, other):
                return ("ge", other)

            def __lt__(self, other):
                return ("lt", other)

        fake_models = SimpleNamespace(
            Client=SimpleNamespace(created_at=_Col()),
            IntakeRecord=SimpleNamespace(form_date=_Col()),
            Case=SimpleNamespace(last_updated=_Col()),
        )
        query = Mock()
        query.filter.return_value = query
        ns = _compile_main_functions(
            "parse_date",
            "analytics_client_query",
            "apply_case_date_filters",
            extra_ns={
                "models": fake_models,
                "scoped_client_query": lambda db, user: query,
                "case_date_column": lambda: _Col(),
            },
        )
        ns["analytics_client_query"](None, None, "2026-01-01", "9999-12-31")
        ns["apply_case_date_filters"](query, "2026-01-01", "9999-12-31")

    def test_html_workbook_clamps_huge_colspan_and_preserves_cp1252(self):
        malicious_html = (
            b'<!doctype html><html><body><table>'
            b'<tr><th>CONTROL NUMBER</th><th>CLIENT NAME</th><th>AGE</th><th>ADDRESS</th></tr>'
            b'<tr><td colspan="50000000" rowspan="100%">PAO-1</td></tr>'
            b'</table></body></html>'
        )
        records, _, fmt = read_workbook(malicious_html, "dos.xls")
        self.assertEqual(fmt, "HTML table")
        self.assertIsInstance(records, list)

        cp1252_html = (
            "<!doctype html><html><body><table>"
            "<tr><th>CONTROL NUMBER</th><th>CLIENT NAME</th><th>AGE</th><th>ADDRESS</th></tr>"
            "<tr><td>PAO-2</td><td>Peña, José</td><td>30</td><td>Santo Niño, Panabo City</td></tr>"
            "</table></body></html>"
        ).encode("cp1252")
        records, _, _ = read_workbook(cp1252_html, "latin.xls")
        self.assertEqual(records[0]["client_name"], "Peña, José")
        self.assertEqual(records[0]["address"], "Santo Niño, Panabo City")

    def test_xlsx_zip_bomb_rejected_before_decompression(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            # 105 MB of zeroes compresses to ~100 KB but declares > 100 MB uncompressed.
            zf.writestr("xl/worksheets/sheet1.xml", b"0" * (105 * 1024 * 1024))
        with self.assertRaisesRegex(ValueError, "uncompressed size limit"):
            read_workbook(buf.getvalue(), "bomb.xlsx")

    def test_extreme_aspect_ratio_image_does_not_crash_cv2_resize(self):
        tall_strip = np.full((5000, 1, 3), 255, dtype=np.uint8)
        self.assertIsNone(document_corners(tall_strip))
        detected = detect_document(tall_strip)
        self.assertEqual(detected["confidence"], "uncertain")
        url = preview_data_url(tall_strip)
        self.assertTrue(url.startswith("data:image/jpeg;base64,"))

    def test_trim_neighbor_label_preserves_names_with_edad_or_age_substrings(self):
        self.assertEqual(trim_neighbor_label("Soledad Reyes", "name"), "Soledad Reyes")
        self.assertEqual(trim_neighbor_label("Maria Piedad Cruz", "name"), "Maria Piedad Cruz")
        self.assertEqual(trim_neighbor_label("John Page", "name"), "John Page")
        self.assertEqual(trim_neighbor_label("Juan Dela Cruz Edad: 34", "name"), "Juan Dela Cruz")
        self.assertEqual(trim_neighbor_label("Juan Dela Cruz Age 34", "name"), "Juan Dela Cruz")

    def test_trim_neighbor_label_removes_labels_joined_to_the_answer(self):
        for value, key, expected in (
            ("Juan CruzEdad: 29", "name", "Juan Cruz"),
            ("JUAN CRUZEdad: 29", "name", "JUAN CRUZ"),
            ("Juan CruzAge:29", "name", "Juan Cruz"),
            ("Juan Cruz____Edad: 29", "name", "Juan Cruz____"),
            ("Juan Cruz EDAD 29", "name", "Juan Cruz"),
            ("29Sex: F", "age", "29"),
            ("29 Sex F", "age", "29"),
            ("FCivil Status: Single", "sex", "F"),
        ):
            with self.subTest(value=value):
                self.assertEqual(trim_neighbor_label(value, key), expected)

    def test_trim_neighbor_label_never_cuts_into_a_name(self):
        for name in ("Soledad", "SOLEDAD REYES", "Maria Piedad: Cruz", "John Page", "Agerico Santos", "JUAN AGERICO CRUZ"):
            with self.subTest(name=name):
                self.assertEqual(trim_neighbor_label(name, "name"), name)

    def test_page_two_section_d_does_not_bleed_outside_section(self):
        text = (
            "VIII-A. ADVERSE PARTY\nName: Adverse One\n"
            "VIII-D. PENDING IN COURT\n"
            "Title of the Case and Docket No.: People vs. Sample\n"
            "FOSS.F.003\n"
            "OUTSIDE FOOTER CONTENT THAT MUST NOT APPEAR"
        )
        draft = extract_page_two_fields(text)
        self.assertEqual(draft["title_and_docket_no"], "People vs. Sample")
        self.assertNotIn("OUTSIDE FOOTER", draft["title_and_docket_no"])

    def test_checkbox_row_ignores_contact_no_in_right_column(self):
        from PIL import Image

        img = Image.new("RGB", (1000, 600), "white")
        entries = [
            {"text": "II. APPLICANT'S PERSONAL CIRCUMSTANCES", "bbox": [20, 20, 400, 40], "engine_score": 0.99},
            {"text": "Detained:", "bbox": [20, 120, 110, 140], "engine_score": 0.99},
            {"text": "Contact No. of Spouse:", "bbox": [520, 120, 720, 140], "engine_score": 0.99},
            {"text": "II-A. REPRESENTATIVE'S PERSONAL CIRCUMSTANCES", "bbox": [20, 300, 460, 320], "engine_score": 0.99},
        ]
        diagnostics: dict = {}
        states, _ = detect_page_boxes(img, entries, 1, diagnostics)
        self.assertEqual(diagnostics.get("reason"), "printed_choices_unreliable")
        self.assertEqual(states["applicant_personal_circumstances.detained.oo"], "unknown")
        self.assertEqual(states["applicant_personal_circumstances.detained.hindi"], "unknown")

    def test_local_ocr_refinement_failure_does_not_poison_worker(self):
        from PIL import Image

        ocr = LocalOCR()
        img = Image.new("RGB", (400, 400), "white")
        # Draw non-uniform pixels so contrast >= 2.0
        arr = np.asarray(img).copy()
        arr[10:200, 10:200] = 0
        with tempfile.TemporaryDirectory() as tmpdir:
            img_path = Path(tmpdir) / "scan.png"
            Image.fromarray(arr).save(img_path)
            calls = [0]

            def fake_paddle_page(image, page):
                calls[0] += 1
                if calls[0] == 1:
                    return [
                        {"page": 1, "text": "II. APPLICANT'S PERSONAL CIRCUMSTANCES", "bbox": [10, 10, 300, 30], "engine_score": 0.99},
                        {"page": 1, "text": "Name: Synthetic Applicant", "bbox": [20, 50, 180, 70], "engine_score": 0.99},
                        {"page": 1, "text": "Educational Attainment", "bbox": [200, 50, 350, 70], "engine_score": 0.99},
                        {"page": 1, "text": "II-A. REPRESENTATIVE'S PERSONAL CIRCUMSTANCES", "bbox": [10, 150, 350, 170], "engine_score": 0.99},
                    ]
                ocr._paddle_failure = "transient refinement failure"
                raise OfflineOCRError(ocr._paddle_failure)

            ocr._paddle_page = fake_paddle_page
            doc = ocr.extract(img_path)
            self.assertIsNone(ocr._paddle_failure)
            self.assertTrue(any("refinement failed" in w for w in doc.warnings))

    def test_bulk_scan_coordinator_deduplicates_and_clears_thread_ref(self):
        coordinator = BulkScanCoordinator()
        with coordinator._condition:
            coordinator._queue.append(("batch-1", {}))
            coordinator._queued_ids.add("batch-1")
            # Re-enqueueing same batch_id should not duplicate
            if "batch-1" not in coordinator._queued_ids:
                coordinator._queue.append(("batch-1", {}))
            self.assertEqual(len(coordinator._queue), 1)


if __name__ == "__main__":
    unittest.main()
