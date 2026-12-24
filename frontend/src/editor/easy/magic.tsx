/**
 * Movie magic, in the background (timeline/magic.ts): makes each picture's video once with all it was given, puts them
 * in, then makes the title sequence over the pictures as they now are. Everything lands as one step, so one undo takes
 * it all back. The host stays mounted with the editor, so the panel can be closed meanwhile.
 */
import { useContext, useEffect, useRef, useSyncExternalStore } from 'react';
import { cancelRenderJob, getPhoto, requestJson, waitForJob } from '../../api/client';
import { landMagic, prepareMagic, type MagicIdea } from '../../timeline/magic';
import { mainLayer, type SourceFacts, type Timeline } from '../../timeline/model';
import { laySequence } from '../../timeline/title-sequence';
import type { Photo } from '../../types/photo';
import { withSounds } from '../effect-sounds';
import { switchSounds } from '../../timeline/effect-sounds';
import { EditorContext } from '../state/EditorContext';

export type MagicMaking = { done: number; total: number; part: number; titles: boolean } | { finished: number; problem: string | null; /** The video as it was left, so it is taken back only while nothing has been done since. */ after: Timeline | null };
type Order = { asked: Timeline; ideas: MagicIdea[]; sound: boolean };
const OPEN = 'kanaa:magic';
let state: MagicMaking | null = null;
let work = { stopped: true, job: null as string | null };
const watchers = new Set<() => void>();
const tell = (next: MagicMaking | null) => { state = next; watchers.forEach((watcher) => watcher()); };

/** `sound`: the effects are heard as well, unless the video had that settled already. */
export const orderMagic = (asked: Timeline, ideas: MagicIdea[], sound: boolean) => window.dispatchEvent(new CustomEvent<Order>(OPEN, { detail: { asked, ideas, sound } }));
/** Nothing is changed; what was already made is kept, so asking again is quicker. */
export function stopMagic() { work.stopped = true; if (work.job) void cancelRenderJob(work.job).catch(() => {}); if (state) tell(null); }
export const useMagic = () => useSyncExternalStore((watcher) => { watchers.add(watcher); return () => { watchers.delete(watcher); }; }, () => state);

export const factsFrom = (media: Map<number, Photo> | undefined) => (id: number): SourceFacts | undefined => { const item = media?.get(id); return item && { media_id: id, media_type: item.media_type === 'video' ? 'video' : 'image', duration: item.duration, width: item.width, height: item.height }; };

export function MagicHost() {
  const store = useContext(EditorContext), live = useRef(store);
  live.current = store;
  useEffect(() => {
    const make = async ({ asked, ideas, sound }: Order) => {
      stopMagic();
      const mine: typeof work = work = { stopped: false, job: null as string | null }, project = live.current?.projectId;
      const todo = prepareMagic(asked, ideas, factsFrom(live.current?.mediaById)), { jobs } = todo.plan, total = jobs.length + Number(Boolean(todo.sequence));
      const made = new Map<string, number>(), videos: Photo[] = [], alive = new Set(mainLayer(asked).items.filter((clip) => clip.living).map((clip) => clip.id));
      let problem: string | null = null;
      /** The video's number, once it is made; null when it was stopped or could not be. */
      const ask = async (url: string, body: unknown, key: 'output_photo_id' | 'media_id', done: number, titles: boolean): Promise<number | null> => {
        tell({ done, total, part: 0, titles });
        try {
          const started = await requestJson<{ output_photo_id?: number; media_id?: number; job_id?: string }>(url, { method: 'POST', body: JSON.stringify(body) });
          mine.job = started.job_id ?? null;
          // Stopped while the job was being asked for: there was no number to cancel by then.
          if (mine.stopped) { if (mine.job) void cancelRenderJob(mine.job).catch(() => {}); return null; }
          const id = started[key] ?? (await waitForJob<Record<string, number>>(started.job_id!, (part) => { if (!mine.stopped) tell({ done, total, part, titles }); }))[key];
          mine.job = null;
          videos.push(await getPhoto(id));
          return mine.stopped ? null : id;
        } catch (error) { if (!mine.stopped) problem = (error as Error).message; return null; }
      };
      for (const [done, job] of jobs.entries()) {
        // A photo that was still until now is left still when its people can't be cut out cleanly.
        const id = await ask(`/api/photos/${job.picture}/living`, { seconds: job.seconds, fps: asked.format.fps, ...(alive.has(job.clipId) ? {} : { clean_only: true }), ...job.choice }, 'output_photo_id', done, false);
        if (mine.stopped) return;
        if (id !== null) made.set(job.clipId, id);
      }
      const here = () => (live.current?.timeline && live.current.projectId === project ? live.current : null), newId = () => crypto.randomUUID();
      let titles: number | null = null;
      if (todo.sequence && here()) {
        // It comes out into the first scene, so it is made of the pictures as they will be.
        const { title, roles, style, start, length } = todo.sequence;
        titles = await ask('/api/title-sequence', { timeline: landMagic(here()!.timeline!, asked, todo, made, newId).timeline, title, roles, style, start, length }, 'media_id', jobs.length, true);
        if (mine.stopped) return;
      }
      const land = (timeline: Timeline) => { const { timeline: next, done } = landMagic(timeline, asked, todo, made, newId); return { next: titles !== null ? laySequence(next, todo.sequence!, titles) : next, done }; };
      const lengths = new Map(videos.map((video) => [video.id, video.duration ?? null])), heard = (timeline: Timeline) => withSounds(sound ? switchSounds(timeline, true) : timeline, (id) => lengths.get(id) ?? here()?.mediaById?.get(id)?.duration);
      const before = here()?.timeline;
      if (before) { try { await heard(land(before).next); } catch (error) { problem ??= (error as Error).message; } }  // Made now, so that they go in together below.
      if (mine.stopped) return;
      mine.stopped = true;
      const now = here();
      if (!now) { tell(null); return; }  // Another video is open: never touch it.
      videos.forEach((video) => now.addMedia(video));
      const landed = land(now.timeline!), next = await heard(landed.next).catch(() => landed.next);
      const finished = landed.done.length + Number(titles !== null);
      if (finished) now.change(next);
      tell({ finished, problem, after: finished ? next : null });
    };
    const order = (event: Event) => { void make((event as CustomEvent<Order>).detail); };
    window.addEventListener(OPEN, order);
    return () => { window.removeEventListener(OPEN, order); stopMagic(); };
  }, []);
  return null;
}
