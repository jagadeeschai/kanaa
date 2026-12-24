/**
 * Sounds of the film effects (timeline/effect-sounds.ts), in the background and in the panels. The host keeps every sound
 * on its effect: after a change it asks for what is missing and puts all of them right, as part of that change, so one
 * undo takes both back. The part shown in the Song panel and the Sounds tab turns them on, sets how loud they are, and
 * lets any one of them be heard or left out.
 */
import { useContext, useEffect, useMemo, useRef, useState } from 'react';
import { LoaderCircle, Play } from 'lucide-react';
import { requestJson } from '../api/client';
import { effectSounds, effectVolume, orderKey, ordersFor, setEffectVolume, soundCues, soundsOn, switchSound, switchSounds, withEffectSounds, type MadeSound, type SoundCue } from '../timeline/effect-sounds';
import { mainLayer, type Timeline } from '../timeline/model';
import type { Photo } from '../types/photo';
import { t } from '../i18n';
import { ez } from './easy/easy-words';
import { Switch } from './easy/parts';
import type { EditorLeftRailBindings } from './panels/EditorLeftRail';
import { EditorContext, useEditor, useEditorPanel } from './state/EditorContext';
import { useShort } from './layout';

const SETTLED = 700, LOUDEST = 1.5;
type Length = (mediaId: number) => number | null | undefined;
const made = new Map<string, MadeSound>();  // Asked for once while Kanaa is open; the files themselves are kept.
const lengthFrom = (media: Map<number, Photo> | undefined): Length => (id) => media?.get(id)?.duration;
/** Whether every made picture's length is known: until then nothing is put right by it. */
const known = (timeline: Timeline, media: Map<number, Photo> | undefined) => mainLayer(timeline).items.every((clip) => !clip.living || media?.has(clip.media_id));

/** The video with a sound on every effect, those not made yet made first. The same timeline when nothing changed, or when it goes without. */
export async function withSounds(timeline: Timeline, length: Length): Promise<Timeline> {
  if (!soundsOn(timeline)) return timeline;
  const cues = soundCues(timeline, length), wanted = new Map(ordersFor(timeline, cues).map((order) => [orderKey(order), order]));
  const missing = [...wanted].filter(([key]) => !made.has(key));
  if (missing.length) {
    const { sounds } = await requestJson<{ sounds: MadeSound[] }>('/api/effect-sounds', { method: 'POST', body: JSON.stringify({ sounds: missing.map(([, order]) => order) }) });
    missing.forEach(([key], at) => made.set(key, sounds[at]));
  }
  return withEffectSounds(timeline, cues, made);
}

let problem: string | null = null;
const HEARD = 'kanaa:effect-sounds';
const report = (next: string | null) => { if (problem !== next) { problem = next; window.dispatchEvent(new Event(HEARD)); } };

export function EffectSoundsHost() {
  const store = useContext(EditorContext), live = useRef(store);
  live.current = store;
  const timeline = store?.timeline ?? null, media = store?.mediaById, on = Boolean(timeline && soundsOn(timeline));
  useEffect(() => {
    if (!timeline || !on || !known(timeline, media)) return;
    const project = live.current?.projectId;
    // Straight away when they were just turned on; otherwise once the person's hand rests.
    const wait = window.setTimeout(() => {
      withSounds(timeline, lengthFrom(media)).then((next) => {
        const now = live.current;
        report(null);
        if (next !== timeline && now?.timeline === timeline && now.projectId === project) (now.amend ?? now.change)(next);  // Changed meanwhile: done again for that.
      }, (error: Error) => report(error.message));
    }, timeline.effect_sounds!.length ? SETTLED : 0);
    return () => window.clearTimeout(wait);
  }, [timeline, media, on]);
  return null;
}

const clock = (at: number) => `${Math.floor(at / 60)}:${String(Math.floor(at % 60)).padStart(2, '0')}`;

export function EffectSoundsPart() {
  const { timeline, change, mediaById, projectId } = useEditor();
  const { engineRef } = useEditorPanel<EditorLeftRailBindings>('left');
  const [, redraw] = useState(0);
  useEffect(() => { const heard = () => redraw((n) => n + 1); window.addEventListener(HEARD, heard); return () => window.removeEventListener(HEARD, heard); }, []);
  const cues = useMemo(() => soundCues(timeline, lengthFrom(mediaById)), [timeline, mediaById]);
  const on = soundsOn(timeline), there = new Set(effectSounds(timeline).map((sound) => sound.id)), given = new Set(timeline.effect_sounds ?? []);
  const list = useShort(cues, () => false, 6);
  if (!cues.length && !on) return null;
  const play = (cue: SoundCue) => engineRef?.current?.playRange(Math.max(0, cue.start - 0.3), cue.start + Math.min(6, cue.length ?? cue.seconds + 1));
  const waiting = on && cues.some((cue) => !there.has(cue.id) && !given.has(cue.id)), volume = effectVolume(timeline);
  return <section className="ez-part ez-sounds" aria-label={ez('Sounds of the effects')} data-project={projectId}>
    <Switch label="Sounds of the effects" note="Glass, rain, a rush of air. Quieter while someone sings." on={on} onChange={(next) => change(switchSounds(timeline, next))}/>
    {on && !cues.length && <p className="ez-note">{ez('No effect here has a sound yet.')}</p>}
    {on && cues.length > 0 && <>
      {problem ? <p className="ez-problem" role="alert">{t(problem)}</p> : waiting && <p className="ez-note" role="status"><LoaderCircle className="spin" size={14}/> {ez('Making the sounds…')}</p>}
      <label className="ez-sounds-loud"><span>{ez('How loud')}</span><input className="ez-slider" type="range" min={0} max={LOUDEST} step={0.05} value={volume} aria-valuetext={`${Math.round(volume * 100)}%`} onChange={(event) => change(setEffectVolume(timeline, Number(event.target.value)), 'effect-volume')}/></label>
      <ul className="ez-sound-list">{list.shown.map((cue) => { const name = ez(cue.name), heard = there.has(cue.id) || !given.has(cue.id); return <li key={cue.id} className={heard ? 'on' : ''}>
        <button className="ez-hear" disabled={!there.has(cue.id)} aria-label={ez('Play {name} at {time}', { name, time: clock(Math.max(0, cue.start)) })} onClick={() => play(cue)}><Play size={13} fill="currentColor" strokeWidth={0}/></button>
        <label><span><b>{name}</b><small>{clock(Math.max(0, cue.start))}</small></span><input type="checkbox" checked={heard} onChange={() => change(switchSound(timeline, cue.id, !heard))}/></label></li>; })}</ul>{list.more}</>}
  </section>;
}
