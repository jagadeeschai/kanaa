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

// The bigger subjects series belong to. A series that fits none of them is a collection of its own.
const SUBJECTS: [string, RegExp][] = [['Snowflake', /snowflake|snowpro|mock exam/i], ['AI', /\bai\b|agentic|transformer/i]];
export const LYRIC_VIDEOS = 'Lyric videos';  // The one collection named by Kanaa, so the one that is translated.
/** Anything with a name can be shelved: a project, or a finished video. */
export type Shelved = { name: string; kind?: string };
export type Collection<T extends Shelved> = { name: string; projects: T[]; series: string[] };

export function collectionOf({ name, kind }: Shelved): string | null {
  const series = seriesOf(name);
  if (!series && /agentic|transformer/i.test(name)) return 'AI';
  if (!series) return kind === 'lyric' || /lyric video/i.test(name) ? LYRIC_VIDEOS : null;
  return SUBJECTS.find(([, about]) => about.test(series))?.[0] ?? series;
}

const part = ({ name }: Shelved) => Number(/[—·]\s+(?:(?:Ep|Ch)\s*)?(\d+)/.exec(name)?.[1] ?? Infinity);
/** The parts of a series from first to last; videos without a number keep their order, after them. */
export const inOrder = <T extends Shelved>(items: T[]) => [...items].sort((a, b) => (part(a) === part(b) ? 0 : part(a) - part(b)));

/** Collections of two or more, and single videos, each where its newest one was. */
export function shelve<T extends Shelved>(items: T[]): (Collection<T> | T)[] {
  const groups = new Map<string, T[]>();
  for (const item of items) { const name = collectionOf(item); if (name) groups.set(name, [...(groups.get(name) ?? []), item]); }
  const entries: (Collection<T> | T)[] = [];
  for (const item of items) {
    const name = collectionOf(item), members = name ? groups.get(name)! : [];
    if (!name || members.length < 2) entries.push(item);
    else if (members[0] === item) entries.push({ name, projects: members, series: [...new Set(members.map((member) => seriesOf(member.name) ?? name))] });
  }
  return entries;
}
export const isCollection = <T extends Shelved>(entry: Collection<T> | T): entry is Collection<T> => 'series' in entry;

const MOST_AT_ONCE = 100;
/** Every finished video of a kind, so that they can be shelved. */
export async function allExports(state: ExportState, q: string): Promise<ExportsPageData> {
  const first = await listExports(state, { q, limit: MOST_AT_ONCE });
  for (let offset = MOST_AT_ONCE; offset < first.total; offset += MOST_AT_ONCE) first.photos.push(...(await listExports(state, { q, limit: MOST_AT_ONCE, offset })).photos);
  return first;
}
