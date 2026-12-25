/** What the simple editor offers for a video on the strip: the people in it, light around them, and the weather. */
import { LoaderCircle } from 'lucide-react';
import { photoThumbUrl } from '../../api/client';
import { t } from '../../i18n';
import { LIGHTS, LIGHT_HUES, PEOPLE, type LightId, type People } from '../../timeline/living';
import type { Clip, LightHue, Magic } from '../../timeline/model';
import { WEATHERS, type HowMuch } from '../../timeline/simple-pictures';
import { originalPart } from '../../timeline/stack';
import { dustOf, howMuch, lightRound, magicOf, noMagic, withDust, withLightRound, withWeather, type VideoWeather } from '../../timeline/video-magic';
import { useEditor } from '../state/EditorContext';
import { orderMagic, useMagicMaking } from '../video-magic';
import { AirPicture } from './AirPicture';
import { ez } from './easy-words';
import { Part, Seg, Switch } from './parts';

const FALLS = WEATHERS.filter((each): each is { id: VideoWeather; label: string } => each.id !== 'mist');

export function VideoMagic({ clip, weather: withFalls }: { clip: Clip; /** Not when the panel's choices are for every picture. */ weather: boolean }) {
  const { pause } = useEditor();
  const making = useMagicMaking(clip.id), magic = making ? making.magic : magicOf(clip), blocked = noMagic(clip);
  const thumb = photoThumbUrl(originalPart(clip).media), { people, gold } = dustOf(magic), { light, hue } = lightRound(magic), much = howMuch(magic);
  const failed = Boolean(making && 'error' in making);
  const choose = (next: Magic) => { if (failed || JSON.stringify(next) !== JSON.stringify(magic)) { pause(); orderMagic([clip.id], () => next); } };
  if (blocked) return <p className="ez-note">{t(blocked)}</p>;
  return <>
    {making && 'progress' in making && <div className="ez-offer" role="status">
      <p className="ez-making"><LoaderCircle className="spin" size={14}/>{ez('Working on your video… {percent}%', { percent: Math.round(making.progress) })}</p>
      <progress max={100} value={making.progress}/>
      <p className="ez-note">{ez('The first time takes longest. You can go on editing.')}</p></div>}
    {making && 'error' in making && <p className="ez-problem" role="alert">{t(making.error)}</p>}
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
