/**
 * What the simple editor shows for a picture on the strip: another picture in its place, how the camera moves, how it
 * arrives, its colour and how long it stays. Every choice shows itself on the picture at once and keeps the song in
 * time. The full settings are one tap further, under More choices.
 */
import { useContext, useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { ArrowLeft, ChevronRight, ImagePlus, LoaderCircle } from 'lucide-react';
import { photoThumbUrl, uploadMedia } from '../../api/client';
import type { Photo } from '../../types/photo';
import { useEditor, useEditorPanel } from '../state/EditorContext';
import { SimpleContext, useShort } from '../layout';
import { Inspector, type InspectorBindings } from '../inspectors/ClipInspector';
import { GalleryNote } from '../gallery';
import { dropLiving, orderLiving, useMaking } from '../living';
import { clipLength, mainLayer, type ActStyle, type Clip, type DayTurn, type LightHue, type Place, type SourceFacts, type Timeline } from '../../timeline/model';
import { DAY_TURNS, LIGHT_HUES, lightOf, LIGHTS, livingSource, PEOPLE, peopleOf, type LightId, type LivingChoice, type People } from '../../timeline/living';
import { actChoice, asItIs, type Arrival, allPictures, arrivalOf, ARRIVALS, arrives, arrivingPictures, changePicture, COLOUR_LOOKS, colourOf, dayChoice, hasAir, isOnMain, lightChoice, moveChoice, moveOf, MOVES, movingSeconds, peopleChoice, setArrival, setColour, setStay, setWeather, stayOf, stopMoving, weatherIn, weatherPictures, WEATHERS, whoChoice, type HowMuch, type Move, type WeatherId } from '../../timeline/simple-pictures';
import { beforeIt, canFlyInto, flownInto } from '../../timeline/flights';
import { orderFlights, stopFlights, useFlights } from '../flights';
import { markMine } from '../../timeline/simple-feel';
import { ACTS, actOf, hearsBeat, offBeat, withAct, withHolds } from '../../timeline/acting';
import { useSongBeats } from '../hooks/useSongBeats';
import { PhotoWho } from '../PhotoWho';
import { ClothesButton } from '../clothes';
import { makeFeelMoves, stopFeelMoves, useFeelMoves } from './feel-moves';
import { t } from '../../i18n';
import { ez } from './easy-words';
import { howMuch, magicOf, magicVideos, withWeather } from '../../timeline/video-magic';
import { orderMagic, useMagicLeft } from '../video-magic';
import { AirPicture } from './AirPicture';
import { VideoMagic } from './VideoMagic';
import { Part, Said, Seg, Switch, useSaid } from './parts';

const newId = () => crypto.randomUUID();
const factsOf = (item: Photo): SourceFacts => ({ media_id: item.id, media_type: item.media_type === 'video' ? 'video' : 'image', duration: item.duration, width: item.width, height: item.height });
/** The person's own files and AI scenes. What Kanaa makes for itself (camera moves, looks, credits) is stored under a word and a dash; an import is only an id. */
const isOwn = (item: Photo) => !item.is_export && (/^AI scene [^(]*$/.test(item.filename) || !(item.absolute_path ?? '').split('/').pop()!.includes('-'));

/** The clip settings: the simple ones for a picture on the strip, everything elsewhere. */
export function PicturesPanel() {
  const simple = useContext(SimpleContext);
  const { timeline } = useEditor();
  const { clip } = useEditorPanel<InspectorBindings>('clip');
  const [more, setMore] = useState(false);
  useEffect(() => { setMore(false); }, [clip.id]);
  if (!simple || !isOnMain(timeline, clip.id)) return <><GalleryNote clip={clip}/><Inspector/></>;
  if (more) return <><button className="ez-more-back" onClick={() => setMore(false)}><ArrowLeft size={16} strokeWidth={1.6}/>{ez('Simple choices')}</button><Inspector/></>;
  if (clip.gallery) return <div className="ez-words-panel"><GalleryNote clip={clip}/><button className="ez-row" onClick={() => setMore(true)}>{ez('More choices')}<ChevronRight size={16} strokeWidth={1.6}/></button></div>;
  return <SimplePicture key={clip.id} clip={clip} onMore={() => setMore(true)}/>;
}

function SimplePicture({ clip, onMore }: { clip: Clip; onMore: () => void }) {
  const { backgrounds, onShow } = useEditorPanel<InspectorBindings>('clip');
  const { timeline, change, undo, addMedia, mediaById, pause } = useEditor();
  const facts = (id: number) => { const item = mediaById?.get(id); return item && factsOf(item); };
  const [scope, setScope] = useState<'one' | 'all'>('one');
  const [picking, setPicking] = useState(false);
  const [adding, setAdding] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [said, setSaid] = useSaid();
  const file = useRef<HTMLInputElement>(null);
  const making = useMaking(clip.id), makingAll = useFeelMoves();
  const [asked, setAsked] = useState<'move' | 'weather' | 'people' | 'light' | 'day' | 'act'>('move');  // Which part of the panel says how the making goes.
  const latest = useRef(timeline);
  latest.current = timeline;

  const source = livingSource(clip), items = mainLayer(timeline).items, at = items.findIndex((item) => item.id === clip.id);
  const thumb = photoThumbUrl(source), before = items[at - 1] ? photoThumbUrl(livingSource(items[at - 1])) : null;
  const isPicture = mediaById?.get(source)?.media_type !== 'video';
  const isVideo = !isPicture && !clip.living && !clip.title_sequence && clip.id !== 'brand-intro';
  const canArrive = arrives(timeline, clip.id), all = scope === 'all';

  const apply = (next: Timeline, message: string, play?: [number, number]) => {
    if (next === timeline) return;
    change(next); setSaid(message); setProblem(null);
    if (play) window.setTimeout(() => onShow(...play), 60);
  };
  const order = (item: Clip, picture: number, choice: LivingChoice, mine = false) => orderLiving({ clipId: item.id, picture, seconds: movingSeconds(item), fps: timeline.format.fps, choice, shot: true, mine });

  const swap = (item: Photo) => {
    const now = latest.current, result = changePicture(now, clip.id, factsOf(item), facts, newId);
    if ('problem' in result) { setProblem(t(result.problem)); return; }
    addMedia(item); change(result.timeline); setPicking(false); setProblem(null);
    for (const { clipId, choice } of result.moves) { const shot = mainLayer(result.timeline).items.find((entry) => entry.id === clipId); if (shot) order(shot, item.id, choice); }
    setSaid(ez(result.moves.length ? 'Picture changed. Its camera move is being made.' : 'Picture changed.'));
  };
  const upload = (chosen: File | undefined) => {
    if (!chosen) return;
    setAdding(true); setProblem(null);
    uploadMedia(chosen).then(swap).catch((error: Error) => setProblem(t(error.message))).finally(() => setAdding(false));
  };
  const move = (id: Move) => {
    setAsked('move');
    if (id === 'still' && !hasAir(clip)) { dropLiving(clip.id); apply(markMine(stopMoving(timeline, clip.id, newId), [clip.id], 'mine:living', true), ez('Changed.')); return; }
    if (moveOf(clip) === id && !making) return;
    pause(); order(clip, source, moveChoice(clip, id), true); setProblem(null);
  };

  const isPhoto = (id: number) => mediaById?.get(id)?.media_type === 'image';
  const arriving = all ? arrivingPictures(timeline).map((item) => item.id) : [clip.id], reachable = canFlyInto(timeline, arriving, isPhoto);
  const arrive = (id: Arrival, seconds: number) => {
    const flown = arriving.filter((each) => flownInto(timeline, each)), next = markMine(setArrival(timeline, arriving, id), arriving, 'mine:transition_in', !all);
    stopFlights();
    apply(next, all ? ez('All {count} pictures changed.', { count: arriving.length }) : ez('Only this picture changed.'), canArrive ? [Math.max(0, clip.start - seconds / 2 - 0.6), clip.start + seconds / 2 + 0.6] : undefined);
    if (flown.length) orderFlights(next, new Map(flown.map((each) => [beforeIt(next, each)!.id, false])));
  };
  const fly = () => { pause(); setProblem(null); setSaid(null); orderFlights(timeline, new Map(reachable.map((each) => [beforeIt(timeline, each)!.id, true])), !all); };

  const people = (who: People, gold: boolean) => remake('people', peopleChoice(clip, who, gold));
  const lit = (id: LightId, hue: LightHue) => remake('light', lightChoice(clip, id, hue));
  const acts = (choice: LivingChoice) => remake('act', actChoice(choice));
  const forWho = (chosen: Place[]) => { setTapped(chosen); remake(who === 'stay' ? 'light' : 'people', whoChoice(clip, chosen)); };
  const remake = (part: 'people' | 'light' | 'day' | 'act', choice: LivingChoice | null) => {
    setAsked(part); setProblem(null);
    if (choice) { pause(); order(clip, source, choice); return; }
    dropLiving(clip.id); apply(stopMoving(timeline, clip.id, newId), ez('Changed.'));
  };
  const films = all ? magicVideos(timeline, (each) => mediaById?.get(each)?.media_type === 'video') : [];
  const weather = (id: WeatherId | 'none', much: HowMuch) => {
    const ids = all ? weatherPictures(timeline, (each) => mediaById?.get(each)?.media_type === 'image').map((item) => item.id) : [clip.id];
    const { timeline: next, moves } = setWeather(timeline, ids, id, much, newId);
    if (!all && making) dropLiving(clip.id);
    setAsked('weather'); setProblem(null);
    if (next !== timeline) change(next);
    if (all && id !== 'mist') orderMagic(films.map((each) => each.id), (each) => withWeather(magicOf(films.find((film) => film.id === each)!), id, much));
    if (all && moves.length) makeFeelMoves(moves, next, 'weather');
    else for (const { choice } of moves) { pause(); order(clip, source, choice); }
    if (!moves.length && !(all && films.length)) setSaid(ez('Changed.'));
  };

  /** This video's own pictures in the order they show, then everything else, newest first. */
  const offered = useMemo((): [Photo[], Photo[]] => {
    const own = [...new Set(items.map(livingSource))].flatMap((id) => backgrounds.find((item) => item.id === id && id !== source && isOwn(item)) ?? []);
    return [own, backgrounds.filter((item) => item.id !== source && isOwn(item) && !own.includes(item)).sort((a, b) => b.id - a.id)];
  }, [backgrounds, items, source]);

  const moving = making && 'progress' in making ? making : null;
  const outside = isVideo ? { id: magicOf(clip).weather, much: howMuch(magicOf(clip)) } : weatherIn(clip), filmsLeft = useMagicLeft(), everywhere = makingAll?.why === 'weather' ? makingAll : null, busy = all && Boolean(makingAll && 'done' in makingAll);
  const [taps, setTapped] = useState<Place[] | null>(null), chosen = (making && taps) || (clip.living?.who ?? []);
  const act = clip.living?.act, acting = actOf(clip.living), [holding, setHolding] = useState<Place[] | null>(null), { beats } = useSongBeats(hearsBeat(act) ? timeline : null);
  const { people: who, gold } = peopleOf(clip.living), { light, hue } = lightOf(clip.living), turn: DayTurn = clip.living?.day ?? 'none';
  const flights = useFlights(), flying = flights && 'done' in flights ? flights : null;
  const arrival = flownInto(timeline, clip.id) ? 'fly' : arrivalOf(clip), colour = colourOf(clip), now = moveOf(clip);
  const stay = stayOf(timeline, clip.id, facts);

  const progress = <>{moving && <p className="ez-making" role="status"><LoaderCircle className="spin" size={14}/>{ez(asked === 'weather' ? 'Laying it in the picture… {percent}%' : asked === 'people' ? 'Turning them to dust… {percent}%' : asked === 'light' ? 'Lighting it… {percent}%' : asked === 'day' ? 'Turning the day… {percent}%' : asked === 'act' ? 'Bringing them to life… {percent}%' : 'Making the camera move… {percent}%', { percent: Math.round(moving.progress) })}</p>}
    {making && 'error' in making && <p className="ez-problem" role="alert">{t(making.error)}</p>}</>;

  return <div className="ez-words-panel">
    <div className="ez-picture-now" style={{ backgroundImage: `url("${thumb}")` }}>
      <button className="ez-picture-change" aria-expanded={picking} onClick={() => setPicking(!picking)}><ImagePlus size={16} strokeWidth={1.6}/>{ez('Change picture')}</button>
    </div>
    <input ref={file} type="file" accept="image/*,video/*" hidden aria-label={ez('From this Mac')} onChange={(event) => { upload(event.target.files?.[0]); event.target.value = ''; }}/>
    {picking && <Picker here={offered[0]} others={offered[1]} adding={adding} onPick={swap} onFile={() => file.current?.click()}/>}
    {problem && <p className="ez-problem" role="alert">{problem}</p>}

    {isPicture && <Part title="How it moves" now={moving ? null : now ? null : 'Its own way'}>
      <div className="ez-tiles">{MOVES.map(({ id, label }) => <button key={id} className={`ez-tile${now === id ? ' on' : ''}`} aria-pressed={now === id} onClick={() => move(id)}>
        <span className="ez-tile-picture"><i className={`ez-shot ez-move-${id}`} style={{ backgroundImage: `url("${thumb}")` }}/></span><span>{ez(label)}</span></button>)}</div>
      {asked === 'move' && progress}
    </Part>}

    {isPicture && <Part title="Time of day">
      <div className="ez-tiles ez-pairs">{DAY_TURNS.map(({ id, label }) => <button key={id} className={`ez-tile${turn === id ? ' on' : ''}`} aria-pressed={turn === id} onClick={() => { if (id !== turn || making) remake('day', dayChoice(clip, id)); }}>
        <span className="ez-tile-picture"><i className={`ez-shot ez-day-${id}`} style={{ backgroundImage: `url("${thumb}")` }}/>{id !== 'none' && <i className={`ez-dark ez-dark-${id}`}/>}</span><span>{ez(label)}</span></button>)}</div>
      {turn !== 'none' && !moving && <p className="ez-note">{ez(turn === 'to-night' ? 'The sky goes to dusk and then to stars, and lamps come on.' : turn === 'night' ? 'Stars and lamps from the first moment.' : turn === 'alive' ? 'Stars twinkle, the moon glows and flames burn. For a picture taken at night.' : 'The lamps go out and daylight comes back.')}</p>}
      {asked === 'day' && progress}
    </Part>}
    {isPicture && <Part title="How the people move">
      <Seg label="How the people move" options={ACTS.map(({ id, short }): [ActStyle | 'none', string] => [id, short])} value={acting} onPick={(id) => { if (id !== acting || making) acts(withAct(asItIs(clip), id)); }}/>
      {!moving && <p className="ez-note">{ez(ACTS.find(({ id }) => id === acting)!.about)}</p>}
      {act && hearsBeat(act) && !all && <><h4 className="ez-sub">{ez('What they hold')}</h4><PhotoWho held picture={source} who={(making && holding) || act.holds} onPick={(holds) => { setHolding(holds); acts(withHolds(asItIs(clip), holds)); }}/></>}
      {act?.style === 'beat' && act.holds.length > 0 && !all && <Switch label="Rings of light on every strike" on={act.light} onChange={(light) => acts(withAct(asItIs(clip), 'beat', { light }))}/>}
      {offBeat(clip, beats) && !moving && <p className="ez-note" role="status">{ez('They are off the beat, because the picture or the song has moved.')} <button className="ez-link" onClick={() => acts(asItIs(clip))}>{ez('Put them back on it')}</button></p>}
      {asked === 'act' && progress}
    </Part>}
    {isPicture && <Part title="The people in it">
      <Seg label="The people in it" options={PEOPLE.map(({ id, label }): [People, string] => [id, label])} value={who} onPick={(id) => { if (id !== who || making) people(id, gold); }}/>
      {who !== 'stay' && <Switch label="Gold dust" on={gold} onChange={(on) => people(who, on)}/>}
      {who !== 'stay' && !moving && <p className="ez-note">{ez(who === 'away' ? 'They blow away near the end, and the empty scene stays.' : 'They gather out of the dust at the start.')}</p>}
      {asked === 'people' && progress}
    </Part>}
    {isPicture && <Part title="Light around them">
      <Seg label="Light around them" options={LIGHTS.map(({ id, label }): [LightId, string] => [id, label])} value={light} onPick={(id) => { if (id !== light || making) lit(id, hue); }}/>
      {light !== 'none' && <div className="ez-much"><Seg label="Its colour" options={LIGHT_HUES.map(({ id, label }): [LightHue, string] => [id, label])} value={hue} onPick={(id) => { if (id !== hue || making) lit(light, id); }}/></div>}
      {light !== 'none' && !moving && <p className="ez-note">{ez(light === 'ribbons' ? 'Light flies round them, behind and in front.' : 'Light burns along their outline.')}</p>}
      {asked === 'light' && progress}
    </Part>}
    {isPicture && !all && (who !== 'stay' || light !== 'none') && <Part title="Who it is for"><PhotoWho picture={source} who={chosen} onPick={forWho}/></Part>}
    {isVideo && <VideoMagic clip={clip} weather={!all}/>}
    <div className="ez-scope"><Seg label="Change" options={[['one', 'Only this one'], ['all', 'All pictures']]} value={scope} onPick={setScope}/></div>
    {(isPicture || all) && <Part title="Weather">
      <div className="ez-tiles">{WEATHERS.map(({ id, label }) => <button key={id} className={`ez-tile${outside.id === id ? ' on' : ''}`} aria-pressed={outside.id === id} disabled={busy} onClick={() => weather(id, outside.id === 'none' ? 'some' : outside.much)}>
        <span className="ez-tile-picture"><i className="ez-shot" style={{ backgroundImage: `url("${thumb}")` }}/><AirPicture id={id}/></span><span>{ez(label)}</span></button>)}</div>
      {outside.id !== 'none' && <div className="ez-much"><Seg label="How much" options={[['little', 'A little'], ['some', 'Some'], ['lots', 'A lot']]} value={outside.much} onPick={(much) => { if (!busy) weather(outside.id, much); }}/></div>}
      {asked === 'weather' && progress}
      {all && filmsLeft > 0 && <p className="ez-making" role="status"><LoaderCircle className="spin" size={14}/>{ez('Videos still to do: {count}', { count: filmsLeft })}</p>}
      {everywhere && 'done' in everywhere && <div className="ez-offer" role="status">
        <p className="ez-making"><LoaderCircle className="spin" size={14}/>{ez('Laying it in the pictures: {done} of {total}', { done: everywhere.done + 1, total: everywhere.total })}</p>
        <progress max={everywhere.total} value={everywhere.done + everywhere.part / 100}/>
        <button className="ez-soft" onClick={stopFeelMoves}>{ez('Stop')}</button></div>}
      {everywhere && 'finished' in everywhere && <p className={everywhere.problem ? 'ez-problem' : 'ez-note'} role="status">{ez('All {count} pictures changed.', { count: everywhere.finished })}{everywhere.problem && ` ${t('Some could not be made:')} ${t(everywhere.problem)}`}</p>}
    </Part>}
    {(canArrive || all) && <Part title={all ? 'How they arrive' : 'How it arrives'} now={arrival ? null : 'Its own way'}>
      <div className="ez-tiles">{ARRIVALS.map(({ id, label, seconds }) => <button key={id} className={`ez-tile${arrival === id ? ' on' : ''}`} aria-pressed={arrival === id} onClick={() => arrive(id, seconds)}>
        <span className="ez-tile-picture" style={{ backgroundImage: `url("${before ?? thumb}")` } as CSSProperties}><i className={`ez-shot ez-arrive-${id}`} style={{ backgroundImage: `url("${thumb}")` }}/></span><span>{ez(label)}</span></button>)}
        {reachable.length > 0 && <button className={`ez-tile${arrival === 'fly' ? ' on' : ''}`} aria-pressed={arrival === 'fly'} disabled={Boolean(flying && !flying.quiet)} onClick={fly}>
          <span className="ez-tile-picture ez-fly" style={{ backgroundImage: `url("${thumb}")` } as CSSProperties}><i className="ez-shot ez-arrive-fly" style={{ backgroundImage: `url("${before ?? thumb}")` }}/></span><span>{ez('Fly in')}</span></button>}</div>
      {flying && !flying.quiet && <div className="ez-offer" role="status">
        <p className="ez-making"><LoaderCircle className="spin" size={14}/>{ez(flying.total > 1 ? 'Flying through the pictures: {done} of {total}' : 'Making the flight… {percent}%', { done: flying.done + 1, total: flying.total, percent: Math.round(flying.part) })}</p>
        <progress max={flying.total} value={flying.done + flying.part / 100}/><button className="ez-soft" onClick={stopFlights}>{ez('Stop')}</button></div>}
      {flights && 'finished' in flights && flights.problem && <p className="ez-problem" role="alert">{t(flights.problem)}</p>}
      {arrival === 'fly' && !flying && !all && <p className="ez-note">{ez('The camera flies through the picture before, into this one.')}</p>}
    </Part>}
    <Part title="Colour">
      <div className="ez-tiles">{COLOUR_LOOKS.map(({ id, label }) => <button key={id} className={`ez-tile${colour === id ? ' on' : ''}`} aria-pressed={colour === id}
        onClick={() => { const ids = all ? allPictures(timeline).map((item) => item.id) : [clip.id]; apply(setColour(timeline, ids, id, newId), all ? ez('All {count} pictures changed.', { count: ids.length }) : ez('Only this picture changed.')); }}>
        <span className="ez-tile-picture"><i className={`ez-shot ez-colour-${id}`} style={{ backgroundImage: `url("${thumb}")` }}/></span><span>{ez(label)}</span></button>)}</div>
    </Part>
    {isPicture && <Part title="Clothes colour"><ClothesButton clip={clip} className="ez-soft"/></Part>}
    {stay && <Part title="How long it stays" now={ez('{n} s', { n: (Math.round(clipLength(clip) * 10) / 10).toString() })}>
      <input className="ez-slider" type="range" aria-label={ez('How long it stays')} min={stay.min} max={stay.max} step={0.1} value={stay.now} aria-valuetext={ez('{n} s', { n: stay.now.toFixed(1) })}
        onChange={(event) => change(setStay(timeline, clip.id, Number(event.target.value), facts, newId), `stay-${clip.id}`)}/>
      {stay.shared && <p className="ez-note">{ez('The picture beside it takes up the difference, so the song stays in time.')}</p>}
    </Part>}
    <button className="ez-row" onClick={onMore}>{ez('More choices')}<ChevronRight size={16} strokeWidth={1.6}/></button>
    <Said said={said} onUndo={() => { undo?.(); setSaid(null); }}/>
  </div>;
}

function Picker({ here, others, adding, onPick, onFile }: { here: Photo[]; others: Photo[]; adding: boolean; onPick: (item: Photo) => void; onFile: () => void }) {
  const near = useShort(here, () => false, 5), rest = useShort(others, () => false, 6);
  const tile = (item: Photo) => <button key={item.id} aria-label={item.filename} title={item.filename} style={{ backgroundImage: `url("${photoThumbUrl(item.id)}")` }} onClick={() => onPick(item)}/>;
  return <div className="ez-picker">
    <button className="ez-picker-file" disabled={adding} onClick={onFile}>{adding ? <LoaderCircle className="spin" size={18}/> : <ImagePlus size={18} strokeWidth={1.6}/>}<span>{ez('From this Mac')}</span></button>
    {near.shown.map(tile)}{near.more}
    {rest.shown.length > 0 && <h4>{ez('Your other pictures')}</h4>}{rest.shown.map(tile)}{rest.more}
  </div>;
}
