/**
 * Living pictures in the editor: the section in a photo's Motion tab, and the host that makes them. The host stays
 * mounted, so a move being made still lands on its clip when something else is selected meanwhile.
 */
import { useContext, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { LoaderCircle, Sparkles } from 'lucide-react';
import { getPhoto, requestJson, waitForJob } from '../api/client';
import { t } from '../i18n';
import { findClip, type Clip } from '../timeline/model';
import { LIVING_MOVES, LIVING_SECONDS, livingChoice, livingSeconds, livingSource, removeLiving, setLiving, type LivingChoice } from '../timeline/living';
import { ValueSlider } from './controls';
import { openLivingAll } from './LivingAllDialog';
import { Group, More } from './layout';
import { EditorContext, useEditor } from './state/EditorContext';

type Making = { progress: number } | { error: string };
type Order = { clipId: string; picture: number; seconds: number; fps: number; choice: LivingChoice };

const OPEN = 'kanaa:living';
let making: Readonly<Record<string, Making>> = {};  // By clip, so its panel shows it whenever it is open.
const watchers = new Set<() => void>();
function mark(clipId: string, state: Making | null) {
  const { [clipId]: _, ...rest } = making;
  making = state ? { ...rest, [clipId]: state } : rest;
  watchers.forEach((tell) => tell());
}
const useMaking = (clipId: string): Making | undefined => useSyncExternalStore((tell) => { watchers.add(tell); return () => { watchers.delete(tell); }; }, () => making[clipId]);

export function LivingHost() {
  const store = useContext(EditorContext);
  const live = useRef(store);
  live.current = store;
  useEffect(() => {
    let here = true;
    const make = async ({ clipId, picture, seconds, fps, choice }: Order) => {
      mark(clipId, { progress: 0 });
      try {
        const started = await requestJson<{ status: string; output_photo_id?: number; job_id?: string }>(`/api/photos/${picture}/living`, { method: 'POST', body: JSON.stringify({ seconds, fps, ...choice }) });
        const made = started.output_photo_id ?? (await waitForJob<{ output_photo_id: number }>(started.job_id!, (progress) => mark(clipId, { progress }))).output_photo_id;
        const video = await getPhoto(made);
        const now = live.current;
        if (here && now?.timeline && findClip(now.timeline, clipId)) {
          now.addMedia(video);
          // The video can be a frame shorter than asked for; the clip never asks for more than there is.
          now.change(setLiving(now.timeline, clipId, picture, made, Math.min(seconds, video.duration ?? seconds), choice));
        }
        mark(clipId, null);
      } catch (problem) { mark(clipId, { error: (problem as Error).message }); }
    };
    const order = (event: Event) => { void make((event as CustomEvent<Order>).detail); };
    window.addEventListener(OPEN, order);
    return () => { here = false; window.removeEventListener(OPEN, order); };
  }, []);
  return null;
}

export function LivingGroup({ clip, fps }: { clip: Clip; fps: number }) {
  const { timeline, change } = useEditor();
  const [choice, setChoice] = useState<LivingChoice>(() => livingChoice(clip));
  const [seconds, setSeconds] = useState(() => livingSeconds(clip));
  const link = JSON.stringify(clip.living ?? null), length = livingSeconds(clip);
  useEffect(() => { setChoice(livingChoice(clip)); }, [clip.id, link]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setSeconds(length); }, [clip.id, length]);
  const state = useMaking(clip.id);
  const busy = state && 'progress' in state ? state : null;
  const on = Boolean(clip.living);
  const same = on && JSON.stringify(choice) === JSON.stringify(livingChoice(clip)) && Math.abs(seconds - length) < 0.02 && clip.in < 0.02;
  const set = (changes: Partial<LivingChoice>) => setChoice({ ...choice, ...changes });
  const about = LIVING_MOVES.find((move) => move.id === choice.move)!.about;
  const zooming = Object.values(clip.transform.keyframes ?? {}).some((keys) => keys && keys.length > 1);
  return <Group title="Living picture" tab="motion" startOpen changed={on} keywords="living picture photo 3d parallax depth camera move orbit push dolly pan still alive ken burns dust mist" tip="The camera really moves through this photo: near things pass, far things stay." help="living-pictures">
    <div className="ed-chips" role="group" aria-label={t('Camera move')}>{LIVING_MOVES.map((move) => <button key={move.id} className={choice.move === move.id ? 'on' : ''} aria-pressed={choice.move === move.id} title={t(move.about)} disabled={Boolean(busy)} onClick={() => set({ move: move.id })}>{t(move.label)}</button>)}</div>
    <p className="ed-tip">{t(about)}</p>
    <ValueSlider label={t('Camera travel')} value={choice.strength} min={0.3} max={1.6} step={0.05} defaultValue={1} unit="%" factor={100} onChange={(strength) => { if (!busy) set({ strength }); }}/>
    <ValueSlider label={t('How long')} value={seconds} min={LIVING_SECONDS[0]} max={LIVING_SECONDS[1]} step={0.1} defaultValue={length} unit="s" decimals={1} onChange={(value) => { if (!busy) setSeconds(value); }}/>
    <More label={t('Dust and mist')}>
      <ValueSlider label={t('Floating dust')} value={choice.dust} min={0} max={1} step={0.05} defaultValue={0} unit="%" factor={100} onChange={(dust) => { if (!busy) set({ dust }); }}/>
      <ValueSlider label={t('Mist far away')} value={choice.mist} min={0} max={1} step={0.05} defaultValue={0} unit="%" factor={100} onChange={(mist) => { if (!busy) set({ mist }); }}/>
    </More>
    {zooming && <p className="ed-tip">{t('This clip also has its own zoom or move below. Both play together.')}</p>}
    <button className="ed-button wide primary" disabled={Boolean(busy) || same} onClick={() => window.dispatchEvent(new CustomEvent<Order>(OPEN, { detail: { clipId: clip.id, picture: livingSource(clip), seconds, fps, choice } }))}>
      <Sparkles size={14}/>{t(on ? 'Update the living picture' : 'Bring this photo to life')}</button>
    {on && <button className="ed-button wide" disabled={Boolean(busy)} onClick={() => change(removeLiving(timeline, clip.id))}>{t('Back to the still photo')}</button>}
    <button className="ed-button wide" disabled={Boolean(busy)} onClick={openLivingAll}>{t('Bring all photos to life…')}</button>
    {busy && <p className="ed-tip" role="status"><LoaderCircle className="spin" size={13}/> {t('Making the camera move…')} {Math.round(busy.progress)}% · {t('You can keep editing; it continues in Jobs.')}</p>}
    {state && 'error' in state && <p className="ed-error" role="alert">{t(state.error)}</p>}
  </Group>;
}
