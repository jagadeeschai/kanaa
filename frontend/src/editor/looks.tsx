/**
 * Stacking looks in the editor (timeline/stack.ts): making each look from the one before, by its own service, and a
 * small status card while a look is taken off from the menu (the others are rebuilt, from the cache where they can be).
 */
import { useContext, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { LoaderCircle } from 'lucide-react';
import { cancelRenderJob, getPhoto, requestJson, waitForJob } from '../api/client';
import { t } from '../i18n';
import { findClip } from '../timeline/model';
import { ringed } from '../timeline/video-magic';
import { looksOf, makeLooks, originalPart, setLooks, withoutLook, type Look, type LookKind, type Part } from '../timeline/stack';
import { EditorContext, type EditorStore } from './state/EditorContext';

const ROUTE: Record<LookKind, string> = { match: 'match', new_sky: 'sky', night: 'night', rays: 'rays', atmosphere: 'atmosphere', lens: 'lens', magic: 'magic', slowmo: 'slowmo', blur: 'blur', halation: 'halation', shake: 'shake', weave: 'weave', breathing: 'breathing' };

const SHARED = 50;  // Up to here a magic video's work serves every other choice for the same part (video_magic_service.make).
/** Makes one look of one source part; its media id. One nobody wants any more is stopped, once what others need of it is done. */
async function makeLook(look: Look, source: Part, part: Part, onProgress: (value: number) => void, wanted: () => boolean): Promise<number> {
  if (!wanted()) throw new Error('Cancelled.');
  const { kind, ...settings } = look;
  // Whom it is for, and when time stops, are moments in the original; another look's copy of the part begins at nothing.
  const there = (at: number) => at - part.start + source.start;
  const who = look.kind === 'magic' ? { ...(look.who ? { who: look.who.map(([at, x, y]) => [there(at), x, y]) } : {}), ...(look.freeze ? { freeze: [there(look.freeze[0]), look.freeze[1]] } : {}) } : {};
  // Shake and weave move the same way for the same original part, whatever looks come before it.
  const original = kind === 'shake' || kind === 'weave' ? { original_media_id: part.media, original_in: part.start, original_out: part.end } : {};
  const started = await requestJson<{ status: string; output_photo_id?: number; job_id?: string }>(`/api/photos/${source.media}/${ROUTE[kind]}`,
    { method: 'POST', body: JSON.stringify({ start: source.start, end: source.end, ...settings, ...who, ...original }) });
  let stopped = false;
  return started.output_photo_id ?? (await waitForJob<{ output_photo_id: number }>(started.job_id!, (value) => {
    onProgress(value);
    if (!stopped && !wanted() && (kind !== 'magic' || value >= SHARED)) { stopped = true; void cancelRenderJob(started.job_id!).catch(() => {}); }
  })).output_photo_id;
}

/** The editor as it is now: making takes a while, and the person goes on editing meanwhile. */
export type Current = () => EditorStore;

/** Gives the clip exactly these looks (in their order), made one after another; progress 0..100 over them all. They land on
 *  the video as it is by then. `wanted`: false once something newer was asked for, so these are left out. */
export async function restyle(current: Current, clipId: string, asked: Look[], onProgress: (value: number) => void, group?: string, wanted: () => boolean = () => true): Promise<void> {
  const clip = findClip(current().timeline!, clipId);
  if (!clip) return;
  const looks = ringed(current().timeline!, clip, asked);
  const part = originalPart(clip);
  const made = await makeLooks(part, looks, (look, source, step) => makeLook(look, source, part, (value) => onProgress(((step + value / 100) / looks.length) * 100), wanted));
  const video = made && await getPhoto(made.media), store = current(), now = store.timeline && findClip(store.timeline, clipId);
  if (!now || !wanted()) return;
  if (JSON.stringify(originalPart(now)) !== JSON.stringify(part)) throw new Error('This clip was changed while its look was being made. Try again.');
  if (video) store.addMedia(video);
  store.change(setLooks(store.timeline!, clipId, part, looks, made), group);
  await new Promise((resolve) => setTimeout(resolve, 50));  // The editor takes the change before the next one is made.
}

/** Gives several clips their looks, one after another, as one change to undo; progress 0..100 over them all. */
export async function restyleEach(current: Current, plan: { clipId: string; looks: Look[] }[], onProgress: (value: number) => void): Promise<void> {
  const group = `looks-every-${Date.now()}`;
  for (const [n, { clipId, looks }] of plan.entries()) await restyle(current, clipId, looks, (value) => onProgress(((n + value / 100) / plan.length) * 100), group);
}

const OPEN = 'kanaa:remove-look';
/** Takes one look off a clip from the menu: the others are rebuilt without it. */
export function removeLook(clipId: string, kind: LookKind) { window.dispatchEvent(new CustomEvent(OPEN, { detail: { clipId, kind } })); }

export function LooksHost() {
  const store = useContext(EditorContext);
  const live = useRef(store);
  live.current = store;
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const run = (event: Event) => {
      const { clipId, kind } = (event as CustomEvent<{ clipId: string; kind: LookKind }>).detail;
      const clip = store?.timeline && findClip(store.timeline, clipId);
      if (!store || !clip) return;
      setError(null); setBusy(0);
      restyle(() => live.current!, clipId, withoutLook(looksOf(clip), kind), setBusy).catch((problem) => setError((problem as Error).message)).finally(() => setBusy(null));
    };
    window.addEventListener(OPEN, run);
    return () => window.removeEventListener(OPEN, run);
  }, [store]);
  if (busy === null && !error) return null;
  return createPortal(<div className="ed-looks-status" role="status">
    {busy !== null ? <><LoaderCircle className="spin" size={13}/> {t('Updating the looks…')} {busy ? `${Math.round(busy)}%` : ''}</> : <span className="ed-error">{error}</span>}
    {error && <button className="ed-button" onClick={() => setError(null)}>{t('Close')}</button>}
  </div>, document.querySelector('.ed') ?? document.body);
}
