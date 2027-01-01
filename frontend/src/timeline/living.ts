/** Living pictures on the timeline: a photo clip plays a made video of the camera moving through it
 *  (living_picture_service.py). Changing the move swaps the video; Remove puts the photo back; ⌘Z undoes either. */
import { clipLength, findClip, updateClip, type Clip, type DayTurn, type LightHue, type LivingLink, type LivingMove, type LivingWeather, type Place, type ToDust, type Timeline } from './model.ts';

export const LIVING_MOVES: { id: LivingMove; label: string; about: string }[] = [
  { id: 'orbit-right', label: 'Orbit right', about: 'The people stay put while the scene swings behind them.' },
  { id: 'orbit-left', label: 'Orbit left', about: 'The people stay put while the scene swings the other way.' },
  { id: 'push-in', label: 'Push in', about: 'The camera glides in towards the people.' },
  { id: 'pull-out', label: 'Pull out', about: 'The camera draws back and the scene opens up.' },
  { id: 'drift-right', label: 'Drift right', about: 'Everything slides to the right, near things the most.' },
  { id: 'drift-left', label: 'Drift left', about: 'Everything slides to the left, near things the most.' },
  { id: 'rise', label: 'Rise', about: 'The camera lifts over what is near.' },
  { id: 'still', label: 'Hold still', about: 'The camera stays where it is; only the weather, dust and mist move.' },
];
export const LIVING_WEATHER: { id: LivingWeather; label: string }[] = [
  { id: 'none', label: 'None' }, { id: 'rain', label: 'Rain' }, { id: 'snow', label: 'Snow' }, { id: 'petals', label: 'Petals' }, { id: 'leaves', label: 'Leaves' }, { id: 'fireflies', label: 'Fireflies' }, { id: 'glitter', label: 'Glitter' },
];
export const WEATHER_AMOUNT = 0.6;
export type LivingChoice = Omit<LivingLink, 'original_media_id'>;
export const LIVING_START: LivingChoice = { move: 'orbit-right', strength: 1, dust: 0, mist: 0 };
export const LIVING_SECONDS: [number, number] = [1, 60];

export const livingChoice = (clip: Clip): LivingChoice => (clip.living ? { move: clip.living.move, strength: clip.living.strength, dust: clip.living.dust, mist: clip.living.mist, ...extrasOf(clip.living) } : LIVING_START);
/** The weather as it is asked for; nothing at all when there is none, so a picture without any is the same as before there was weather. */
export const weatherOf = (link: Partial<LivingLink> | null | undefined): Pick<LivingLink, 'weather' | 'weather_amount'> => (link?.weather && link.weather !== 'none' && (link.weather_amount ?? 0) > 0 ? { weather: link.weather, weather_amount: link.weather_amount } : {});
/** The dust or the light, which can be for some of the people only. */
export const forPeople = (link: Partial<LivingLink>) => (link.to_dust ?? 'none') !== 'none' || (link.energy ?? 'none') !== 'none';
export const MOST_WHO = 8, SAME_PLACE = 0.03;
/** The people chosen after a tap at `x`, `y`: one more, or one less when the tap is on a mark. */
export function tapped(who: Place[], x: number, y: number, most = MOST_WHO): Place[] {
  const to = (value: number) => Math.round(Math.min(1, Math.max(0, value)) * 1000) / 1000, left = who.filter(([a, b]) => Math.hypot(a - x, b - y) > SAME_PLACE);
  return left.length < who.length ? left : who.length >= most ? who : [...who, [to(x), to(y)]];
}
export function withWho(choice: LivingChoice, who: Place[]): LivingChoice { const { who: _, ...rest } = choice; return who.length ? { ...rest, who } : rest; }
/** Weather, dust and the flight on into the next picture: all there is besides its camera, dust in the air and mist. */
export const extrasOf = (link: Partial<LivingLink> | null | undefined): Pick<LivingLink, 'weather' | 'weather_amount' | 'to_dust' | 'energy' | 'day' | 'who' | 'act' | 'fly'> => ({ ...weatherOf(link), ...(link?.to_dust && link.to_dust !== 'none' ? { to_dust: link.to_dust } : {}), ...(link?.energy && link.energy !== 'none' ? { energy: link.energy } : {}), ...(link?.day && link.day !== 'none' ? { day: link.day } : {}), ...(link?.who?.length && forPeople(link) ? { who: link.who } : {}), ...(link?.act ? { act: link.act } : {}), ...(link?.fly ? { fly: link.fly } : {}) });

export type People = 'stay' | 'away' | 'form';
export const PEOPLE: { id: People; label: string }[] = [{ id: 'stay', label: 'Stay' }, { id: 'away', label: 'Blow away' }, { id: 'form', label: 'Appear' }];
export const peopleOf = (choice: Partial<LivingLink> | null | undefined): { people: People; gold: boolean } => { const value = choice?.to_dust ?? 'none'; return { people: value.startsWith('away') ? 'away' : value.startsWith('form') ? 'form' : 'stay', gold: value.endsWith('gold') }; };
export function withPeople(choice: LivingChoice, people: People, gold: boolean): LivingChoice { const { to_dust: _, ...rest } = choice; return people === 'stay' ? rest : { ...rest, to_dust: (gold ? `${people}-gold` : people) as ToDust }; }
export type LightId = 'none' | 'ribbons' | 'energy';
export const LIGHTS: { id: LightId; label: string }[] = [{ id: 'none', label: 'None' }, { id: 'ribbons', label: 'Ribbons' }, { id: 'energy', label: 'Energy' }];
export const LIGHT_HUES: { id: LightHue; label: string }[] = [{ id: 'gold', label: 'Gold' }, { id: 'blue', label: 'Blue' }, { id: 'rose', label: 'Rose' }, { id: 'fire', label: 'Fire' }];
export const lightOf = (choice: Partial<LivingLink> | null | undefined): { light: LightId; hue: LightHue } => { const [light, hue] = (choice?.energy ?? 'none').split('-'); return { light: light as LightId, hue: (hue ?? 'gold') as LightHue }; };
export function withLight(choice: LivingChoice, light: LightId, hue: LightHue): LivingChoice { const { energy: _, ...rest } = choice; return light === 'none' ? rest : { ...rest, energy: `${light}-${hue}` }; }
export const DAY_TURNS: { id: DayTurn; label: string }[] = [{ id: 'none', label: 'As it is' }, { id: 'to-night', label: 'Evening falls' }, { id: 'night', label: 'Night' }, { id: 'to-day', label: 'Morning comes' }, { id: 'alive', label: 'Night comes alive' }];
export function withDay(choice: LivingChoice, day: DayTurn): LivingChoice { const { day: _, ...rest } = choice; return day === 'none' ? rest : { ...rest, day }; }
export const livingSource = (clip: Clip) => clip.living?.original_media_id ?? clip.media_id;
export const livingSeconds = (clip: Clip) => Math.round(Math.min(LIVING_SECONDS[1], Math.max(LIVING_SECONDS[0], clipLength(clip))) * 100) / 100;

/** Looks made from the clip's old video: they don't belong to the new one. */
export const NO_LOOKS: Partial<Clip> = { colour_match: null, new_sky: null, night: null, rays: null, atmosphere: null, lens: null, magic: null, halation: null, shake: null, weave: null, breathing: null, slowmo: null, motion_blur: null };

/** The clip playing the made video, `seconds` long. Nothing changes if the clip has since gone or shows another picture. */
export function setLiving(timeline: Timeline, clipId: string, picture: number, made: number, seconds: number, choice: LivingChoice): Timeline {
  const clip = findClip(timeline, clipId);
  if (!clip || livingSource(clip) !== picture) return timeline;
  return updateClip(timeline, clipId, { ...NO_LOOKS, media_id: made, in: 0, out: seconds, speed: 1, ramp: null, reverse: false, living: { original_media_id: picture, ...choice } });
}

/** The photo back as it was, for as long as the clip now lasts. */
export function removeLiving(timeline: Timeline, clipId: string): Timeline {
  const clip = findClip(timeline, clipId);
  if (!clip?.living) return timeline;
  return updateClip(timeline, clipId, { ...NO_LOOKS, media_id: clip.living.original_media_id, in: 0, out: Math.round(clipLength(clip) * 1000) / 1000, speed: 1, ramp: null, reverse: false, living: null });
}
