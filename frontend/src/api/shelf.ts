import type { Photo, RenderJob } from '../types/photo';
import { requestJson, type Project } from './client';

export type ExportItem = Photo & { created_at: string; downloaded_at: string | null; on_this_mac: boolean };
export type ExportState = 'ready' | 'downloaded';
export type ExportsPageData = { photos: ExportItem[]; total: number; counts: Record<ExportState, number>; series: { name: string; count: number }[] };
export type ActivityJob = RenderJob & { finished_at: string | null };

export const listExports = (state: ExportState, { q = '', series = '', limit = 24, offset = 0 } = {}) => requestJson<ExportsPageData>(`/api/exports?${new URLSearchParams({ state, q, series, limit: String(limit), offset: String(offset) })}`);
export const markDownloaded = (id: number, downloaded: boolean) => requestJson(`/api/exports/${id}`, { method: 'PATCH', body: JSON.stringify({ downloaded }) });
export const listActivity = (limit: number, offset: number) => requestJson<{ jobs: ActivityJob[]; total: number }>(`/api/activity?limit=${limit}&offset=${offset}`);

const time = (value: string) => new Date(value.replace(' ', 'T') + 'Z').getTime();
const SAVE_GRACE_MS = 5000;  // The editor's own save can land just after the export is asked for.
/** Never exported, exported as it is now, or changed since its last export. */
export const projectState = (project: Project): 'progress' | 'exported' | 'changed' => !project.exported_at ? 'progress' : time(project.updated_at) > time(project.exported_at) + SAVE_GRACE_MS ? 'changed' : 'exported';
/** “Series — Ep 3: Title” belongs to “Series”, as series_of in export_batch_service.py. */
export const seriesOf = (name: string) => /^(.+?)\s+[—·]\s+(.+)$/.exec(name)?.[1] ?? null;
