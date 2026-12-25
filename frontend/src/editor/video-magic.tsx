/**
 * Movie magic on videos (timeline/video-magic.ts) in the editor: one video after another is made in the background and
 * lands on its clip as the video is by then. The host stays mounted, so choosing something else meanwhile is no trouble.
 */
import { useContext, useEffect, useRef, useSyncExternalStore } from 'react';
import { t } from '../i18n';
import { findClip, type Clip, type Magic } from '../timeline/model';
import { asPlaced, magicLooks, magicOf, staleRing } from '../timeline/video-magic';
import { restyle } from './looks';
import { EditorContext } from './state/EditorContext';

export type MagicMaking = { magic: Magic; progress: number } | { magic: Magic; error: string };
type Order = { clipId: string; magic: Magic; group?: string };
const OPEN = 'kanaa:video-magic';
let making: Readonly<Record<string, MagicMaking>> = {};  // By clip, so its panel shows it whenever it is open.
let waiting: Order[] = [];
const wanted: Record<string, Order> = {};  // The latest order for each clip.
const watchers = new Set<() => void>();
function mark(clipId: string, state: MagicMaking | null) {
  const { [clipId]: _, ...rest } = making;
  making = state ? { ...rest, [clipId]: state } : rest;
  watchers.forEach((tell) => tell());
}
/** Puts this magic in these videos, or takes it out; a newer order for the same clip replaces it. Several are one step to undo. */
export function orderMagic(clipIds: string[], magicFor: (clipId: string) => Magic) {
  const group = clipIds.length > 1 ? `magic-${Date.now()}` : undefined;
  window.dispatchEvent(new CustomEvent<Order[]>(OPEN, { detail: clipIds.map((clipId) => ({ clipId, magic: magicFor(clipId), group })) }));
}
const subscribe = (tell: () => void) => { watchers.add(tell); return () => { watchers.delete(tell); }; };
export const useMagicMaking = (clipId: string): MagicMaking | undefined => useSyncExternalStore(subscribe, () => making[clipId]);
/** How many videos are still to be made. */
export const useMagicLeft = () => useSyncExternalStore(subscribe, () => Object.values(making).filter((each) => 'progress' in each).length);

/** When the scene beside a teleport became another one, its ring still shows the old one. */
export function RingAgain({ clip }: { clip: Clip }) {
  const timeline = useContext(EditorContext)?.timeline;
  if (!timeline || !staleRing(timeline, clip)) return null;
  return <p className="ring-again" role="status"><span>{t('The scene beside it has changed. The ring still shows the old one.')}</span>
    <button className="ed-button" onClick={() => orderMagic([clip.id], () => asPlaced(timeline, clip, magicOf(clip)))}>{t('Show the new one')}</button></p>;
}

export function VideoMagicHost() {
  const store = useContext(EditorContext), live = useRef(store);
  live.current = store;
  useEffect(() => {
    let here = true, running = false;
    const run = async () => {
      if (running) return;
      running = true;
      while (here && waiting.length) {  // Once this project is left, what waits is another's.
        const order = waiting.shift()!;
        const { clipId, magic, group } = order, latest = () => here && wanted[clipId] === order;
        const clip = live.current?.timeline && findClip(live.current.timeline, clipId);
        if (!latest()) continue;
        if (!clip || JSON.stringify(magicOf(clip)) === JSON.stringify(magic)) { mark(clipId, null); continue; }
        try {
          await restyle(() => live.current!, clipId, magicLooks(clip, magic), (progress) => { if (wanted[clipId]) mark(clipId, { magic: wanted[clipId].magic, progress: latest() ? progress : Math.min(progress, 50) }); }, group, latest);
          if (latest()) mark(clipId, null);
        } catch (problem) { if (latest()) mark(clipId, { magic, error: (problem as Error).message }); }
      }
      running = false;
    };
    const take = (event: Event) => {
      for (const order of (event as CustomEvent<Order[]>).detail) {
        wanted[order.clipId] = order;
        waiting = [...waiting.filter((each) => each.clipId !== order.clipId), order];
        mark(order.clipId, { magic: order.magic, progress: 0 });
      }
      void run();
    };
    window.addEventListener(OPEN, take);
    return () => { here = false; waiting = []; making = {}; window.removeEventListener(OPEN, take); };
  }, []);
  return null;
}
