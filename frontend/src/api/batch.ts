import { requestJson } from './client';

export type BatchChoice = { id: number; name: string; series: string | null; updated_at: string; saved: boolean };
export type BatchFolder = { path: string; free: number | null; problem: string | null };
export type BatchItem = { id: number; project_id: number; name: string; status: 'waiting' | 'exporting' | 'copying' | 'done' | 'skipped' | 'failed' | 'stopped'; note: string | null; progress: number; file: string | null };
export type Batch = { id: string; folder: string | null; clear_local: boolean; status: 'running' | 'finished' | 'stopped'; items: BatchItem[] };
export type Storage = { free: number; total: number; limit_gb: number; limits_gb: number[]; redrawn: number; unused: number; unused_count: number; prepared: number; exports: number; exports_count: number; media: number; sounds: number };

const post = <T,>(url: string, body?: unknown) => requestJson<T>(url, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) });
export const getBatchChoices = (folder?: string | null) => requestJson<{ folder: BatchFolder | null; projects: BatchChoice[] }>(`/api/export-batch/choices?${folder === undefined ? 'last=true' : folder ? `folder=${encodeURIComponent(folder)}` : ''}`);
export const chooseBatchFolder = () => post<{ folder: BatchFolder | null }>('/api/export-batch/choose-folder');
export const startBatch = (project_ids: number[], folder: string | null, clear_local: boolean) => post<{ id: string }>('/api/export-batch', { project_ids, folder, clear_local });
export const getBatch = () => requestJson<{ batch: Batch | null }>('/api/export-batch');
export const stopBatch = () => post('/api/export-batch/stop');
export const tryBatchAgain = (id: string) => post(`/api/export-batch/${id}/try-again`);
export const getStorage = () => requestJson<Storage>('/api/storage');
export const clearStorage = (kinds: ('redrawn' | 'unused')[]) => post<Storage & { freed: number }>('/api/storage/clear', { kinds });
export const setStorageLimit = (gigabytes: number) => requestJson<Storage>('/api/storage/limit', { method: 'PUT', body: JSON.stringify({ gigabytes }) });

/** 13.2 GB, 731 MB, 0 MB: as Finder counts them. */
export const size = (bytes: number) => bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`;
