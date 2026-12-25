/** What the simple editor offers for a video on the strip: the people in it, light around them, and the weather. */
import { useEffect, useState } from 'react';
import { LoaderCircle } from 'lucide-react';
import { photoThumbUrl } from '../../api/client';
import { t } from '../../i18n';
import { LIGHTS, LIGHT_HUES, PEOPLE, type LightId, type People } from '../../timeline/living';
import type { Clip, LightHue, Magic, Who } from '../../timeline/model';
import { WEATHERS, type HowMuch } from '../../timeline/simple-pictures';
import { originalPart } from '../../timeline/stack';
import { dustOf, forSomebody, howMuch, lightRound, magicOf, noMagic, withDust, withLightRound, withWeather, withWho, type VideoWeather } from '../../timeline/video-magic';
import { useEditor } from '../state/EditorContext';
import { usePeopleInPart, WhoPicker } from '../WhoPicker';
import { orderMagic, useMagicMaking } from '../video-magic';
import { AirPicture } from './AirPicture';
import { ez } from './easy-words';
import { Part, Seg, Switch } from './parts';

const FALLS = WEATHERS.filter((each): each is { id: VideoWeather; label: string } => each.id !== 'mist');

type Props = { clip: Clip; /** Not when the panel's choices are for every picture. */ weather: boolean };
export function VideoMagic(props: Props) {
  const blocked = noMagic(props.clip);
  return blocked ? <p className="ez-note">{t(blocked)}</p> : <Choices key={props.clip.id} {...props}/>;
}

function Choices({ clip, weather: withFalls }: Props) {
  const { pause } = useEditor(), found = usePeopleInPart(clip);
  const [whom, setWhom] = useState<Who | null>();  // Tapped before there is anything to make for them.
  const making = useMagicMaking(clip.id), chosen = making ? making.magic : magicOf(clip), who = whom === undefined ? chosen.who ?? null : whom, magic = withWho(chosen, who);
  const thumb = photoThumbUrl(originalPart(clip).media), { people, gold } = dustOf(magic), { light, hue } = lightRound(magic), much = howMuch(magic);
  const failed = Boolean(making && 'error' in making);
  const asItIs = JSON.stringify(chosen);
  useEffect(() => setWhom(undefined), [asItIs]);
  const choose = (next: Magic) => { if (failed || JSON.stringify(next) !== asItIs) { pause(); orderMagic([clip.id], () => next); } };
  const pickWho = (next: Who | null) => { setWhom(next); if (forSomebody(magic)) choose(withWho(magic, next)); };
  return <>
    {making && 'progress' in making && <div className="ez-offer" role="status">
      <p className="ez-making"><LoaderCircle className="spin" size={14}/>{ez('Working on your video… {percent}%', { percent: Math.round(making.progress) })}</p>
      <progress max={100} value={making.progress}/>
      <p className="ez-note">{ez('The first time takes longest. You can go on editing.')}</p></div>}
    {making && 'error' in making && <p className="ez-problem" role="alert">{t(making.error)}</p>}
    {(!found || found.length > 1) && <Part title="Who it is for"><WhoPicker clip={clip} people={found} who={who} onPick={pickWho}/></Part>}
    <Part title="The people in it">
      <Seg label="The people in it" options={PEOPLE.map(({ id, label }): [People, string] => [id, label])} value={people} onPick={(id) => choose(withDust(magic, id, gold))}/>
      {people !== 'stay' && <Switch label="Gold dust" on={gold} onChange={(on) => choose(withDust(magic, people, on))}/>}
      {people !== 'stay' && <p className="ez-note">{ez(people === 'away' ? 'They blow away near the end, and the empty scene stays.' : 'They gather out of the dust at the start.')}</p>}
    </Part>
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
