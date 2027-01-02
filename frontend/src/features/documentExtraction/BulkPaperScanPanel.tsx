import { useEffect, useMemo, useRef, useState } from 'react';
import { AxiosError } from 'axios';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileText,
  FileUp,
  Loader2,
  RotateCcw,
  ShieldCheck,
  Trash2,
  XCircle,
} from 'lucide-react';
import toast from 'react-hot-toast';
import { assessImageQuality, type ImageQualityReport } from './imageQuality';
import { PaperIntakeReview } from './PaperIntakeReview';
import {
  cancelBulkScanBatch,
  getBulkScanBatch,
  getPaperDraft,
  listWaitingBulkBatches,
  retryBulkScanBatch,
  uploadBulkPaper,
  type BulkScanBatch,
  type BulkScanItem,
  type PaperExtraction,
  type WaitingBulkBatch,
} from '../../services/paperIntakeService';
import type { ClientRecord } from '../../types';

const MAX_BATCH_FILES = 20;

type QueuedLocalFile = {
  id: string;
  file: File;
  quality?: ImageQualityReport;
};

function errorText(error: unknown): string {
  const detail = error instanceof AxiosError ? error.response?.data?.detail : undefined;
  return typeof detail === 'string' ? detail : error instanceof Error ? error.message : 'Bulk scan request failed.';
}

function statusPill(item: BulkScanItem) {
  if (item.reviewed) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
        <CheckCircle2 size={13} aria-hidden="true" /> Reviewed
      </span>
    );
  }
  if (item.status === 'completed') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-[#F3E8F9] px-2.5 py-0.5 text-xs font-semibold text-[#542F69]">
        <CheckCircle2 size={13} aria-hidden="true" /> Ready for Review
      </span>
    );
  }
  if (item.status === 'processing') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-sky-100 px-2.5 py-0.5 text-xs font-semibold text-sky-800">
        <Loader2 size={13} className="animate-spin" aria-hidden="true" /> Scanning…
      </span>
    );
  }
  if (item.status === 'queued') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
        <Clock size={13} aria-hidden="true" /> Queued
      </span>
    );
  }
  if (item.status === 'cancelled') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
        <XCircle size={13} aria-hidden="true" /> Cancelled
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2.5 py-0.5 text-xs font-semibold text-rose-800">
      <XCircle size={13} aria-hidden="true" /> Failed
    </span>
  );
}

export function BulkPaperScanPanel({
  onClientSaved,
  onReviewActiveChange,
  onClose,
}: {
  onClientSaved: (client: ClientRecord) => void;
  onReviewActiveChange?: (reviewing: boolean) => void;
  onClose: () => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [selectedFiles, setSelectedFiles] = useState<QueuedLocalFile[]>([]);
  const [uploadError, setUploadError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [batch, setBatch] = useState<BulkScanBatch | null>(null);
  const [activeItemId, setActiveItemId] = useState<number | null>(null);
  const [activeDraft, setActiveDraft] = useState<PaperExtraction | null>(null);
  const [loadingDraft, setLoadingDraft] = useState(false);
  const [waiting, setWaiting] = useState<WaitingBulkBatch[]>([]);
  const [waitingError, setWaitingError] = useState('');

  const isRunning = batch?.status === 'queued' || batch?.status === 'processing';

  useEffect(() => {
    onReviewActiveChange?.(activeDraft !== null);
  }, [activeDraft, onReviewActiveChange]);

  const activeBatchId = batch?.batch_id ?? null;

  useEffect(() => {
    if (activeBatchId) return;
    const controller = new AbortController();
    listWaitingBulkBatches(controller.signal)
      .then((rows) => {
        setWaiting(rows);
        setWaitingError('');
      })
      .catch((error) => {
        if (!controller.signal.aborted) setWaitingError(errorText(error));
      });
    return () => controller.abort();
  }, [activeBatchId]);

  useEffect(() => {
    if (!activeBatchId || !isRunning) return;
    const controller = new AbortController();
    const timer = window.setInterval(() => {
      void getBulkScanBatch(activeBatchId, controller.signal)
        .then((next) => {
          if (!controller.signal.aborted) setBatch(next);
        })
        .catch(() => {
          /* keep polling on transient local delay */
        });
    }, 1500);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [activeBatchId, isRunning]);

  const readyToReview = useMemo(
    () => (batch?.items ?? []).filter((item) => item.status === 'completed' && item.draft_id && !item.reviewed),
    [batch],
  );

  const retryableCount = useMemo(
    () => (batch?.items ?? []).filter((item) => (item.status === 'failed' || item.status === 'cancelled') && item.document_id !== null).length,
    [batch],
  );

  function addFiles(fileList: FileList | File[]) {
    setUploadError('');
    const incoming = Array.from(fileList);
    const valid: QueuedLocalFile[] = [];
    const rejected: string[] = [];

    for (const file of incoming) {
      if (!/\.(jpe?g|jfif|png|webp|pdf)$/i.test(file.name) || file.size === 0 || file.size > 25 * 1024 * 1024) {
        rejected.push(`${file.name} (invalid format or > 25 MB)`);
        continue;
      }
      valid.push({ id: `${file.name}-${file.size}-${crypto.randomUUID()}`, file });
    }

    setSelectedFiles((prev) => {
      const combined = [...prev, ...valid];
      if (combined.length > MAX_BATCH_FILES) {
        setUploadError(`Maximum ${MAX_BATCH_FILES} sheets per bulk batch. Extra files were skipped.`);
        return combined.slice(0, MAX_BATCH_FILES);
      }
      if (rejected.length > 0) {
        setUploadError(`Skipped unsupported files: ${rejected.join(', ')}`);
      }
      return combined;
    });

    for (const entry of valid) {
      void assessImageQuality(entry.file).then((quality) => {
        setSelectedFiles((prev) => prev.map((item) => (item.id === entry.id ? { ...item, quality } : item)));
      });
    }
  }

  async function startBatch() {
    if (selectedFiles.length === 0 || submitting) return;
    setSubmitting(true);
    setUploadError('');
    try {
      const created = await uploadBulkPaper(selectedFiles.map((item) => item.file));
      setBatch(created);
      setSelectedFiles([]);
      toast.success(`Queued ${created.total_files} sheet(s) for local offline OCR.`);
    } catch (error) {
      setUploadError(errorText(error));
    } finally {
      setSubmitting(false);
    }
  }

  async function openItemForReview(item: BulkScanItem) {
    if (!item.draft_id || loadingDraft) return;
    setLoadingDraft(true);
    setUploadError('');
    try {
      const draft = await getPaperDraft(item.draft_id);
      setActiveItemId(item.item_id);
      setActiveDraft(draft);
    } catch (error) {
      setUploadError(errorText(error));
    } finally {
      setLoadingDraft(false);
    }
  }

  async function refreshBatchAndAdvance(savedClient?: ClientRecord, skippedItemId?: number) {
    if (savedClient) {
      onClientSaved(savedClient);
    }
    if (!batch) {
      setActiveDraft(null);
      setActiveItemId(null);
      return;
    }
    try {
      const updated = await getBulkScanBatch(batch.batch_id);
      setBatch(updated);
      const nextItem = updated.items.find(
        (item) =>
          item.status === 'completed' &&
          item.draft_id &&
          !item.reviewed &&
          item.item_id !== skippedItemId,
      );
      if (nextItem && nextItem.draft_id) {
        const nextDraft = await getPaperDraft(nextItem.draft_id);
        setActiveItemId(nextItem.item_id);
        setActiveDraft(nextDraft);
      } else {
        setActiveDraft(null);
        setActiveItemId(null);
        if (savedClient) {
          toast.success('All currently extracted sheets have been reviewed.');
        }
      }
    } catch {
      setActiveDraft(null);
      setActiveItemId(null);
    }
  }

  async function handleCancelRemaining() {
    if (!batch) return;
    try {
      const updated = await cancelBulkScanBatch(batch.batch_id);
      setBatch(updated);
      toast('Remaining queued sheets cancelled.');
    } catch (error) {
      setUploadError(errorText(error));
    }
  }

  async function handleRetryFailed() {
    if (!batch) return;
    try {
      const updated = await retryBulkScanBatch(batch.batch_id);
      setBatch(updated);
      toast.success('Re-queued failed/cancelled sheets for local OCR.');
    } catch (error) {
      setUploadError(errorText(error));
    }
  }

  if (activeDraft && batch) {
    const activeItem = batch.items.find((item) => item.item_id === activeItemId);
    const activeIndex = activeItem ? activeItem.position : 0;
    return (
      <PaperIntakeReview
        key={`${activeDraft.document_id}-${activeDraft.source_draft_id}`}
        initialExtraction={activeDraft}
        batchContext={{
          index: activeIndex,
          total: batch.total_files,
          filename: activeItem?.original_filename ?? `Sheet ${activeIndex + 1}`,
          onSkip: () => void refreshBatchAndAdvance(undefined, activeItem?.item_id),
        }}
        onCancel={() => {
          setActiveDraft(null);
          setActiveItemId(null);
        }}
        onSaved={(client) => void refreshBatchAndAdvance(client)}
      />
    );
  }

  const processed = batch ? batch.completed_files + batch.failed_files + batch.cancelled_files : 0;
  const progressPct = batch && batch.total_files > 0 ? Math.round((processed / batch.total_files) * 100) : 0;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-5 sm:px-7">
        <div className="flex items-start gap-2.5 rounded-lg border border-emerald-200 bg-emerald-50/70 px-3.5 py-2.5 text-sm text-emerald-950">
          <ShieldCheck size={18} className="mt-0.5 shrink-0 text-emerald-700" aria-hidden="true" />
          <div>
            <p className="font-semibold">Sequential 100% Offline Bulk OCR</p>
            <p className="text-xs leading-5 text-emerald-900/85">
              Upload up to {MAX_BATCH_FILES} PAO interview sheets at once. Sheets are processed sequentially on this local machine with zero cloud data transfer, then reviewed one by one before saving.
            </p>
          </div>
        </div>

        {!batch && (
          <>
            {waitingError && (
              <p role="alert" className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
                Earlier scans could not be listed. {waitingError}
              </p>
            )}
            {waiting.length > 0 && (
              <section aria-labelledby="waiting-scans" className="rounded-xl border border-slate-200 bg-white">
                <div className="border-b border-slate-200 px-4 py-3">
                  <h3 id="waiting-scans" className="text-sm font-semibold text-slate-900">Scanned earlier, waiting for you</h3>
                  <p className="mt-0.5 text-xs text-slate-600">
                    Scan at the receiving area, then open the batch here to review it on any computer with the same account.
                  </p>
                </div>
                <ul className="divide-y divide-slate-200">
                  {waiting.map((row) => {
                    const ready = row.items.filter((item) => item.status === 'completed' && !item.reviewed).length;
                    const scanning = row.queued_files + row.processing_files;
                    return (
                      <li key={row.batch_id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm">
                        <div className="min-w-0 flex-1">
                          <p className="font-medium text-slate-900">
                            {row.created_at ? new Date(row.created_at).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' }) : 'Earlier batch'}
                            {row.scanned_by && ` · ${row.scanned_by}`}
                          </p>
                          <p className="mt-0.5 text-xs text-slate-600">
                            {ready} ready to review
                            {scanning > 0 && ` · ${scanning} still scanning`}
                            {row.failed_files > 0 && ` · ${row.failed_files} failed`}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => setBatch(row)}
                          aria-label={`Open batch scanned ${row.created_at ? new Date(row.created_at).toLocaleString('en-US') : 'earlier'}`}
                          className="min-h-11 rounded-lg border border-[#704389]/40 bg-white px-3.5 text-sm font-semibold text-[#704389] hover:bg-[#FAF7FC]"
                        >
                          Open
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </section>
            )}
            <button
              type="button"
              disabled={submitting}
              onClick={() => inputRef.current?.click()}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                if (e.dataTransfer.files?.length) addFiles(e.dataTransfer.files);
              }}
              className="flex min-h-32 w-full items-start gap-3 rounded-xl border-2 border-dashed border-[#BFA6CC] bg-[#FAF7FC] p-5 text-left hover:border-[#704389]"
            >
              <FileUp size={24} className="shrink-0 text-[#704389]" aria-hidden="true" />
              <span>
                <span className="block font-semibold text-slate-900">Drop multiple PAO sheets or browse files</span>
                <span className="mt-1 block text-sm leading-6 text-slate-600">
                  Select up to {MAX_BATCH_FILES} files · JPG, PNG, WEBP, or PDF (max 25 MB each)
                </span>
              </span>
            </button>
            <p className="text-sm text-slate-600">
              Clearer handwriting scans better.{' '}
              <a href="/writing-guide.html" target="_blank" rel="noreferrer" className="font-semibold text-[#704389] underline hover:text-[#542F69]">
                Print the “bold capital letters” slips
              </a>{' '}
              and attach one to each form.
            </p>
            <input
              ref={inputRef}
              type="file"
              multiple
              accept=".jpg,.jpeg,.jfif,.png,.webp,.pdf"
              tabIndex={-1}
              aria-label="Choose multiple PAO sheets"
              className="hidden"
              disabled={submitting}
              onChange={(e) => {
                if (e.target.files?.length) addFiles(e.target.files);
                e.target.value = '';
              }}
            />

            {selectedFiles.length > 0 && (
              <div className="space-y-2.5">
                <div className="flex items-center justify-between">
                  <p className="text-sm font-semibold text-slate-800">
                    Selected Sheets ({selectedFiles.length} / {MAX_BATCH_FILES})
                  </p>
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => setSelectedFiles([])}
                    className="text-xs font-semibold text-slate-600 underline hover:text-slate-900"
                  >
                    Clear all
                  </button>
                </div>
                <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
                  {selectedFiles.map((entry, idx) => (
                    <li key={entry.id} className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-sm">
                      <div className="flex min-w-0 flex-1 items-start gap-2.5">
                        <FileText size={18} className="mt-0.5 shrink-0 text-[#704389]" aria-hidden="true" />
                        <div className="min-w-0 flex-1">
                          <p className="truncate font-medium text-slate-900">
                            {idx + 1}. {entry.file.name}
                          </p>
                          <p className="text-xs text-slate-500">
                            {(entry.file.size / 1024 / 1024).toFixed(2)} MB
                            {entry.quality?.width && entry.quality?.height
                              ? ` · ${entry.quality.width}×${entry.quality.height}px`
                              : ''}
                          </p>
                          {entry.quality && entry.quality.warnings.length > 0 && (
                            <p className="mt-1 flex items-center gap-1 text-xs text-amber-800">
                              <AlertTriangle size={13} className="shrink-0" aria-hidden="true" />
                              {entry.quality.warnings[0]}
                            </p>
                          )}
                        </div>
                      </div>
                      <button
                        type="button"
                        disabled={submitting}
                        aria-label={`Remove ${entry.file.name}`}
                        onClick={() => setSelectedFiles((prev) => prev.filter((item) => item.id !== entry.id))}
                        className="rounded-md p-1.5 text-slate-400 hover:bg-slate-100 hover:text-rose-600"
                      >
                        <Trash2 size={15} aria-hidden="true" />
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}

        {batch && (
          <div className="space-y-4">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="text-sm font-semibold text-slate-900">
                    Batch Progress: {processed} of {batch.total_files} processed ({progressPct}%)
                  </p>
                  <p className="mt-0.5 text-xs text-slate-600">
                    {batch.completed_files} extracted · {batch.reviewed_files} reviewed · {batch.failed_files} failed
                    {batch.queued_files + batch.processing_files > 0
                      ? ` · ${batch.queued_files + batch.processing_files} remaining`
                      : ''}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {isRunning && (
                    <button
                      type="button"
                      onClick={() => void handleCancelRemaining()}
                      className="rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-50"
                    >
                      Cancel remaining
                    </button>
                  )}
                  {!isRunning && retryableCount > 0 && (
                    <button
                      type="button"
                      onClick={() => void handleRetryFailed()}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                    >
                      <RotateCcw size={13} aria-hidden="true" /> Retry failed ({retryableCount})
                    </button>
                  )}
                  {readyToReview.length > 0 && (
                    <button
                      type="button"
                      disabled={loadingDraft}
                      onClick={() => void openItemForReview(readyToReview[0])}
                      className="rounded-lg bg-[#704389] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[#5f3675] disabled:opacity-50"
                    >
                      {loadingDraft ? 'Opening draft…' : `Review Next (${readyToReview.length} ready)`}
                    </button>
                  )}
                </div>
              </div>
              <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-200">
                <div
                  className="h-full rounded-full bg-[#704389] transition-all duration-300"
                  style={{ width: `${progressPct}%` }}
                />
              </div>
            </div>

            <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
              {batch.items.map((item) => (
                <li key={item.item_id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm">
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium text-slate-900">
                      {item.position + 1}. {item.original_filename}
                    </p>
                    {item.error_message && <p className="mt-0.5 text-xs text-rose-700">{item.error_message}</p>}
                  </div>
                  <div className="flex items-center gap-2.5">
                    {statusPill(item)}
                    {item.status === 'completed' && item.draft_id && !item.reviewed && (
                      <button
                        type="button"
                        disabled={loadingDraft}
                        onClick={() => void openItemForReview(item)}
                        className="rounded-md border border-[#704389]/40 bg-white px-2.5 py-1 text-xs font-semibold text-[#704389] hover:bg-[#FAF7FC]"
                      >
                        Review
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}

        {uploadError && (
          <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
            {uploadError}
          </p>
        )}
      </div>

      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-slate-200 bg-[#F8FAFC] px-5 py-3">
        <div>
          {batch && (
            <button
              type="button"
              onClick={() => {
                setBatch(null);
                setSelectedFiles([]);
                setUploadError('');
              }}
              className="rounded-lg border border-slate-300 bg-white px-3.5 py-1.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
            >
              {isRunning ? 'Scan another batch now' : 'Start another batch'}
            </button>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-300 bg-white px-4 py-1.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
          >
            {batch ? 'Close' : 'Cancel'}
          </button>
          {!batch && (
            <button
              type="button"
              disabled={selectedFiles.length === 0 || submitting}
              onClick={() => void startBatch()}
              className="rounded-lg bg-[#704389] px-4 py-1.5 text-sm font-semibold text-white hover:bg-[#5f3675] disabled:opacity-50"
            >
              {submitting ? 'Uploading batch…' : `Start Bulk OCR (${selectedFiles.length})`}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
