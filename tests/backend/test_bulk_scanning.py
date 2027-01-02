"""Unit & API tests for sequential offline bulk scanning, fault isolation, cancel, retry, and drafts."""

import io
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import models
from bulk_scan_queue import fail_interrupted_batches, process_bulk_batch
from extraction_runtime import ExtractionBusy, ExtractionTimeout
from paper_checkboxes import unknown_boxes
from paper_intake import APPLICANT, extract_paper_intake
from routers.intakes import register_intake_routes


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type, _compiler, **_kw):
    return "JSON"


def _png_bytes(color="white", size=(120, 160)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


class BulkScanningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.upload_dir = Path(self.tmp.name)
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        for table in (
            models.Role.__table__,
            models.User.__table__,
            models.Client.__table__,
            models.ClientDetails.__table__,
            models.IntakeRecord.__table__,
            models.Case.__table__,
            models.Document.__table__,
            models.ExtractedMetadata.__table__,
            models.PaperExtractionDraft.__table__,
            models.ReviewedPaperIntake.__table__,
            models.BulkScanBatch.__table__,
            models.BulkScanItem.__table__,
        ):
            table.create(bind=self.engine, checkfirst=True)
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        with self.SessionLocal() as db:
            role = models.Role(role_id=1, role_name="staff", permissions="clients,cases,documents")
            user = models.User(
                user_id=7,
                role_id=1,
                username="synthetic.staff",
                email="synthetic.staff@example.test",
                full_name="Synthetic Staff",
                password_hash="unused",
                approval_status="approved",
                is_active=True,
            )
            other = models.User(
                user_id=8,
                role_id=1,
                username="other.staff",
                email="other.staff@example.test",
                full_name="Other Staff",
                password_hash="unused",
                approval_status="approved",
                is_active=True,
            )
            db.add_all([role, user, other])
            db.commit()

        self.active_user = SimpleNamespace(user_id=7, role=SimpleNamespace(role_name="staff"))
        self.audit_events = []
        self.extract_fn = self._default_extract
        self.dispatched_batches = []

        app = FastAPI()

        def get_db():
            db = self.SessionLocal()
            try:
                yield db
            finally:
                db.close()

        def write_audit(db, user_id, action, target_entity, description="", entity_id=None, request=None):
            self.audit_events.append((user_id, action, target_entity, description, entity_id))

        def enqueue_sync(batch_id, **kwargs):
            self.dispatched_batches.append((batch_id, kwargs))

        register_intake_routes(
            app,
            current_user=lambda: self.active_user,
            get_db=get_db,
            is_admin=lambda u: getattr(getattr(u, "role", None), "role_name", "") == "admin",
            ensure_case_access=lambda *_a: None,
            ensure_client_access=lambda *_a: None,
            get_client_payload=lambda c: {"client_id": c.client_id},
            commit_or_client_error=lambda db, _op: db.commit(),
            write_audit=write_audit,
            upload_dir=self.upload_dir,
            document_content_types={
                ".png": {"image/png"},
                ".jpg": {"image/jpeg"},
                ".jpeg": {"image/jpeg"},
                ".webp": {"image/webp"},
                ".pdf": {"application/pdf"},
            },
            max_document_bytes=25 * 1024 * 1024,
            get_extract_document=lambda: self.extract_fn,
            session_factory=self.SessionLocal,
            enqueue_bulk_fn=enqueue_sync,
        )
        self.client = TestClient(app)

    def tearDown(self):
        self.engine.dispose()
        self.tmp.cleanup()

    def _default_extract(self, path, mode, target):
        self.assertEqual(mode, "offline")
        self.assertEqual(target, "paper_intake")
        res = extract_paper_intake("")
        res["sections"][APPLICANT]["name"] = f"SYNTHETIC {Path(path).stem[:8]}"
        res["extraction_mode"] = "OFFLINE_PAPER_INTAKE"
        res["checkbox_states"] = unknown_boxes()
        return res

    def _upload(self, *names):
        resp = self.client.post(
            "/api/pao-intakes/bulk-upload",
            files=[("files", (name, _png_bytes(), "image/png")) for name in names],
        )
        self.assertEqual(resp.status_code, 202, resp.text)
        return resp.json()["batch_id"]

    def _waiting(self):
        resp = self.client.get("/api/pao-intakes/bulk-batches")
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()

    def test_earlier_scans_wait_for_their_owner_until_reviewed(self):
        batch_id = self._upload("sheet1.png")
        kwargs = self.dispatched_batches[0][1]
        process_bulk_batch(batch_id, **kwargs)

        waiting = self._waiting()
        self.assertEqual([row["batch_id"] for row in waiting], [batch_id])
        self.assertEqual(waiting[0]["scanned_by"], "Synthetic Staff")
        item = waiting[0]["items"][0]
        self.assertEqual(self.client.get(f"/api/pao-intakes/drafts/{item['draft_id']}").status_code, 200)

        self.active_user = SimpleNamespace(user_id=8, role=SimpleNamespace(role_name="staff"))
        self.assertEqual(self._waiting(), [])
        self.active_user = SimpleNamespace(user_id=8, role=SimpleNamespace(role_name="admin"))
        self.assertEqual(len(self._waiting()), 1)

        with self.SessionLocal() as db:
            db.add(models.Client(client_id=50, name="SYNTHETIC CLIENT"))
            db.add(models.ReviewedPaperIntake(
                client_id=50, document_id=item["document_id"], reviewed_by=7, sections={}, unreadable_fields=[],
            ))
            db.commit()
        self.assertEqual(self._waiting(), [])

    def test_sheets_cut_off_by_a_restart_can_be_retried(self):
        batch_id = self._upload("sheet1.png", "sheet2.png")
        with self.SessionLocal() as db:
            db.get(models.BulkScanBatch, batch_id).status = "processing"
            db.query(models.BulkScanItem).filter_by(batch_id=batch_id, position=0).one().status = "processing"
            db.commit()

        self.assertEqual(fail_interrupted_batches(self.SessionLocal), 2)
        self.assertEqual(fail_interrupted_batches(self.SessionLocal), 0)
        batch = self._waiting()[0]
        self.assertEqual((batch["status"], batch["failed_files"]), ("completed_with_errors", 2))

        retried = self.client.post(f"/api/pao-intakes/bulk-batches/{batch_id}/retry-failed").json()
        self.assertEqual(retried["queued_files"], 2)
        process_bulk_batch(batch_id, **self.dispatched_batches[-1][1])
        self.assertEqual(self.client.get(f"/api/pao-intakes/bulk-batches/{batch_id}").json()["completed_files"], 2)

    def test_bulk_upload_processes_valid_files_and_isolates_invalid_and_failing_items(self):
        calls = []

        def flaky_extract(path, mode, target):
            calls.append((path, mode, target))
            if len(calls) == 1:
                raise ExtractionBusy("busy once")
            if len(calls) == 3:
                raise ExtractionTimeout("timed out on second sheet")
            return self._default_extract(path, mode, target)

        self.extract_fn = flaky_extract

        resp = self.client.post(
            "/api/pao-intakes/bulk-upload",
            files=[
                ("files", ("sheet1.png", _png_bytes("white"), "image/png")),
                ("files", ("not_supported.txt", b"hello", "text/plain")),
                ("files", ("sheet2.png", _png_bytes("gray"), "image/png")),
                ("files", ("sheet3.png", _png_bytes("lightgray"), "image/png")),
            ],
        )
        self.assertEqual(resp.status_code, 202, resp.text)
        batch = resp.json()
        self.assertEqual(batch["total_files"], 4)
        self.assertEqual(batch["failed_files"], 1)  # unsupported txt
        self.assertEqual(batch["queued_files"], 3)
        self.assertEqual(len(self.dispatched_batches), 1)

        batch_id, kwargs = self.dispatched_batches.pop(0)
        process_bulk_batch(batch_id, busy_retry_attempts=3, busy_retry_delay_seconds=0.0, **kwargs)

        status = self.client.get(f"/api/pao-intakes/bulk-batches/{batch_id}")
        self.assertEqual(status.status_code, 200)
        data = status.json()
        self.assertEqual(data["status"], "completed_with_errors")
        self.assertEqual(data["completed_files"], 2)
        self.assertEqual(data["failed_files"], 2)
        self.assertEqual([item["status"] for item in data["items"]], ["completed", "failed", "failed", "completed"])

        # Fetch draft for completed sheet1
        draft_id = data["items"][0]["draft_id"]
        self.assertIsNotNone(draft_id)
        draft_resp = self.client.get(f"/api/pao-intakes/drafts/{draft_id}")
        self.assertEqual(draft_resp.status_code, 200)
        self.assertEqual(draft_resp.json()["extracted_data"]["extraction_mode"], "OFFLINE_PAPER_INTAKE")

        # Other non-admin user cannot view this batch
        self.active_user = SimpleNamespace(user_id=8, role=SimpleNamespace(role_name="staff"))
        self.assertEqual(self.client.get(f"/api/pao-intakes/bulk-batches/{batch_id}").status_code, 403)

        # Owner retries failed items; sheet2 succeeds while unsupported txt (no document_id) remains failed
        self.active_user = SimpleNamespace(user_id=7, role=SimpleNamespace(role_name="staff"))
        self.extract_fn = self._default_extract
        retry = self.client.post(f"/api/pao-intakes/bulk-batches/{batch_id}/retry-failed")
        self.assertEqual(retry.status_code, 200)
        batch_id, kwargs = self.dispatched_batches.pop(0)
        process_bulk_batch(batch_id, busy_retry_attempts=2, busy_retry_delay_seconds=0.0, **kwargs)

        after_retry = self.client.get(f"/api/pao-intakes/bulk-batches/{batch_id}").json()
        self.assertEqual(after_retry["completed_files"], 3)
        self.assertEqual(after_retry["failed_files"], 1)
        actions = [ev[1] for ev in self.audit_events]
        self.assertIn("Bulk Scan Uploaded", actions)
        self.assertIn("Bulk Scan Completed", actions)
        self.assertIn("Bulk Scan Retried", actions)

    def test_bulk_upload_enforces_batch_limit_and_cancel_stops_queued_items(self):
        too_many = [("files", (f"s{i}.png", _png_bytes(), "image/png")) for i in range(21)]
        resp = self.client.post("/api/pao-intakes/bulk-upload", files=too_many)
        self.assertEqual(resp.status_code, 400)

        resp2 = self.client.post(
            "/api/pao-intakes/bulk-upload",
            files=[
                ("files", ("a.png", _png_bytes(), "image/png")),
                ("files", ("b.png", _png_bytes(), "image/png")),
            ],
        )
        self.assertEqual(resp2.status_code, 202)
        batch_id = resp2.json()["batch_id"]
        cancelled = self.client.post(f"/api/pao-intakes/bulk-batches/{batch_id}/cancel")
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json()["status"], "cancelled")
        self.assertEqual(cancelled.json()["cancelled_files"], 2)

    def test_batch_error_between_sheets_leaves_every_sheet_retryable(self):
        resp = self.client.post(
            "/api/pao-intakes/bulk-upload",
            files=[("files", (f"{name}.png", _png_bytes(), "image/png")) for name in "abc"],
        )
        batch_id, kwargs = self.dispatched_batches.pop(0)
        opened = []

        def failing_session():
            session = self.SessionLocal()
            opened.append(session)
            real_get, reads = session.get, []

            def get(model, key, *args, **options):
                if model is models.BulkScanItem:
                    reads.append(key)
                    # Sheet 1 is read twice (before and after OCR); fail on sheet 2.
                    if len(reads) == 3:
                        raise RuntimeError("synthetic connection loss between sheets")
                return real_get(model, key, *args, **options)

            session.get = get
            return session

        with self.assertRaises(RuntimeError):
            process_bulk_batch(batch_id, **{**kwargs, "session_factory": failing_session})
        data = self.client.get(f"/api/pao-intakes/bulk-batches/{batch_id}").json()
        self.assertEqual([item["status"] for item in data["items"]], ["completed", "failed", "failed"])
        self.assertEqual((data["status"], data["failed_files"]), ("completed_with_errors", 2))

        retry = self.client.post(f"/api/pao-intakes/bulk-batches/{batch_id}/retry-failed")
        self.assertEqual(retry.status_code, 200, retry.text)
        batch_id, kwargs = self.dispatched_batches.pop(0)
        process_bulk_batch(batch_id, **kwargs)
        done = self.client.get(f"/api/pao-intakes/bulk-batches/{batch_id}").json()
        self.assertEqual((done["status"], done["completed_files"]), ("completed", 3))

    def test_long_pdf_is_archived_with_the_reason_ocr_failed(self):
        pages = [Image.new("RGB", (60, 80), "white") for _ in range(12)]
        pdf = io.BytesIO()
        pages[0].save(pdf, "PDF", save_all=True, append_images=pages[1:])
        resp = self.client.post(
            "/api/pao-intakes/bulk-upload", files=[("files", ("long.pdf", pdf.getvalue(), "application/pdf"))]
        )
        item = resp.json()["items"][0]
        self.assertEqual(item["status"], "queued", item["error_message"])
        self.assertIsNotNone(item["document_id"])

        from ai_service import process_document

        batch_id, kwargs = self.dispatched_batches.pop(0)
        process_bulk_batch(batch_id, **{**kwargs, "extract_fn": process_document})
        item = self.client.get(f"/api/pao-intakes/bulk-batches/{batch_id}").json()["items"][0]
        self.assertEqual(item["status"], "failed")
        self.assertIn("1 to 8 pages", item["error_message"])

        page = self.client.get(f"/api/pao-intakes/documents/{item['document_id']}/pages/12")
        self.assertEqual(page.status_code, 200, page.text[:200])
        self.assertEqual(page.headers["X-Page-Count"], "12")

    def test_pdf_library_is_never_used_by_two_threads_at_once(self):
        from paper_capture import load_capture
        from upload_validation import verify_pdf

        source = self.upload_dir / "one-page.pdf"
        Image.new("RGB", (60, 80), "white").save(source, "PDF")
        with self.SessionLocal() as db:
            db.add(models.Document(document_id=501, uploaded_by=7, document_type="application/pdf",
                                   encrypted_file_path=str(source), ocr_status="FAILED"))
            db.commit()

        import pypdfium2

        guard, active, most = threading.Lock(), [], []
        real = pypdfium2.PdfDocument

        class WatchedPdf(real):
            def __init__(self, *args, **kwargs):
                with guard:
                    active.append(self)
                    most.append(len(active))
                time.sleep(0.1)
                super().__init__(*args, **kwargs)

            def close(self, *args, **kwargs):
                super().close(*args, **kwargs)
                with guard:
                    if self in active:
                        active.remove(self)

        errors = []

        def run(work):
            try:
                work()
            except Exception as exc:  # reported below, outside the thread
                errors.append(exc)

        def view_page():
            self.assertEqual(self.client.get("/api/pao-intakes/documents/501/pages/1").status_code, 200)

        with patch.object(pypdfium2, "PdfDocument", WatchedPdf):
            threads = [threading.Thread(target=run, args=(work,)) for work in
                       (lambda: verify_pdf(source), lambda: load_capture(source), view_page)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=20)
        self.assertEqual(errors, [])
        self.assertEqual((len(most), max(most)), (3, 1))


if __name__ == "__main__":
    unittest.main()
