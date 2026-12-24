/**
 * Movie title sequence, in the background: asks this Mac to make the video (title_sequence_service.py), then lays it over
 * the opening as one step. The still opening credits stay until it is ready, so nothing is lost when it can't be made.
 */
import { useContext, useEffect, useRef, useSyncExternalStore } from 'react';
import { cancelRenderJob, getPhoto, requestJson, waitForJob } from '../api/client';
import { laySequence, type SequencePlan } from '../timeline/title-sequence';
import type { Timeline } from '../timeline/model';
import { EditorContext } from './state/EditorContext';

export type Sequencing = { part: number } | { finished: true; left: number } | { problem: string };
type Order = { asked: Timeline; plan: SequencePlan };
const OPEN = 'kanaa:title-sequence';
let state: Sequencing | null = null;
let work = { stopped: true, job: null as string | null };
const watchers = new Set<() => void>();
const tell = (next: Sequencing | null) => { state = next; watchers.forEach((watcher) => watcher()); };

export const orderSequence = (asked: Timeline, plan: SequencePlan) => window.dispatchEvent(new CustomEvent<Order>(OPEN, { detail: { asked, plan } }));
export function stopSequence() { work.stopped = true; if (work.job) void cancelRenderJob(work.job).catch(() => {}); if (state) tell(null); }
export const useSequence = () => useSyncExternalStore((watcher) => { watchers.add(watcher); return () => { watchers.delete(watcher); }; }, () => state);

export function SequenceHost() {
  const store = useContext(EditorContext), live = useRef(store);
  live.current = store;
  useEffect(() => {
    const order = async (event: Event) => {
      const { asked, plan } = (event as CustomEvent<Order>).detail;
      stopSequence();
      const own: typeof work = work = { stopped: false, job: null as string | null }, project = live.current?.projectId;
      tell({ part: 0 });
      try {
        const started = await requestJson<{ media_id?: number; job_id?: string }>('/api/title-sequence', { method: 'POST', body: JSON.stringify({ timeline: asked, title: plan.title, roles: plan.roles, style: plan.style, start: plan.start, length: plan.length }) });
        own.job = started.job_id ?? null;
        if (own.stopped) { if (own.job) void cancelRenderJob(own.job).catch(() => {}); return; }
        const id = started.media_id ?? (await waitForJob<{ media_id: number }>(started.job_id!, (part) => { if (!own.stopped) tell({ part }); })).media_id;
        own.job = null;
        const video = await getPhoto(id), now = live.current;
        if (own.stopped) return;
        own.stopped = true;
        if (!now?.timeline || now.projectId !== project) { tell(null); return; }  // Another video is open: never touch it.
        now.addMedia(video);
        now.change(laySequence(now.timeline, plan, id));
        now.seek(plan.start + 1);
        tell({ finished: true, left: plan.left });
      } catch (error) { if (!own.stopped) { own.stopped = true; tell({ problem: (error as Error).message }); } }
    };
    window.addEventListener(OPEN, order);
    return () => { window.removeEventListener(OPEN, order); stopSequence(); };
  }, []);
  return null;
}
