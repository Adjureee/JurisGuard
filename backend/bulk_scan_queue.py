"""Sequential local-only bulk scan queue backed by the warm ExtractionWorker.

Feeds one queued document at a time into the local offline PaddleOCR worker so
models remain warm in memory and concurrent bulk uploads never collide with the
single-flight worker lock (HTTP 503 ExtractionBusy).
"""

from __future__ import annotations

import asyncio
import inspect
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import models
from extraction_mapping import ocr_status_for_result, public_extraction_payload
from extraction_runtime import (
    ExtractionBusy,
    ExtractionCancelled,
    ExtractionTimeout,
    ExtractionWorkerError,
)


def _run_extract(extract_fn, path: str) -> dict:
    """Invoke either a sync or async extract_document callable in offline paper_intake mode."""
    result = extract_fn(path, "offline", "paper_intake")
    if inspect.isawaitable(result):
        return asyncio.run(result)
    return result


def process_bulk_batch(
    batch_id: str,
    *,
    session_factory,
    extract_fn,
    read_archived_fn,
    store_draft_fn,
    write_audit_fn=None,
    busy_retry_attempts: int = 12,
    busy_retry_delay_seconds: float = 1.5,
) -> None:
    """Process all queued items in a BulkScanBatch sequentially with per-file fault isolation."""
    db = session_factory()
    try:
        batch = db.get(models.BulkScanBatch, batch_id)
        if batch is None:
            return
        if batch.status == "cancelled":
            for item in batch.items:
                if item.status == "queued":
                    item.status = "cancelled"
                    item.updated_at = datetime.now()
            batch.updated_at = datetime.now()
            db.commit()
            return

        batch.status = "processing"
        batch.updated_at = datetime.now()
        db.commit()

        item_ids = [
            item.item_id
            for item in db.query(models.BulkScanItem)
            .filter_by(batch_id=batch_id, status="queued")
            .order_by(models.BulkScanItem.position.asc(), models.BulkScanItem.item_id.asc())
            .all()
        ]

        for item_id in item_ids:
            db.expire_all()
            batch = db.get(models.BulkScanBatch, batch_id)
            item = db.get(models.BulkScanItem, item_id)
            if batch is None or item is None:
                break
            if batch.status == "cancelled":
                item.status = "cancelled"
                item.updated_at = datetime.now()
                db.commit()
                continue
            if item.status != "queued":
                continue

            document = db.get(models.Document, item.document_id) if item.document_id is not None else None
            if document is None or not document.encrypted_file_path:
                item.status = "failed"
                item.error_message = "Uploaded document file is missing."
                item.updated_at = datetime.now()
                db.commit()
                continue

            item.status = "processing"
            item.error_message = None
            item.updated_at = datetime.now()
            document.ocr_status = "PROCESSING"
            db.commit()

            location = Path(document.encrypted_file_path)
            extracted = None
            error_msg = None
            try:
                for attempt in range(max(1, busy_retry_attempts)):
                    try:
                        if location.suffix == ".enc":
                            with TemporaryDirectory(prefix="jurisguard-bulk-") as directory:
                                source = Path(directory) / location.stem
                                source.write_bytes(read_archived_fn(location))
                                extracted = _run_extract(extract_fn, str(source))
                        else:
                            extracted = _run_extract(extract_fn, str(location))
                        break
                    except ExtractionBusy:
                        if attempt + 1 >= max(1, busy_retry_attempts):
                            error_msg = "Local OCR engine remained busy. Retry this sheet."
                            break
                        time.sleep(busy_retry_delay_seconds)
            except ExtractionTimeout:
                error_msg = "Local OCR timed out on this sheet. Retry or review manually."
            except ExtractionCancelled:
                error_msg = "Extraction was cancelled."
            except ExtractionWorkerError:
                error_msg = "Local OCR worker failed on this sheet. Retry or review manually."
            except Exception:
                # Never persist raw exception details that might contain private document text.
                error_msg = "Could not extract this sheet locally. Retry or review manually."

            db.expire_all()
            batch = db.get(models.BulkScanBatch, batch_id)
            item = db.get(models.BulkScanItem, item_id)
            document = db.get(models.Document, item.document_id) if item and item.document_id else None
            if batch is None or item is None:
                break
            if batch.status == "cancelled":
                item.status = "cancelled"
                item.updated_at = datetime.now()
                if document is not None and document.ocr_status == "PROCESSING":
                    document.ocr_status = "FAILED"
                _refresh_batch_counters(db, batch)
                db.commit()
                continue

            if error_msg is not None or extracted is None or document is None:
                item.status = "failed"
                item.error_message = error_msg or "Local OCR extraction failed."
                item.updated_at = datetime.now()
                if document is not None:
                    document.ocr_status = "FAILED"
                _refresh_batch_counters(db, batch)
                db.commit()
                continue

            try:
                public_extracted = public_extraction_payload(extracted)
                public_extracted.setdefault("diagnostics", {})["image_preparation"] = {
                    "original_retained": True,
                    "selected_copy": False,
                }
                existing_meta = (
                    db.query(models.ExtractedMetadata)
                    .filter_by(document_id=document.document_id)
                    .first()
                )
                if existing_meta is None:
                    db.add(
                        models.ExtractedMetadata(
                            document_id=document.document_id,
                            extracted_json=public_extracted,
                            verification_status="PENDING",
                        )
                    )
                else:
                    existing_meta.extracted_json = public_extracted
                    existing_meta.verification_status = "PENDING"

                draft_id = store_draft_fn(db, document.document_id, public_extracted)
                ocr_status = ocr_status_for_result(public_extracted)
                document.ocr_status = ocr_status
                item.draft_id = draft_id
                if ocr_status == "FAILED":
                    item.status = "failed"
                    # Local OCR's own reasons are fixed sentences without document content.
                    reason = (
                        public_extracted["diagnostics"].get("warnings", [])[-1:]
                        if public_extracted.get("extraction_mode") == "OFFLINE_OCR_FAILED"
                        else []
                    )
                    item.error_message = " ".join(
                        [*reason, "No readable text could be extracted locally. Review or retake the scan."]
                    )
                else:
                    item.status = "completed"
                    item.error_message = None
                item.updated_at = datetime.now()
                _refresh_batch_counters(db, batch)
                db.commit()
            except Exception:
                db.rollback()
                batch = db.get(models.BulkScanBatch, batch_id)
                item = db.get(models.BulkScanItem, item_id)
                document = db.get(models.Document, item.document_id) if item and item.document_id else None
                if item is not None:
                    item.status = "failed"
                    item.error_message = "Could not persist local extraction draft. Retry or review manually."
                    item.updated_at = datetime.now()
                if document is not None:
                    document.ocr_status = "FAILED"
                if batch is not None:
                    _refresh_batch_counters(db, batch)
                db.commit()
                continue

        db.expire_all()
        batch = db.get(models.BulkScanBatch, batch_id)
        if batch is not None:
            _refresh_batch_counters(db, batch)
            if batch.status != "cancelled":
                if batch.failed_files == 0:
                    batch.status = "completed"
                elif batch.completed_files > 0:
                    batch.status = "completed_with_errors"
                else:
                    batch.status = "failed"
            else:
                for item in batch.items:
                    if item.status == "queued":
                        item.status = "cancelled"
                        item.updated_at = datetime.now()
            batch.updated_at = datetime.now()
            if write_audit_fn is not None:
                write_audit_fn(
                    db,
                    batch.created_by,
                    "Bulk Scan Completed",
                    "bulk_scan_batch",
                    f"Batch finished: {batch.completed_files} completed, {batch.failed_files} failed of {batch.total_files}",
                    batch.batch_id,
                    None,
                )
            db.commit()
    except Exception:
        try:
            db.rollback()
            batch = db.get(models.BulkScanBatch, batch_id)
            if batch is not None and batch.status in {"queued", "processing"}:
                now = datetime.now()
                # Sheets still waiting are failed too: only failed sheets can be retried.
                for row in (
                    db.query(models.BulkScanItem)
                    .filter(
                        models.BulkScanItem.batch_id == batch_id,
                        models.BulkScanItem.status.in_(("processing", "queued")),
                    )
                    .all()
                ):
                    row.status = "failed"
                    row.error_message = "Bulk scan processing interrupted unexpectedly. Retry this sheet."
                    row.updated_at = now
                _refresh_batch_counters(db, batch)
                batch.status = "completed_with_errors" if batch.completed_files > 0 else "failed"
                batch.updated_at = now
                db.commit()
        except Exception:
            db.rollback()
        raise
    finally:
        db.close()


def _refresh_batch_counters(db, batch: models.BulkScanBatch) -> None:
    items = db.query(models.BulkScanItem).filter_by(batch_id=batch.batch_id).all()
    batch.total_files = len(items)
    batch.completed_files = sum(1 for row in items if row.status == "completed")
    batch.failed_files = sum(1 for row in items if row.status == "failed")
    batch.updated_at = datetime.now()


def fail_interrupted_batches(session_factory) -> int:
    """Call once at startup. The queue lives in memory, so unfinished sheets cannot resume by themselves.

    Marking them failed lets staff use Retry instead of waiting on a scan that never ends.
    """
    with session_factory() as db:
        now = datetime.now()
        stranded = db.query(models.BulkScanItem).filter(models.BulkScanItem.status.in_(("queued", "processing"))).all()
        batch_ids = {item.batch_id for item in stranded}
        for item in stranded:
            item.status = "failed"
            item.error_message = "The server restarted before this sheet was scanned. Choose Retry failed."
            item.updated_at = now
        for batch in db.query(models.BulkScanBatch).filter(
            models.BulkScanBatch.status.in_(("queued", "processing")) | models.BulkScanBatch.batch_id.in_(batch_ids)
        ):
            batch.failed_files = sum(1 for item in batch.items if item.status == "failed")
            if batch.status != "cancelled":
                batch.status = "completed_with_errors" if batch.failed_files else "completed"
            batch.updated_at = now
        db.commit()
        return len(stranded)


class BulkScanCoordinator:
    """Single-worker FIFO coordinator for local offline bulk scan batches."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._queue: deque[tuple[str, dict]] = deque()
        self._queued_ids: set[str] = set()
        self._thread: threading.Thread | None = None

    def enqueue(self, batch_id: str, **kwargs) -> None:
        with self._condition:
            if batch_id not in self._queued_ids:
                self._queue.append((batch_id, kwargs))
                self._queued_ids.add(batch_id)
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run_loop, name="jurisguard-bulk-ocr", daemon=True)
                self._thread.start()
            self._condition.notify()

    def _run_loop(self) -> None:
        while True:
            with self._condition:
                while not self._queue:
                    self._condition.wait(timeout=30.0)
                    if not self._queue:
                        self._thread = None
                        return
                batch_id, kwargs = self._queue.popleft()
                self._queued_ids.discard(batch_id)
            try:
                process_bulk_batch(batch_id, **kwargs)
            except Exception:
                # Guard background thread from crashing on transient DB error.
                continue


bulk_scan_coordinator = BulkScanCoordinator()
