/**
 * Bring all photos to life (timeline/living-all.ts): the plan for every picture on the main track, then the making.
 * The host stays mounted, so the making goes on with the window closed; it lands on the timeline as one step.
 */
import { useContext, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { LoaderCircle, Sparkles } from 'lucide-react';
import { cancelRenderJob, getFocus, getPhoto, photoThumbUrl, requestJson, waitForJob } from '../api/client';
import { t } from '../i18n';
import type { Photo } from '../types/photo';
import { LIVING_MOVES } from '../timeline/living';
import { applyLivingAll, askedSeconds, LIVING_ALL_START, livingCost, planLiving, type LivingAllOptions, type LivingScene, type MadeScene } from '../timeline/living-all';
import { timecode } from '../timeline/model';
import { ValueSlider } from './controls';
import { newId } from './editor-constants';
import { useSongBeats } from './hooks/useSongBeats';
import { EditorContext } from './state/EditorContext';
import { useEscape } from './useEscape';

const OPEN = 'kanaa:living-all';
export function openLivingAll() { window.dispatchEvent(new CustomEvent(OPEN)); }

const NONE: Map<number, Photo> = new Map();
type Making = { done: number; total: number; part: number };
const moveName = (id: string) => t(LIVING_MOVES.find((move) => move.id === id)!.label);

export function LivingAllHost() {
  const store = useContext(EditorContext);
  const live = useRef(store);
  live.current = store;
  const [open, setOpen] = useState(false);
  const [making, setMaking] = useState<Making | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const work = useRef({ stopped: false, job: null as string | null });
  useEffect(() => {
    const show = () => { setNote(null); setOpen(true); };
    window.addEventListener(OPEN, show);
    return () => { window.removeEventListener(OPEN, show); work.current.stopped = true; };
  }, []);
  const stop = () => { work.current.stopped = true; if (work.current.job) void cancelRenderJob(work.current.job).catch(() => {}); };

  const make = async (scenes: LivingScene[], options: LivingAllOptions) => {
    const total = scenes.reduce((sum, scene) => sum + scene.shots.length, 0);
    const fps = live.current!.timeline!.format.fps, project = live.current!.projectId;
    work.current = { stopped: false, job: null };
    const mine = work.current;
    const finished: MadeScene[] = [], videos: Photo[] = [], failed: string[] = [];
    let done = 0;
    setNote(null); setMaking({ done, total, part: 0 });
    for (const scene of scenes) {
      try {
        const aim = scene.shots.length > 1 ? await getFocus(scene.picture).then((found) => (found.x === null || found.y === null ? null : { x: found.x, y: found.y })).catch(() => null) : null;
        const made: number[] = [];
        for (const shot of scene.shots) {
          if (mine.stopped) break;
          const started = await requestJson<{ output_photo_id?: number; job_id?: string }>(`/api/photos/${scene.picture}/living`, { method: 'POST', body: JSON.stringify({ seconds: askedSeconds(shot), fps, move: shot.move, strength: options.strength, dust: options.dust, mist: 0, clean_only: true }) });
          mine.job = started.job_id ?? null;
          const id = started.output_photo_id ?? (await waitForJob<{ output_photo_id: number }>(started.job_id!, (part) => setMaking({ done, total, part }))).output_photo_id;
          mine.job = null;
          made.push(id); videos.push(await getPhoto(id));
          setMaking({ done: (done += 1), total, part: 0 });
        }
        if (mine.stopped) break;
        finished.push({ scene, made, aim });
      } catch (problem) {
        if (mine.stopped) break;
        failed.push((problem as Error).message);
        done = scenes.slice(0, scenes.indexOf(scene) + 1).reduce((sum, each) => sum + each.shots.length, 0);
      }
    }
    setMaking(null);
    const now = live.current;
    if (mine.stopped) { setNote(t('Stopped. Your video is as it was; what was already made is kept, so starting again is quicker.')); return; }
    if (now?.projectId !== project) return;  // Another video is open: never touch it.
    if (!now.timeline || !finished.length) { setNote(failed[0] ?? t('Nothing was changed.')); setOpen(true); return; }
    const result = applyLivingAll(now.timeline, finished, options, (id) => { const item = now.mediaById?.get(id); return item && { media_id: id, media_type: 'image', width: item.width, height: item.height }; }, newId);
    videos.forEach((video) => now.addMedia(video));
    if (result.done) now.change(result.timeline);
    setNote([t(result.done === 1 ? '{count} picture came to life. ⌘Z undoes it.' : '{count} pictures came to life. ⌘Z undoes them all.', { count: result.done }),
      result.changed ? t('{count} were changed while this was being made, and left alone.', { count: result.changed }) : '', failed.length ? `${t('Some could not be made:')} ${failed[0]}` : ''].filter(Boolean).join(' '));
    setOpen(true);
  };

  if (!store?.timeline) return null;
  return <>
    {open && createPortal(<LivingAllDialog making={making} note={note} onMake={(scenes, options) => { void make(scenes, options); }} onStop={stop} onClose={() => setOpen(false)}/>, document.querySelector('.ed') ?? document.body)}
    {!open && making && createPortal(<button className="ed-living-chip" onClick={() => setOpen(true)}><LoaderCircle className="spin" size={13}/> {t('Bringing photos to life')} {making.done}/{making.total}</button>, document.querySelector('.ed') ?? document.body)}
  </>;
}

function Choice({ label, value, choices, pick }: { label: string; value: string; choices: [string, string][]; pick: (id: string) => void }) {
  return <div className="ed-add-row"><span>{t(label)}</span><div className="ed-chips" role="group" aria-label={t(label)}>
    {choices.map(([id, name]) => <button key={id} className={value === id ? 'on' : ''} aria-pressed={value === id} onClick={() => pick(id)}>{t(name)}</button>)}</div></div>;
}

function LivingAllDialog({ making, note, onMake, onStop, onClose }: { making: Making | null; note: string | null; onMake: (scenes: LivingScene[], options: LivingAllOptions) => void; onStop: () => void; onClose: () => void }) {
  const store = useContext(EditorContext)!;
  const timeline = store.timeline!;
  const { song, beats } = useSongBeats(timeline);
  const [options, setOptions] = useState<LivingAllOptions>(LIVING_ALL_START);
  const [left, setLeft] = useState<Set<string>>(new Set());
  useEscape(true, onClose);
  const set = (changes: Partial<LivingAllOptions>) => setOptions({ ...options, ...changes });
  const pictures = store.mediaById ?? NONE;
  const plan = useMemo(() => planLiving(timeline, (id) => pictures.get(id)?.media_type === 'image', beats ?? [], options), [timeline, pictures, beats, options]);
  const chosen = plan.filter((scene) => !scene.skip && !left.has(scene.clipId));
  const cost = livingCost(chosen);
  const alive = plan.some((scene) => scene.skip === 'Already a living picture') || options.redo;
  const listening = Boolean(song) && beats === null;
  return <div className="ed-modal ed-ai-edit-modal" role="dialog" aria-modal="true" aria-label={t('Bring all photos to life')} onClick={onClose}>
    <div className="ed-card small ed-living-all" onClick={(event) => event.stopPropagation()}>
      <h2><Sparkles size={16}/> {t('Bring all photos to life')}</h2>
      <p className="ed-tip">{t('A camera moves through every picture. Long scenes become several shots, each with its own move. Your words, titles and music stay exactly where they are.')}</p>
      {note && <p className="ed-tip" role="status"><b>{note}</b></p>}
      {making ? <div role="status">
        <progress max={making.total} value={making.done + making.part / 100} aria-label={t('Bringing photos to life')}/>
        <p className="ed-tip"><LoaderCircle className="spin" size={13}/> {t('Shot {done} of {total}', { done: Math.min(making.total, making.done + 1), total: making.total })} · {t('You can close this and keep editing. Keep the project open.')}</p>
      </div> : !plan.length ? <p className="ed-tip">{t('There are no pictures on the main track.')}</p> : <>
        <Choice label="Length of a shot" value={options.length} choices={[['short', 'Short'], ['medium', 'Medium'], ['long', 'Long']]} pick={(id) => set({ length: id as LivingAllOptions['length'] })}/>
        <Choice label="Between shots" value={options.dissolve ? 'soft' : 'cut'} choices={[['soft', 'Soft dissolve'], ['cut', 'Straight cut']]} pick={(id) => set({ dissolve: id === 'soft' })}/>
        <ValueSlider label={t('Camera travel')} value={options.strength} min={0.3} max={1.6} step={0.05} defaultValue={1} unit="%" factor={100} onChange={(strength) => set({ strength })}/>
        <ValueSlider label={t('Floating dust')} value={options.dust} min={0} max={1} step={0.05} defaultValue={0} unit="%" factor={100} onChange={(dust) => set({ dust })}/>
        {alive && <label className="ed-check"><input type="checkbox" checked={options.redo} onChange={(event) => set({ redo: event.target.checked })}/> {t('Also redo the ones already living')}</label>}
        <ul className="ed-living-plan">{plan.map((scene) => <li key={scene.clipId} className={scene.skip || left.has(scene.clipId) ? 'off' : ''}>
          <label><input type="checkbox" disabled={Boolean(scene.skip)} checked={!scene.skip && !left.has(scene.clipId)} onChange={() => setLeft((current) => { const next = new Set(current); if (!next.delete(scene.clipId)) next.add(scene.clipId); return next; })} aria-label={pictures.get(scene.picture)?.filename ?? t('Picture')}/>
            <img src={photoThumbUrl(scene.picture)} alt="" loading="lazy"/></label>
          <div><b>{pictures.get(scene.picture)?.filename}</b> <small>{timecode(scene.start).replace(/\.\d+$/, '')} · {Math.round(scene.end - scene.start)} s</small>
            <p>{scene.skip ? t(scene.skip) : scene.shots.map((shot) => `${moveName(shot.move)}${shot.close ? ` (${t('closer')})` : ''}`).join(' → ')}</p></div>
        </li>)}</ul>
        <p className="ed-tip">{listening ? t('Listening for the beat…') : !cost.shots ? t('Nothing here is left to bring to life.') : t(song ? '{shots} shots, cut on the beat. About {minutes} min to make, {size} on this Mac. Old zooms on these pictures are taken off.' : '{shots} shots. About {minutes} min to make, {size} on this Mac. Old zooms on these pictures are taken off.',
          { shots: cost.shots, minutes: Math.max(1, Math.round(cost.minutes)), size: cost.megabytes >= 1000 ? `${(cost.megabytes / 1000).toFixed(1)} GB` : `${Math.round(cost.megabytes / 10) * 10} MB` })}</p>
      </>}
      <div className="ed-ai-edit-actions"><button className="ed-button" onClick={onClose}>{t('Close')}</button>
        {making ? <button className="ed-button" onClick={onStop}>{t('Stop')}</button> : plan.length > 0 && <button className="ed-button primary" disabled={!cost.shots || listening} onClick={() => onMake(chosen, options)}><Sparkles size={14}/>{t('Bring them to life')}</button>}</div>
    </div>
  </div>;
}
