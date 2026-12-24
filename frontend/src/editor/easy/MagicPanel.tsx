/**
 * Movie magic in the simple editor's Feel: how much, then a short list of what goes where and why, each with a small
 * picture that plays that moment. Whatever is unticked is left out.
 */
import { useEffect, useMemo, useState, type CSSProperties } from 'react';
import { ArrowLeft, LoaderCircle, Play, Sparkles } from 'lucide-react';
import { getFocus, photoThumbUrl } from '../../api/client';
import { t } from '../../i18n';
import { clean } from '../../timeline/film-credits';
import { livingSource } from '../../timeline/living';
import { levelFor, magicTakes, planMagic, prepareMagic, type MagicIdea, type MagicLevel, type MagicWhy } from '../../timeline/magic';
import { soundsOn } from '../../timeline/effect-sounds';
import { mainLayer } from '../../timeline/model';
import { songName } from '../../timeline/release';
import { beforeIt } from '../../timeline/flights';
import { WEATHERS } from '../../timeline/simple-pictures';
import { firstDetails } from '../CreditsPanel';
import type { EditorLeftRailBindings } from '../panels/EditorLeftRail';
import { useEditor, useEditorPanel } from '../state/EditorContext';
import { AirPicture } from './AirPicture';
import { ez } from './easy-words';
import { factsFrom, orderMagic, stopMagic, useMagic } from './magic';
import { Seg, Switch } from './parts';

const LEVELS: [MagicLevel, string][] = [['gentle', 'A little'], ['cinematic', 'Like a film'], ['big', 'Grand show']];
const LOOKERS = 3;  // Pictures looked at side by side.
const TALL = 0.18;  // Of the picture's height: smaller figures are scenery.
const clock = (at: number) => `${Math.floor(at / 60)}:${String(Math.floor(at % 60)).padStart(2, '0')}`;

/** Pictures with someone in them, looked at once and remembered while Kanaa is open. */
const seen = new Map<number, boolean>();
function usePeople(pictures: number[]) {
  const [count, setCount] = useState(0), key = pictures.join();
  useEffect(() => {
    let here = true;
    const left = pictures.filter((id) => !seen.has(id)), missed: number[] = [];
    const look = async () => {
      for (let id = left.shift(); id !== undefined && here; id = left.shift()) {
        // One that can't be looked at counts as empty for now, and is looked at again next time.
        const picture = id;
        seen.set(id, await getFocus(id, 0, true).then(({ people }) => Boolean(people?.some(([, top, , bottom]) => bottom - top >= TALL)), () => { missed.push(picture); return false; }));
        if (here) setCount((n) => n + 1);
      }
    };
    for (let n = 0; n < LOOKERS; n += 1) void look();
    return () => { here = false; missed.forEach((id) => seen.delete(id)); };
  }, [key]);  // eslint-disable-line react-hooks/exhaustive-deps
  return useMemo(() => pictures.every((id) => seen.has(id)), [key, count]);  // eslint-disable-line react-hooks/exhaustive-deps
}

function nameOf({ kind, add }: MagicIdea): string {
  if (kind === 'weather') return WEATHERS.find(({ id }) => id === (add.weather ?? 'mist'))!.label;
  return { sequence: 'Movie title sequence', fly: 'Fly into this picture', light: add.energy?.startsWith('energy') ? 'Energy round them' : 'Ribbons of light round them', shatter: 'The picture before breaks like glass', dust: 'They blow away as gold dust' }[kind];
}
const whyOf = (why: MagicWhy): string => (typeof why === 'object' ? ez('They sing “{word}”', { word: why.word })
  : ez({ opening: 'The names, then the first scene', chorus: 'The chorus', 'last-chorus': 'The last chorus', heart: 'The heart of the song', ending: 'The last words' }[why]));

/** The moment drawn small: the picture, with what comes to it. */
function MagicPicture({ idea, before }: { idea: MagicIdea; before: number | null }) {
  const url = (id: number | null) => (id === null ? undefined : `url("${photoThumbUrl(id)}")`), air = idea.kind === 'weather' ? idea.add.weather ?? 'mist' : null;
  const arriving = idea.kind === 'fly' ? 'fly' : idea.kind === 'shatter' ? 'glass' : null;
  return <span className={`ez-tile-picture ez-magic-${idea.kind}`} style={{ backgroundImage: url(arriving === 'fly' ? idea.picture : arriving ? before : idea.picture) } as CSSProperties}>
    {air && air !== 'none' && <AirPicture id={air}/>}
    {arriving && <i className={`ez-shot ez-arrive-${arriving}`} style={{ backgroundImage: url(arriving === 'fly' ? before : idea.picture) }}/>}
    {idea.kind === 'sequence' && <b data-keep-language>{idea.sequence!.title}</b>}
    {idea.kind === 'light' && <svg className="ez-air" viewBox="0 0 120 60" aria-hidden="true"><path d="M28 44C44 56 80 52 88 40S52 22 38 30s30 16 52 2"/><path d="M34 22c18-10 44-6 50 4s-34 20-48 12"/></svg>}
    {idea.kind === 'dust' && <svg className="ez-air" viewBox="0 0 120 60" aria-hidden="true">{Array.from({ length: 70 }, (_, n) => <circle key={n} cx={56 + (n * 37) % 62} cy={6 + (n * 23) % 46} r={0.5 + (n % 4) * 0.28} opacity={1 - ((n * 37) % 62) / 74}/>)}</svg>}
    <em><Play size={14} fill="currentColor" strokeWidth={0}/></em></span>;
}

export function MagicPanel({ onBack }: { onBack: () => void }) {
  const { timeline, mediaById, projectId, undo } = useEditor();
  const { engineRef, projectName } = useEditorPanel<EditorLeftRailBindings>('left');
  const making = useMagic(), busy = making && 'done' in making ? making : null;
  const [level, setLevel] = useState<MagicLevel>(() => levelFor(timeline.feel));
  const [off, setOff] = useState<ReadonlySet<string>>(new Set());
  const [sound, setSound] = useState(true), heard = soundsOn(timeline);  // Already settled for this video: nothing to ask.
  const facts = useMemo(() => factsFrom(mediaById), [mediaById]);
  const pictures = useMemo(() => [...new Set(mainLayer(timeline).items.map(livingSource))].filter((id) => facts(id)?.media_type === 'image'), [timeline, facts]);
  const looked = usePeople(pictures);
  const credits = useMemo(() => { const found = firstDetails(projectId, timeline, songName(projectName, timeline)); return clean(found).roles.length ? found : null; }, [projectId, timeline, projectName]);
  const ideas = useMemo(() => (looked ? planMagic(timeline, level, facts, (id) => seen.get(id) ?? false, credits) : []), [looked, timeline, level, facts, credits]);
  const chosen = ideas.filter((idea) => !off.has(idea.id));
  const minutes = useMemo(() => (chosen.length ? magicTakes(prepareMagic(timeline, chosen, facts)) : 0), [timeline, ideas, off, facts]);  // eslint-disable-line react-hooks/exhaustive-deps
  const flip = (id: string) => setOff((was) => { const next = new Set(was); if (!next.delete(id)) next.add(id); return next; });
  const play = (idea: MagicIdea) => engineRef?.current?.playRange(Math.max(0, idea.at - 1), idea.at + 4);
  const done = making && 'finished' in making ? making : null;

  return <div className="ez-words-panel">
    <button className="ez-more-back" onClick={onBack}><ArrowLeft size={16} strokeWidth={1.6}/>{ez('Feel')}</button>
    <h3 className="ez-magic-name"><Sparkles size={18}/>{ez('Movie magic')}</h3>
    {done && <div className="ez-offer" role="status">
      <p className={done.problem && !done.finished ? 'ez-problem' : undefined}>{done.finished ? ez(done.finished === 1 ? '1 piece of magic is in your video.' : '{count} pieces of magic are in your video.', { count: done.finished }) : ez('Nothing was changed.')}
        {done.problem && ` ${t('Some could not be made:')} ${t(done.problem)}`}</p>
      {done.after === timeline && <button className="ez-soft" onClick={() => { undo?.(); stopMagic(); }}>{ez('Take it all back')}</button>}</div>}
    {busy ? <div className="ez-offer" role="status">
      <p className="ez-making"><LoaderCircle className="spin" size={14}/>{busy.titles ? ez('Making the title sequence…') : ez('Making the magic: {done} of {total}', { done: busy.done + 1, total: busy.total })}</p>
      <progress max={busy.total} value={busy.done + busy.part / 100}/>
      <p>{ez('You can keep working. It all goes in together.')}</p>
      <button className="ez-soft" onClick={stopMagic}>{ez('Stop')}</button></div>
      : <>
        <Seg label="How much" options={LEVELS} value={level} onPick={(next) => { setLevel(next); setOff(new Set()); }}/>
        {!looked ? <p className="ez-note" role="status"><LoaderCircle className="spin" size={14}/> {ez('Looking at your pictures…')}</p>
          : !ideas.length ? <p className="ez-note">{ez(done?.finished ? 'There is nothing more to add at this strength.' : 'There is nothing to add here. It needs photos of a few seconds each, not videos.')}</p>
            : <><ul className="ez-magic">{ideas.map((idea) => { const on = !off.has(idea.id), name = ez(nameOf(idea)); return <li key={idea.id} className={on ? 'on' : ''}>
              <button className="ez-tile" aria-label={ez('Play {name} at {time}', { name, time: clock(idea.at) })} onClick={() => play(idea)}><MagicPicture idea={idea} before={idea.kind === 'fly' || idea.kind === 'shatter' ? livingSource(beforeIt(timeline, idea.clips[0])!) : null}/></button>
              <label><span><b>{name}</b><small>{clock(idea.at)} · {whyOf(idea.why)}</small></span><input type="checkbox" checked={on} onChange={() => flip(idea.id)}/></label></li>; })}</ul>
            {!heard && <Switch label="With sound" note="Each effect is heard, low under the song." on={sound} onChange={setSound}/>}
            <button className="ez-go wide" disabled={!chosen.length} onClick={() => orderMagic(timeline, chosen, sound && !heard)}><Sparkles size={15}/>{ez('Add the magic')}</button>
            {chosen.length > 0 && <p className="ez-note">{ez('About {minutes} min. You can keep working.', { minutes })}</p>}</>}
      </>}
  </div>;
}
