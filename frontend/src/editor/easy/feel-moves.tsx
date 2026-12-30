/**
 * The camera moves of a video's feel, or weather for all its pictures, made one after another in the background. The host stays mounted with the
 * editor, so the making goes on with the panel closed, and everything lands on the video as one step.
 */
import { useContext, useEffect, useRef, useSyncExternalStore } from 'react';
import { cancelRenderJob, getPhoto, getSongBeats, requestJson, waitForJob } from '../../api/client';
import { hearing } from '../../timeline/acting';
import { mainLayer, type Timeline } from '../../timeline/model';
import { landMoves, type FeelMove } from '../../timeline/simple-feel';
import { movingSeconds } from '../../timeline/simple-pictures';
import type { Photo } from '../../types/photo';
import { EditorContext } from '../state/EditorContext';

export type MovesFor = 'feel' | 'weather';
export type FeelMaking = { why: MovesFor } & ({ done: number; total: number; part: number } | { finished: number; problem: string | null });
type Order = { moves: FeelMove[]; asked: Timeline; why: MovesFor };
const OPEN = 'kanaa:feel-moves';
let state: FeelMaking | null = null;
let work = { stopped: true, job: null as string | null };
const watchers = new Set<() => void>();
const tell = (next: FeelMaking | null) => { state = next; watchers.forEach((watcher) => watcher()); };

export const makeFeelMoves = (moves: FeelMove[], asked: Timeline, why: MovesFor = 'feel') => window.dispatchEvent(new CustomEvent<Order>(OPEN, { detail: { moves, asked, why } }));
/** Nothing is changed; what was already made is kept, so asking again is quicker. */
export function stopFeelMoves() { work.stopped = true; if (work.job) void cancelRenderJob(work.job).catch(() => {}); if (state) tell(null); }
export const useFeelMoves = () => useSyncExternalStore((watcher) => { watchers.add(watcher); return () => { watchers.delete(watcher); }; }, () => state);

export function FeelMovesHost() {
  const store = useContext(EditorContext), live = useRef(store);
  live.current = store;
  useEffect(() => {
    const make = async ({ moves, asked, why }: Order) => {
      stopFeelMoves();
      const mine = work = { stopped: false, job: null as string | null };
      const project = live.current?.projectId, total = moves.length;
      const made: { move: FeelMove; id: number; seconds: number }[] = [], videos: Photo[] = [];
      let problem: string | null = null;
      for (const [done, move] of moves.entries()) {
        const clip = mainLayer(asked).items.find((item) => item.id === move.clipId);
        if (!clip) continue;
        tell({ why, done, total, part: 0 });
        try {
          const seconds = movingSeconds(clip), choice = await hearing(move.choice, asked, clip.id, seconds, true, getSongBeats);
          if (mine.stopped) return;
          const started = await requestJson<{ output_photo_id?: number; job_id?: string }>(`/api/photos/${move.picture}/living`, { method: 'POST', body: JSON.stringify({ seconds, fps: asked.format.fps, ...choice }) });
          mine.job = started.job_id ?? null;
          // Stopped while the job was being asked for: there was no number to cancel by then.
          if (mine.stopped) { if (mine.job) void cancelRenderJob(mine.job).catch(() => {}); return; }
          const id = started.output_photo_id ?? (await waitForJob<{ output_photo_id: number }>(started.job_id!, (part) => { if (!mine.stopped) tell({ why, done, total, part }); })).output_photo_id;
          mine.job = null;
          const video = await getPhoto(id);
          made.push({ move: { ...move, choice }, id, seconds: Math.min(seconds, video.duration ?? seconds) }); videos.push(video);
        } catch (error) { if (!mine.stopped) problem = (error as Error).message; }
        if (mine.stopped) return;
      }
      const now = live.current;
      if (!now?.timeline || now.projectId !== project) { tell(null); return; }  // Another video is open: never touch it.
      videos.forEach((video) => now.addMedia(video));
      const result = landMoves(now.timeline, asked, made, () => crypto.randomUUID(), why === 'weather');
      if (result.done) now.change(result.timeline);
      tell({ why, finished: result.done, problem });
    };
    const order = (event: Event) => { void make((event as CustomEvent<Order>).detail); };
    window.addEventListener(OPEN, order);
    return () => { window.removeEventListener(OPEN, order); stopFeelMoves(); };
  }, []);
  return null;
}
