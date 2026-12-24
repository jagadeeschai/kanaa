/**
 * Fly through the scenes, in the background: makes the flights asked for, one video after another, and puts them on the
 * timeline as one step. When a picture a flight goes into is changed later, it is made again as part of that change, so
 * undo takes both back.
 */
import { useContext, useEffect, useRef, useSyncExternalStore } from 'react';
import { cancelRenderJob, getPhoto, requestJson, waitForJob } from '../api/client';
import { landFlights, planFlights, staleFlights, type FlightPlan } from '../timeline/flights';
import type { SourceFacts, Timeline } from '../timeline/model';
import { markMine } from '../timeline/simple-feel';
import type { Photo } from '../types/photo';
import { anyMaking } from './living';
import { EditorContext } from './state/EditorContext';

export type Flying = { done: number; total: number; part: number; /** Put right by itself, after a change. */ quiet: boolean } | { finished: number; skipped: number; problem: string | null };
type Order = { asked: Timeline; wanted: Map<string, boolean>; mine: boolean };
const OPEN = 'kanaa:flights', SETTLED = 1500;
let state: Flying | null = null;
let work = { stopped: true, job: null as string | null };
const watchers = new Set<() => void>();
const tell = (next: Flying | null) => { state = next; watchers.forEach((watcher) => watcher()); };

/** The `wanted` pictures flying into the ones after them (`false`: no longer). `mine`: chosen for these alone, so the video's feel leaves them. */
export const orderFlights = (asked: Timeline, wanted: Map<string, boolean>, mine = false) => window.dispatchEvent(new CustomEvent<Order>(OPEN, { detail: { asked, wanted, mine } }));
export function stopFlights() { work.stopped = true; if (work.job) void cancelRenderJob(work.job).catch(() => {}); if (state) tell(null); }
export const useFlights = () => useSyncExternalStore((watcher) => { watchers.add(watcher); return () => { watchers.delete(watcher); }; }, () => state);

const factsFrom = (media: Map<number, Photo> | undefined) => (id: number): SourceFacts | undefined => { const item = media?.get(id); return item && { media_id: id, media_type: item.media_type === 'video' ? 'video' : 'image', duration: item.duration, width: item.width, height: item.height }; };

export function FlightsHost() {
  const store = useContext(EditorContext), live = useRef(store);
  live.current = store;
  const given = useRef(new Set<string>());  // What could not be put right, so it is not tried for ever.
  const timeline = store?.timeline ?? null;
  const make = useRef(async (_asked: Timeline, _plan: FlightPlan, _quiet: boolean, _mine: boolean) => {});
  make.current = async (asked, plan, quiet, mine) => {
    stopFlights();
    const own: typeof work = work = { stopped: false, job: null as string | null };
    const project = live.current?.projectId, total = plan.jobs.length, made = new Map<string, number>(), videos: Photo[] = [];
    let problem: string | null = null;
    for (const [done, job] of plan.jobs.entries()) {
      tell({ done, total, part: 0, quiet });
      try {
        const started = await requestJson<{ output_photo_id?: number; job_id?: string }>(`/api/photos/${job.picture}/living`, { method: 'POST', body: JSON.stringify({ seconds: job.seconds, fps: asked.format.fps, ...job.choice }) });
        own.job = started.job_id ?? null;
        if (own.stopped) { if (own.job) void cancelRenderJob(own.job).catch(() => {}); return; }
        const id = started.output_photo_id ?? (await waitForJob<{ output_photo_id: number }>(started.job_id!, (part) => { if (!own.stopped) tell({ done, total, part, quiet }); })).output_photo_id;
        own.job = null;
        videos.push(await getPhoto(id)); made.set(job.clipId, id);
      } catch (error) { if (!own.stopped) problem = (error as Error).message; }
      if (own.stopped) return;
    }
    const now = live.current;
    own.stopped = true;
    if (!now?.timeline || now.projectId !== project) { tell(null); return; }  // Another video is open: never touch it.
    videos.forEach((video) => now.addMedia(video));
    const landed = landFlights(now.timeline, asked, plan, made, () => crypto.randomUUID());
    if (landed.timeline !== now.timeline) (quiet ? now.amend ?? now.change : now.change)(quiet ? landed.timeline : markMine(landed.timeline, landed.done, 'mine:transition_in', mine));
    tell(quiet && !problem ? null : { finished: landed.done.length, skipped: plan.skipped, problem });
  };
  useEffect(() => {
    const order = (event: Event) => {
      const { asked, wanted, mine } = (event as CustomEvent<Order>).detail, plan = planFlights(asked, wanted, factsFrom(live.current?.mediaById));
      given.current.clear();
      void make.current(asked, plan, ![...wanted.values()].some(Boolean), mine);
    };
    window.addEventListener(OPEN, order);
    return () => { window.removeEventListener(OPEN, order); stopFlights(); };
  }, []);
  useEffect(() => {
    if (!timeline) return;
    const wait = window.setTimeout(() => {
      const now = live.current;
      if (now?.timeline !== timeline || !work.stopped || anyMaking()) return;  // Looked at again when those land.
      const facts = factsFrom(now.mediaById), stale = staleFlights(timeline, facts);
      if (!stale.size) return;
      const plan = planFlights(timeline, stale, facts), key = JSON.stringify(plan.jobs.map((job) => [job.clipId, job.picture, job.choice]));
      if (!plan.jobs.length || given.current.has(key)) return;
      given.current.add(key);
      void make.current(timeline, plan, true, false);
    }, SETTLED);
    return () => window.clearTimeout(wait);
  }, [timeline]);
  return null;
}
