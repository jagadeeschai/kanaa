/**
 * Living pictures in the editor: the section in a photo's Motion tab, and the host that makes them. The host stays
 * mounted, so a move being made still lands on its clip when something else is selected meanwhile.
 */
import { useMovieLanding } from '../components/MovieMaker';
import { useContext, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { LoaderCircle, Sparkles } from 'lucide-react';
import { getPhoto, getSongBeats, requestJson, waitForJob } from '../api/client';
import { t } from '../i18n';
import { findClip, type Clip } from '../timeline/model';
import { LIVING_MOVES, LIVING_SECONDS, LIVING_WEATHER, LIGHTS, LIGHT_HUES, lightOf, withLight, DAY_TURNS, withDay, PEOPLE, peopleOf, WEATHER_AMOUNT, withPeople, withWho, forPeople, livingChoice, livingSeconds, livingSource, removeLiving, setLiving, type LivingChoice } from '../timeline/living';
import { ACTS, actOf, hearing, hearsBeat, offBeat, withAct, withHolds } from '../timeline/acting';
import { flownInto, pairFrom } from '../timeline/flights';
import { startMoving } from '../timeline/simple-pictures';
import { markMine } from '../timeline/simple-feel';
import { useSongBeats } from './hooks/useSongBeats';
import { PhotoWho } from './PhotoWho';
import { ValueSlider } from './controls';
import { FeelMovesHost } from './easy/feel-moves';
import { LyricDepthHost } from './easy/lyric-depth';
import { MagicHost } from './easy/magic';
import { FlightsHost, orderFlights, stopFlights, useFlights } from './flights';
import { EffectSoundsHost } from './effect-sounds';
import { SequenceHost } from './title-sequence';
import { VideoMagicHost } from './video-magic';
import { openLivingAll } from './LivingAllDialog';
import { Group, InfoHead, More, Hint } from './layout';
import { EditorContext, useEditor } from './state/EditorContext';

type Making = { progress: number } | { error: string };
/** `shot`: made a little longer than shown, for transitions, and it takes the clip's time as that is when it is ready. */
type Order = { clipId: string; picture: number; seconds: number; fps: number; choice: LivingChoice; shot?: boolean; /** The person chose it for this picture alone, so the video's feel leaves it (simple-feel.ts). */ mine?: boolean };

const OPEN = 'kanaa:living';
let making: Readonly<Record<string, Making>> = {};  // By clip, so its panel shows it whenever it is open.
const wanted: Record<string, Order> = {};  // The latest order for each clip; an older one that finishes late is left alone.
const watchers = new Set<() => void>();
function mark(clipId: string, state: Making | null) {
  const { [clipId]: _, ...rest } = making;
  making = state ? { ...rest, [clipId]: state } : rest;
  watchers.forEach((tell) => tell());
}
/** Makes a camera move for a clip; a newer order for the same clip replaces it. */
export const orderLiving = (order: Order) => window.dispatchEvent(new CustomEvent<Order>(OPEN, { detail: order }));
/** The clip no longer wants the move being made for it. */
export function dropLiving(clipId: string) { delete wanted[clipId]; if (making[clipId]) mark(clipId, null); }
/** Whether any clip's camera move is being made now. */
export const anyMaking = () => Object.values(making).some((state) => 'progress' in state);
export const useMaking = (clipId: string): Making | undefined => useSyncExternalStore((tell) => { watchers.add(tell); return () => { watchers.delete(tell); }; }, () => making[clipId]);

export function LivingHost() {
  const store = useContext(EditorContext);
  const live = useRef(store);
  live.current = store;
  useEffect(() => {
    let here = true;
    const make = async (order: Order) => {
      const { clipId, picture, seconds, fps } = order, latest = () => wanted[clipId] === order;
      wanted[clipId] = order;
      mark(clipId, { progress: 0 });
      try {
        const heard = live.current?.timeline, choice = heard ? await hearing(order.choice, heard, clipId, seconds, order.shot === true, getSongBeats) : order.choice;
        if (!latest()) return;
        const started = await requestJson<{ status: string; output_photo_id?: number; job_id?: string }>(`/api/photos/${picture}/living`, { method: 'POST', body: JSON.stringify({ seconds, fps, ...choice }) });
        const made = started.output_photo_id ?? (await waitForJob<{ output_photo_id: number }>(started.job_id!, (progress) => { if (latest()) mark(clipId, { progress }); })).output_photo_id;
        const video = await getPhoto(made);
        if (!latest()) return;
        const now = live.current;
        if (here && now?.timeline && findClip(now.timeline, clipId)) {
          now.addMedia(video);
          // The video can be a frame shorter than asked for; the clip never asks for more than there is.
          const length = Math.min(seconds, video.duration ?? seconds);
          const moved = order.shot ? startMoving(now.timeline, clipId, picture, { id: made, seconds: length }, choice, () => crypto.randomUUID()) : setLiving(now.timeline, clipId, picture, made, length, choice);
          now.change(order.mine ? markMine(moved, [clipId], 'mine:living', true) : moved);
        }
        mark(clipId, null);
      } catch (problem) { if (latest()) mark(clipId, { error: (problem as Error).message }); }
    };
    const order = (event: Event) => { void make((event as CustomEvent<Order>).detail); };
    window.addEventListener(OPEN, order);
    return () => { here = false; window.removeEventListener(OPEN, order); };
  }, []);
  return <><FeelMovesHost/><LyricDepthHost/><FlightsHost/><SequenceHost/><MagicHost/><VideoMagicHost/><EffectSoundsHost/><MovieLanding/></>;
}

/** The film made again in Clips to movie takes the place of this one, as one step to undo. */
function MovieLanding() {
  const editor = useContext(EditorContext);  // None until the project is read.
  useMovieLanding(({ timeline, clips }) => { clips.forEach((clip) => editor?.addMedia(clip)); editor?.change(timeline); });
  return null;
}

export function LivingGroup({ clip, fps }: { clip: Clip; fps: number }) {
  const { timeline, change, mediaById } = useEditor();
  const flights = useFlights(), flying = flights && 'done' in flights ? flights : null;
  const pair = pairFrom(timeline, clip.id, (id) => mediaById?.get(id)?.media_type === 'image'), flies = Boolean(pair && flownInto(timeline, pair[1].id));
  const [choice, setChoice] = useState<LivingChoice>(() => livingChoice(clip));
  const [seconds, setSeconds] = useState(() => livingSeconds(clip));
  const link = JSON.stringify(clip.living ?? null), length = livingSeconds(clip);
  useEffect(() => { setChoice(livingChoice(clip)); }, [clip.id, link]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setSeconds(length); }, [clip.id, length]);
  const state = useMaking(clip.id);
  const busy = state && 'progress' in state ? state : null;
  const on = Boolean(clip.living);
  const { song, beats } = useSongBeats(hearsBeat(choice.act) ? timeline : null), missed = offBeat(clip, beats), style = actOf(choice);
  const same = on && !missed && JSON.stringify(choice) === JSON.stringify(livingChoice(clip)) && Math.abs(seconds - length) < 0.02 && clip.in < 0.02;
  const set = (changes: Partial<LivingChoice>) => setChoice({ ...choice, ...changes });
  const withWeather = (weather: LivingChoice['weather']) => { const { weather: _w, weather_amount: _a, ...rest } = choice; setChoice(weather === 'none' ? rest : { ...rest, weather, weather_amount: choice.weather_amount ?? WEATHER_AMOUNT }); };
  const { people, gold } = peopleOf(choice);
  const { light, hue } = lightOf(choice);
  const about = LIVING_MOVES.find((move) => move.id === choice.move)!.about;
  const zooming = Object.values(clip.transform.keyframes ?? {}).some((keys) => keys && keys.length > 1);
  return <Group title="Living picture" tab="motion" startOpen changed={on} keywords="living picture photo 3d parallax depth camera move orbit push dolly pan still alive ken burns dust mist weather rain snow petals flowers leaves fireflies glitter sparkle shimmer stardust disintegrate vanish disappear ash particles thanos snap gold fly through next scene flight tunnel transition light trails ribbons glow aura energy swirl magic outline neon day night evening morning dusk dawn sunset stars moon sky lamps twinkle flame fire candle flicker time of day dance bounce nod breathe blink wave drum beat rhythm living characters animate cartoon" tip="The camera really moves through this photo: near things pass, far things stay." help="living-pictures">
    <div className="ed-chips" role="group" aria-label={t('Camera move')}>{LIVING_MOVES.map((move) => <button key={move.id} className={choice.move === move.id ? 'on' : ''} aria-pressed={choice.move === move.id} title={t(move.about)} disabled={Boolean(busy)} onClick={() => set({ move: move.id })}>{t(move.label)}</button>)}</div>
    <Hint>{t(about)}</Hint>
    {choice.move !== 'still' && <ValueSlider label={t('Camera travel')} value={choice.strength} min={0.3} max={1.6} step={0.05} defaultValue={1} unit="%" factor={100} onChange={(strength) => { if (!busy) set({ strength }); }}/>}
    <ValueSlider label={t('How long')} value={seconds} min={LIVING_SECONDS[0]} max={LIVING_SECONDS[1]} step={0.1} defaultValue={length} unit="s" decimals={1} onChange={(value) => { if (!busy) setSeconds(value); }}/>
    <InfoHead info={t('It falls behind the people and in front of them, lit by the picture.')}>{t('Weather')}</InfoHead>
    <div className="ed-chips" role="group" aria-label={t('Weather')}>{LIVING_WEATHER.map(({ id, label }) => <button key={id} className={(choice.weather ?? 'none') === id ? 'on' : ''} aria-pressed={(choice.weather ?? 'none') === id} disabled={Boolean(busy)} onClick={() => withWeather(id)}>{t(label)}</button>)}</div>
    {choice.weather && <ValueSlider label={t('How much')} value={choice.weather_amount ?? WEATHER_AMOUNT} min={0.1} max={1} step={0.05} defaultValue={WEATHER_AMOUNT} unit="%" factor={100} onChange={(weather_amount) => { if (!busy) set({ weather_amount }); }}/>}
    <InfoHead info={t('Evening falls during the shot: the sky goes to dusk and then to stars, and lamps come on one by one. Morning comes is the same the other way round. It needs a picture taken in daylight. Night comes alive is for a picture that is dark already: its stars twinkle, its moon glows and its flames burn.')}>{t('Time of day')}</InfoHead>
    <div className="ed-chips" role="group" aria-label={t('Time of day')}>{DAY_TURNS.map(({ id, label }) => <button key={id} className={(choice.day ?? 'none') === id ? 'on' : ''} aria-pressed={(choice.day ?? 'none') === id} disabled={Boolean(busy)} onClick={() => setChoice(withDay(choice, id))}>{t(label)}</button>)}</div>
    <InfoHead info={t('The people and drawn characters in the picture move by themselves: heads nod, hair and clothes wave, eyes look about. It is best with people seen from head to foot. People too small or hidden stay still.')}>{t('How they move')}</InfoHead>
    <div className="ed-chips" role="group" aria-label={t('How they move')}>{ACTS.map(({ id, label, about: what }) => <button key={id} className={style === id ? 'on' : ''} aria-pressed={style === id} title={t(what)} disabled={Boolean(busy)} onClick={() => setChoice(withAct(choice, id))}>{t(label)}</button>)}</div>
    {choice.act && <>
      <ValueSlider label={t('How much they move')} value={choice.act.amount} min={0.3} max={1.6} step={0.05} defaultValue={1} unit="%" factor={100} onChange={(amount) => { if (!busy) setChoice(withAct(choice, choice.act!.style, { amount })); }}/>
      {hearsBeat(choice.act) && !song && <p className="ed-tip">{t('There is no song yet, so they keep a steady beat of their own.')}</p>}
      <InfoHead info={t('Tap a stick, a brush or a flag in their hands. It stays stiff as the arm moves, and to the beat it strikes.')}>{t('What they hold')}</InfoHead>
      <PhotoWho held picture={livingSource(clip)} who={choice.act.holds} disabled={Boolean(busy)} onPick={(holds) => setChoice(withHolds(choice, holds))}/>
      {choice.act.style === 'beat' && choice.act.holds.length > 0 && <label className="ed-check"><input type="checkbox" checked={choice.act.light} disabled={Boolean(busy)} onChange={(event) => setChoice(withAct(choice, 'beat', { light: event.target.checked }))}/> {t('Rings of light on every strike')}</label>}
      {missed && !busy && <p className="ed-tip" role="status">{t('The clip or the song has moved since, so they are off the beat. Update the living picture to put them back on it.')}</p>}
    </>}
    <InfoHead info={t('They turn to dust on the wind near the end of the shot, or gather out of it at the start. The scene behind them is already filled in.')}>{t('The people in it')}</InfoHead>
    <div className="ed-chips" role="group" aria-label={t('The people in it')}>{PEOPLE.map(({ id, label }) => <button key={id} className={people === id ? 'on' : ''} aria-pressed={people === id} disabled={Boolean(busy)} onClick={() => setChoice(withPeople(choice, id, gold))}>{t(label)}</button>)}</div>
    {people !== 'stay' && <label className="ed-check"><input type="checkbox" checked={gold} disabled={Boolean(busy)} onChange={(event) => setChoice(withPeople(choice, people, event.target.checked))}/> {t('Gold dust')}</label>}
    <InfoHead info={t('Ribbons of light fly round them, behind and in front. Energy burns along their outline. With several people it goes to the largest, and whoever is close beside them.')}>{t('Light around them')}</InfoHead>
    <div className="ed-chips" role="group" aria-label={t('Light around them')}>{LIGHTS.map(({ id, label }) => <button key={id} className={light === id ? 'on' : ''} aria-pressed={light === id} disabled={Boolean(busy)} onClick={() => setChoice(withLight(choice, id, hue))}>{t(label)}</button>)}</div>
    {light !== 'none' && <div className="ed-chips" role="group" aria-label={t('Its colour')}>{LIGHT_HUES.map(({ id, label }) => <button key={id} className={hue === id ? 'on' : ''} aria-pressed={hue === id} disabled={Boolean(busy)} onClick={() => setChoice(withLight(choice, light, id))}>{t(label)}</button>)}</div>}
    {forPeople(choice) && <><InfoHead info={t('Tap the people the dust and the light are for. Everybody you leave out stays in the scene as they are.')}>{t('Who it is for')}</InfoHead><PhotoWho picture={livingSource(clip)} who={choice.who ?? []} disabled={Boolean(busy)} onPick={(who) => setChoice(withWho(choice, who))}/></>}
    {pair && <><InfoHead info={t('At the end the camera flies on past the people, and the distance opens onto the next picture. If that picture changes later, the flight is made again.')}>{t('At the end')}</InfoHead>
      <label className="ed-check"><input type="checkbox" checked={flies} disabled={Boolean(busy || flying)} onChange={(event) => orderFlights(timeline, new Map([[clip.id, event.target.checked]]), true)}/> {t('Fly on into the next picture')}</label>
      {flying && !flying.quiet && <p className="ed-tip" role="status"><LoaderCircle className="spin" size={13}/> {t('Making the flight…')} {Math.round((100 * flying.done + flying.part) / Math.max(1, flying.total))}% <button className="ed-link" onClick={stopFlights}>{t('Stop')}</button></p>}
      {flights && 'finished' in flights && flights.problem && <p className="ed-error" role="alert">{t(flights.problem)}</p>}</>}
    <More label={t('Dust and mist')}>
      <ValueSlider label={t('Floating dust')} value={choice.dust} min={0} max={1} step={0.05} defaultValue={0} unit="%" factor={100} onChange={(dust) => { if (!busy) set({ dust }); }}/>
      <ValueSlider label={t('Mist far away')} value={choice.mist} min={0} max={1} step={0.05} defaultValue={0} unit="%" factor={100} onChange={(mist) => { if (!busy) set({ mist }); }}/>
    </More>
    {zooming && <p className="ed-tip">{t('This clip also has its own zoom or move below. Both play together.')}</p>}
    <button className="ed-button wide primary" disabled={Boolean(busy) || same} onClick={() => orderLiving({ clipId: clip.id, picture: livingSource(clip), seconds, fps, choice, mine: true })}>
      <Sparkles size={14}/>{t(on ? 'Update the living picture' : 'Bring this photo to life')}</button>
    {on && <button className="ed-button wide" disabled={Boolean(busy)} onClick={() => change(removeLiving(timeline, clip.id))}>{t('Back to the still photo')}</button>}
    <button className="ed-button wide" disabled={Boolean(busy)} onClick={openLivingAll}>{t('Bring all photos to life…')}</button>
    {busy && <p className="ed-tip" role="status"><LoaderCircle className="spin" size={13}/> {t('Making the camera move…')} {Math.round(busy.progress)}% · {t('You can keep editing; it continues in Jobs.')}</p>}
    {state && 'error' in state && <p className="ed-error" role="alert">{t(state.error)}</p>}
  </Group>;
}
