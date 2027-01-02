import type { CheckboxStates } from '../features/documentExtraction/paperReviewState';
import { apiClient } from '../api/client';
import { withExtractionDeadline } from '../features/documentExtraction/requestDeadline';
import type { ClientRecord } from '../types';

export type PaperSection = 'applicant_personal_circumstances' | 'representative_personal_circumstances';
export type PaperSections = Record<PaperSection, Record<string, string>>;
export type PaperSchema = Record<PaperSection, [string, string][]>;
export type FieldEvidence = { page: number; bbox: [number, number, number, number]; highlight_bbox?: [number, number, number, number] | null; source_text?: string; location_kind?: 'label_answer_area'; location_note?: string };
export type SavedPaperIntake = { source_draft_id?: string | null; candidate_snapshot?: PaperExtraction['extracted_data'] | null; document_id: number; sections: PaperSections; checkbox_states?: CheckboxStates | null; unreadable_fields: string[]; field_reviews?: import('../features/documentExtraction/paperReviewState').FieldReviews | null };
export type PaperExtraction = {
  document_id: number;
  source_draft_id?: string;
  extracted_data: { intake_scope: string; sections: PaperSections; checkbox_states?: CheckboxStates | null; diagnostics: { rejected_candidates?: Record<string, string[]>; warnings: string[]; uncertain_fields?: string[]; field_states?: Record<string, string>; field_evidence?: Record<string, FieldEvidence>; page_count?: number; processing_mode?: 'section_crops' | 'whole_page'; capture_processing?: unknown; image_preparation?: {original_retained:boolean;selected_copy:boolean} }; extraction_mode: string };
};
export async function getPaperSchema(signal?: AbortSignal) {
  return (await apiClient.get<PaperSchema>('/pao-intakes/schema', { signal })).data;
}
export async function prepareCameraCapture(original: File, signal: AbortSignal) {
  const form = new FormData(); form.append('file', original);
  const {data} = await apiClient.post<{image_base64:string;boundary_confident:boolean;rotation:number;warnings:string[]}>('/pao-intakes/prepare-camera', form, {signal});
  const bytes=Uint8Array.from(atob(data.image_base64), c=>c.charCodeAt(0));
  return {...data,file:new File([bytes], 'camera-prepared.png', {type:'image/png'})};
}
export type PaperCropPlan = { corners:number[][]; rotation:number; sections:{part_ii:number[];part_iia:number[]}; document_reviewed:true;sections_reviewed:true };
export type PaperCaptureAnalysis = {document:{corners:number[][];confidence:string};rotation:number;page:{preview:string};sections:{part_ii:number[];part_iia:number[];confidence:string};warnings:string[]};
export async function analyzePaperCapture(file:File,signal:AbortSignal,corners?:number[][],rotation=0) {
  const form=new FormData();form.append('file',file);form.append('rotation',String(rotation));
  if(corners)form.append('corners_json',JSON.stringify(corners));
  return (await apiClient.post<PaperCaptureAnalysis>('/pao-intakes/capture-analyze',form,{signal,timeout:200000})).data;
}
export async function extractPaper(file: File, signal: AbortSignal, mode: 'offline' | 'auto' = 'offline', selection?: File | PaperCropPlan) {
  const form = new FormData();
  const original=selection instanceof File?selection:undefined;
  form.append('file', original ?? file);
  if(original && original !== file) form.append('ocr_image', file);
  if(selection && !(selection instanceof File))form.append('crop_plan',JSON.stringify(selection));
  return withExtractionDeadline(async (deadlineSignal) => (await apiClient.post<PaperExtraction>(
    '/upload-document/', form, { params: { extraction_target: 'paper_intake', extraction_mode: mode }, signal: deadlineSignal },
  )).data, Number(import.meta.env.VITE_DOCUMENT_EXTRACTION_TIMEOUT_MS) || 200000, signal);
}
export async function savePaper(documentId: number, sections: PaperSections, clientId?: string, checkboxStates?: CheckboxStates, sourceDraftId?: string, unreadableFields?: string[]) {
  return (await apiClient.request<ClientRecord>({ method: clientId ? 'patch' : 'post', url: clientId ? `/pao-intakes/${clientId}` : '/pao-intakes/', data: {
    document_id: documentId, sections, reviewed: true, ...(sourceDraftId ? { source_draft_id: sourceDraftId } : {}), ...(checkboxStates ? { checkbox_states: checkboxStates } : {}), ...(unreadableFields ? { unreadable_fields: unreadableFields } : {}),
  } })).data;
}
export async function getPaperScan(documentId: number, signal: AbortSignal) {
  return (await apiClient.get<Blob>(`/pao-intakes/documents/${documentId}`, { responseType: 'blob', signal })).data;
}
export async function getPaperPage(documentId: number, page: number, signal: AbortSignal) {
  const response = await apiClient.get<Blob>(`/pao-intakes/documents/${documentId}/pages/${page}`, { responseType: 'blob', signal });
  return { blob: response.data, pageCount: Number(response.headers['x-page-count']) || 1 };
}
export async function rereadPaper(documentId: number, signal: AbortSignal, mode: 'offline' | 'auto' = 'offline') {
  return withExtractionDeadline(async deadlineSignal => (await apiClient.post<PaperExtraction>(
    `/pao-intakes/documents/${documentId}/extract`, undefined, { signal: deadlineSignal, params: { extraction_mode: mode } },
  )).data, Number(import.meta.env.VITE_DOCUMENT_EXTRACTION_TIMEOUT_MS) || 200000, signal);
}

export type BulkScanItemStatus = 'queued' | 'processing' | 'completed' | 'failed' | 'cancelled';

export type BulkScanItem = {
  item_id: number;
  position: number;
  original_filename: string;
  document_id: number | null;
  draft_id: string | null;
  status: BulkScanItemStatus;
  error_message: string | null;
  reviewed: boolean;
  client_id: number | null;
};

export type BulkScanBatch = {
  batch_id: string;
  status: 'queued' | 'processing' | 'completed' | 'completed_with_errors' | 'failed' | 'cancelled';
  total_files: number;
  completed_files: number;
  failed_files: number;
  queued_files: number;
  processing_files: number;
  cancelled_files: number;
  reviewed_files: number;
  created_at: string | null;
  updated_at: string | null;
  items: BulkScanItem[];
};

export type WaitingBulkBatch = BulkScanBatch & { scanned_by: string };

export async function uploadBulkPaper(files: File[], signal?: AbortSignal): Promise<BulkScanBatch> {
  const form = new FormData();
  for (const file of files) {
    form.append('files', file);
  }
  return (await apiClient.post<BulkScanBatch>('/pao-intakes/bulk-upload', form, { signal })).data;
}

export async function getBulkScanBatch(batchId: string, signal?: AbortSignal): Promise<BulkScanBatch> {
  return (await apiClient.get<BulkScanBatch>(`/pao-intakes/bulk-batches/${batchId}`, { signal })).data;
}

/** Batches scanned earlier that still have sheets to scan or review. */
export async function listWaitingBulkBatches(signal?: AbortSignal): Promise<WaitingBulkBatch[]> {
  return (await apiClient.get<WaitingBulkBatch[]>('/pao-intakes/bulk-batches', { signal })).data;
}

export async function cancelBulkScanBatch(batchId: string): Promise<BulkScanBatch> {
  return (await apiClient.post<BulkScanBatch>(`/pao-intakes/bulk-batches/${batchId}/cancel`)).data;
}

export async function retryBulkScanBatch(batchId: string): Promise<BulkScanBatch> {
  return (await apiClient.post<BulkScanBatch>(`/pao-intakes/bulk-batches/${batchId}/retry-failed`)).data;
}

export async function getPaperDraft(draftId: string, signal?: AbortSignal): Promise<PaperExtraction> {
  return (await apiClient.get<PaperExtraction>(`/pao-intakes/drafts/${draftId}`, { signal })).data;
}
