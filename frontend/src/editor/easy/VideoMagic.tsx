/** What the simple editor offers for a video on the strip: the people in it, time standing still round them, light around them, and the weather. */
import { useEffect, useState } from 'react';
import { LoaderCircle } from 'lucide-react';
import { photoThumbUrl } from '../../api/client';
import { t } from '../../i18n';
import { LIGHTS, LIGHT_HUES, type LightId, type People } from '../../timeline/living';
import { clipLength, type Clip, type LightHue, type Magic, type Who } from '../../timeline/model';
import { WEATHERS, type HowMuch } from '../../timeline/simple-pictures';
import { originalPart } from '../../timeline/stack';
import { asPlaced, comesOutIn, forSomebody, goingOf, HOWS, howMuch, lightRound, magicOf, noMagic, VIDEO_PEOPLE, canStop, standsFor, STANDS, stopAt, withFreeze, withGoing, withLightRound, withWeather, withWho, type How, type Stands, type VideoWeather } from '../../timeline/video-magic';
import { useEditor } from '../state/EditorContext';
import { usePeopleInPart, WhoPicker } from '../WhoPicker';
import { orderMagic, RingAgain, useMagicMaking } from '../video-magic';
import { AirPicture } from './AirPicture';
import { ez } from './easy-words';
import { Part, Seg } from './parts';

/** What the choice does, in a line. */
const DOES: Record<Exclude<People, 'stay'>, Record<How, string>> = {
  away: { dust: 'They blow away near the end, and the empty scene stays.', gold: 'They blow away near the end, and the empty scene stays.', ring: 'Near the end a ring of sparks passes over them, and they are gone. The next scene shows through it.' },
  form: { dust: 'They gather out of the dust at the start.', gold: 'They gather out of the dust at the start.', ring: 'A ring of sparks opens at the start and leaves them here. The scene before shows through it.' },
};
const FALLS = WEATHERS.filter((each): each is { id: VideoWeather; label: string } => each.id !== 'mist');

type Props = { clip: Clip; /** Not when the panel's choices are for every picture. */ weather: boolean };
export function VideoMagic(props: Props) {
  const blocked = noMagic(props.clip);
  return blocked ? <p className="ez-note">{t(blocked)}</p> : <Choices key={props.clip.id} {...props}/>;
}

function Choices({ clip, weather: withFalls }: Props) {
  const { pause, timeline, now } = useEditor(), found = usePeopleInPart(clip);
  const [whom, setWhom] = useState<Who | null>();  // Tapped before there is anything to make for them.
  const making = useMagicMaking(clip.id), chosen = making ? making.magic : magicOf(clip), who = whom === undefined ? chosen.who ?? null : whom, magic = withWho(chosen, who);
  const thumb = photoThumbUrl(originalPart(clip).media), { people, how } = goingOf(magic), { light, hue } = lightRound(magic), much = howMuch(magic), stands = standsFor(magic), line = stopAt(clip, now), over = now >= clip.start && now <= clip.start + clipLength(clip);
  const failed = Boolean(making && 'error' in making);
  const asItIs = JSON.stringify(chosen);
  useEffect(() => setWhom(undefined), [asItIs]);
  const choose = (wish: Magic) => { const next = asPlaced(timeline, clip, wish); if (failed || JSON.stringify(next) !== asItIs) { pause(); orderMagic([clip.id], () => next); } };
  const pickWho = (next: Who | null) => { setWhom(next); if (forSomebody(magic)) choose(withWho(magic, next)); };
  return <>
    {making && 'progress' in making && <div className="ez-offer stays" role="status">
      <p className="ez-making"><LoaderCircle className="spin" size={14}/>{ez('Working on your video… {percent}%', { percent: Math.round(making.progress) })}</p>
      <progress max={100} value={making.progress}/>
      <p className="ez-note">{ez('The first time takes longest. You can go on editing.')}</p></div>}
    {making && 'error' in making && <p className="ez-problem stays" role="alert">{t(making.error)}</p>}
    {(!found || found.length > 1) && <Part title="Who it is for"><WhoPicker clip={clip} people={found} who={who} onPick={pickWho}/></Part>}
    <Part title="The people in it">
      <Seg label="The people in it" options={VIDEO_PEOPLE.map(({ id, label }): [People, string] => [id, label])} value={people} onPick={(id) => choose(withGoing(magic, id, how))}/>
      {people !== 'stay' && <div className="ez-much"><Seg label="How they go or come" options={HOWS.map(({ id, label }): [How, string] => [id, label])} value={how} onPick={(id) => choose(withGoing(magic, people, id))}/></div>}
      {people !== 'stay' && <p className="ez-note">{ez(DOES[people][how])}</p>}
      {!making && <RingAgain clip={clip}/>}
    </Part>
    {people === 'away' && how === 'ring' && <ComeOut clip={clip}/>}
    {canStop(clip) && <Part title="Time">
      <Seg label="Time" options={[['runs', 'Runs on'], ['stands', 'Stands still']]} value={stands ? 'stands' : 'runs'} onPick={(id) => choose(withFreeze(magic, magic.freeze?.[0] ?? line, id === 'runs' ? null : stands ?? 'moment'))}/>
      {stands && <div className="ez-much"><Seg label="For how long" options={STANDS.map(({ id, label }): [Stands, string] => [id, label])} value={stands} onPick={(id) => choose(withFreeze(magic, magic.freeze![0], id))}/></div>}
      {stands && <p className="ez-note">{ez(!who?.length && (found?.length ?? 0) > 1 ? 'They all go on moving while everything else stands still. For one of them alone, tap who it is above.' : 'They go on moving while everybody and everything else stands still.')}</p>}
      {stands && over && Math.abs(line - magic.freeze![0]) > 0.15 && <button className="ez-soft wide" onClick={() => choose(withFreeze(magic, line, stands))}>{ez('Stop it where the line is now')}</button>}
    </Part>}
    <Part title="Light around them">
      <Seg label="Light around them" options={LIGHTS.map(({ id, label }): [LightId, string] => [id, label])} value={light} onPick={(id) => choose(withLightRound(magic, id, hue))}/>
      {light !== 'none' && <div className="ez-much"><Seg label="Its colour" options={LIGHT_HUES.map(({ id, label }): [LightHue, string] => [id, label])} value={hue} onPick={(id) => choose(withLightRound(magic, light, id))}/></div>}
    </Part>
    {withFalls && <Part title="Weather">
      <div className="ez-tiles">{FALLS.map(({ id, label }) => <button key={id} className={`ez-tile${magic.weather === id ? ' on' : ''}`} aria-pressed={magic.weather === id} onClick={() => choose(withWeather(magic, id, much))}>
        <span className="ez-tile-picture"><i className="ez-shot" style={{ backgroundImage: `url("${thumb}")` }}/><AirPicture id={id}/></span><span>{ez(label)}</span></button>)}</div>
      {magic.weather !== 'none' && <div className="ez-much"><Seg label="How much" options={[['little', 'A little'], ['some', 'Some'], ['lots', 'A lot']]} value={much} onPick={(id: HowMuch) => choose(withWeather(magic, magic.weather as VideoWeather, id))}/></div>}
    </Part>}
  </>;
}

/** Whoever a ring took steps out of one in the next video: tap who it is there. */
function ComeOut({ clip }: { clip: Clip }) {
  const { timeline, mediaById, pause } = useEditor(), next = comesOutIn(timeline, clip, (id) => mediaById?.get(id)?.media_type === 'video');
  return next && <OutOfIt key={next.id} next={next} onChosen={pause}/>;
}
function OutOfIt({ next, onChosen }: { next: Clip; onChosen: () => void }) {
  const { timeline } = useEditor(), found = usePeopleInPart(next), making = useMagicMaking(next.id), magic = making ? making.magic : magicOf(next), here = magic.to_dust === 'form-ring';
  const bring = (who: Who | null) => { onChosen(); orderMagic([next.id], () => asPlaced(timeline, next, withWho(withGoing(magic, 'form', 'ring'), who))); };
  if (found && !found.length) return null;
  return <Part title="In the next video">
    <p className="ez-note">{ez(here ? 'They step out of a ring there.' : 'Tap who steps out of a ring there.')}</p>
    <WhoPicker clip={next} people={found} who={here ? magic.who ?? null : undefined} onPick={bring}/>
    {making && 'progress' in making && <p className="ez-making" role="status"><LoaderCircle className="spin" size={14}/>{ez('Working on the next video… {percent}%', { percent: Math.round(making.progress) })}</p>}
    {making && 'error' in making && <p className="ez-problem" role="alert">{t(making.error)}</p>}
    {here && !making && <button className="ez-soft wide" onClick={() => { onChosen(); orderMagic([next.id], () => withGoing(magic, 'stay', 'ring')); }}>{ez('Leave the next video as it was')}</button>}
  </Part>;
}
